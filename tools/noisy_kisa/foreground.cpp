#include "bank.h"
#include "feature/bright_background.h"
#include "feature/median3.h"
#include "research_data.h"
#include <iomanip>
#include <iostream>

void auditPixels(const std::filesystem::path& dir) {
    std::ofstream out(dir/"mask-pixels.csv");
    out << "seed,condition,images,images_changed,pixels,pixels_changed,min_median,max_median,features_compared,features_changed\n";
    for (int seed : {0,6121,6127}) {
        const auto modes = seed ? study::stochastic : std::vector<std::string>{"clean"};
        for (const auto& mode : modes) {
            const auto base = seed ? study::root/"images"/(mode+"-"+std::to_string(seed)) : std::filesystem::path("data/fvc");
            int images=0, affected=0, minimum=255, maximum=0;
            size_t total=0, changed=0;
            for (const auto& s : fvc::scanDataset("data/fvc")) {
                if (s.database != study::databases[1]) continue;
                auto raw = fvc::readTiff(base/s.relativePath);
                auto before = fingerprint::median3(raw.pixels.data(),raw.width,raw.height);
                auto after = before;
                fingerprint::whitenBrightBackground(after,raw.width,raw.height);
                const auto range=std::minmax_element(before.begin(),before.end());
                minimum=std::min(minimum,int(*range.first)); maximum=std::max(maximum,int(*range.second));
                size_t count=0;
                for (size_t i=0;i<after.size();++i) count+=after[i]!=before[i];
                ++images; affected+=count>0; total+=after.size(); changed+=count;
            }
            const auto file=std::filesystem::path(study::databases[1])/(std::to_string(seed)+"-"+mode+".f32");
            const auto a=deepprint::readFile(study::root/"id-study/features"/file), b=deepprint::readFile(dir/"masked"/file);
            constexpr size_t stride=2560*sizeof(float);
            if (a.size()!=80*stride || a.size()!=b.size()) throw std::runtime_error("Invalid feature cache");
            int differences=0;
            for (int i=0;i<80;++i) differences+=a.compare(i*stride,stride,b,i*stride,stride)!=0;
            out << seed << ',' << mode << ',' << images << ',' << affected << ',' << total << ',' << changed << ','
                << minimum << ',' << maximum << ",80," << differences << '\n';
        }
    }
    out.close();
    if (!out) throw std::runtime_error("Writing mask pixel audit failed");
}

void relativePilot(const std::filesystem::path& dir, const std::string& mode, int seed) {
    research::Inference session("models/release/deepprint_id_b.onnx",2);
    study::Histogram scores;
    research::Vectors vectors;
    size_t changed=0, pixels=0;
    int changedImages=0;
    const auto base=seed?study::root/"images"/(mode+"-"+std::to_string(seed)):std::filesystem::path("data/fvc");
    for (const auto& sample : fvc::scanDataset("data/fvc")) {
        if (sample.database!=study::databases[1]) continue;
        auto im=fvc::readTiff(base/sample.relativePath);
        auto median=fingerprint::median3(im.pixels.data(),im.width,im.height);
        im.pixels=median;
        fingerprint::whitenBrightBackground(im.pixels,im.width,im.height,true);
        size_t n=0;
        for(size_t i=0;i<median.size();++i) n+=median[i]!=im.pixels[i];
        changed+=n; pixels+=median.size(); changedImages+=n!=0;
        auto input=research::imageInput(im,"standard");
        auto embedding=session.run(input,{"embedding"}).at("embedding");
        if (embedding.size()!=512 || sample.finger!=101+vectors.size()/8 || sample.impression!=1+vectors.size()%8)
            throw std::runtime_error("Unexpected image or embedding");
        fingerprint::Features f{};
        std::copy(embedding.begin(),embedding.end(),f.begin());
        for(size_t j=0;j<vectors.size();++j) {
            const double score=fingerprint::fuseBranchScores(fingerprint::compareBranches(vectors[j],f),.22);
            scores.add(j/8==vectors.size()/8,std::lround(1000*score));
        }
        vectors.push_back(f);
    }
    if (vectors.size()!=80) throw std::runtime_error("Missing development images");
    auto result=scores.measure();
    std::ofstream out(dir/("relative-"+mode+"-"+std::to_string(seed)+".csv"));
    out<<"seed,condition,images,images_changed,pixels,pixels_changed,genuine,impostor,eer,threshold\n"
       <<std::setprecision(14)<<seed<<','<<mode<<",80,"<<changedImages<<','<<pixels<<','<<changed<<','
       <<scores.genuine<<','<<scores.impostor<<','<<result.eer<<','<<result.threshold<<'\n';
    out.close();
    if(!out) throw std::runtime_error("Writing relative mask result failed");
}

int main(int argc, char** argv) {
    try {
        auto dir = study::root / "refinement";
        if (argc==3 && std::string(argv[1])=="diagnostic") dir = argv[2];
        std::filesystem::create_directories(dir);
        if (argc==2 && std::string(argv[1])=="pixels") {
            auditPixels(dir);
            return 0;
        }
        if ((argc==4 || argc==5) && std::string(argv[1])=="relative") {
            relativePilot(argc==5 ? std::filesystem::path(argv[4]) : dir,argv[2],std::stoi(argv[3]));
            return 0;
        }
        if (argc!=1 && !(argc==3 && std::string(argv[1])=="diagnostic"))
            throw std::runtime_error("foreground [pixels | diagnostic DIR | relative MODE SEED [DIR]]");
        const auto model = dir / "mask-diagnostic.onnx";
        const std::string mask = "/binarize/Pad_1_output_0", binary = "/binarize/Cast_3_output_0";
        if (!std::filesystem::exists(model))
            research::exposeOutputs("models/release/deepprint_id_b.onnx",model,
                                    {{mask,{1,1,299,299}},{binary,{1,1,299,299}}});
        research::Inference session(model, 2);
        std::ofstream out(dir / "mask-diagnostic.csv.tmp");
        out << "finger,shot,pixels,clean_foreground,noisy_foreground,added,lost,binary_changed\n";
        for (const auto& s : fvc::scanDataset("data/fvc")) {
            if (s.database != study::databases[1]) continue;
            auto get = [&](const std::filesystem::path& base) {
                auto image = fvc::readTiff(base / s.relativePath);
                image.pixels = fingerprint::median3(image.pixels.data(), image.width, image.height);
                auto input = research::imageInput(image, "standard");
                return session.run(input, {mask,binary});
            };
            auto clean = get("data/fvc"), noisy = get(study::root / "images/g40-6121");
            const auto& a = clean.at(mask); const auto& b = noisy.at(mask);
            int before = 0, after = 0, added = 0, lost = 0, changed = 0;
            for (size_t i = 0; i < a.size(); ++i) {
                const bool orig = a[i] > .5f, now = b[i] > .5f;
                before += orig; after += now; added += now && !orig; lost += orig && !now;
                changed += clean.at(binary)[i] != noisy.at(binary)[i];
            }
            out << s.finger << ',' << s.impression << ',' << a.size() << ',' << before << ',' << after << ','
                << added << ',' << lost << ',' << changed << '\n';
        }
        out.close();
        if (!out) throw std::runtime_error("Writing diagnostic failed");
        std::filesystem::rename(dir / "mask-diagnostic.csv.tmp", dir / "mask-diagnostic.csv");
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
