#include "bank.h"
#include "feature/median3.h"
#include "research_data.h"
#include "kisa_library.h"
#include "feature/ridge_coherence.h"
#include <iomanip>
#include <iostream>
#include <numeric>

namespace {
using namespace study;
const std::string mask = "/binarize/Pad_1_output_0";
const fs::path dir = root / "sensor-positive";

void makeOverride(const fs::path& model, const fs::path& destination, bool gate = false) {
    using namespace deepprint;
    auto proto = decode(readFile(model));
    auto graph = decode(field(proto,7).bytes);
    auto input = decode(field(graph,11).bytes);
    if (field(input,1).bytes != "image") throw std::runtime_error("Unexpected graph input");
    field(input,1).bytes = "study_mask";
    unsigned consumers = 0;
    size_t insertAt = 0;
    for (auto& element : graph) {
        if (element.number != 1) continue;
        auto node = decode(element.bytes);
        for (auto& edge : node)
            if (edge.number == 1 && edge.bytes == mask) {
                if (field(node,4).bytes != "Mul") throw std::runtime_error("Unexpected mask consumer");
                edge.bytes = gate ? "study_gated_mask" : "study_mask";
                element.bytes = encode(node);
                insertAt = static_cast<size_t>(&element-graph.data());
                ++consumers;
            }
    }
    if (consumers != 1) throw std::runtime_error("Expected one mask edge");
    if (gate) {
        Message multiply{{1,2,0,mask},{1,2,0,"study_mask"},{2,2,0,"study_gated_mask"},{4,2,0,"Mul"}};
        graph.insert(graph.begin()+insertAt,{1,2,0,encode(multiply)});
    }
    graph.push_back({11,2,0,encode(input)});
    field(proto,7).bytes = encode(graph);
    graph.clear();
    writeNew(destination,encode(proto));
}

std::vector<float> input(const fs::path& file) {
    auto image = fvc::readTiff(file);
    image.pixels = fingerprint::median3(image.pixels.data(),image.width,image.height);
    return research::imageInput(image,"standard");
}
fingerprint::Features feature(const research::Outputs& out) {
    const auto& vector = out.at("embedding");
    fingerprint::Features result{};
    if (vector.size()!=result.size()) throw std::runtime_error("Invalid embedding length");
    std::copy(vector.begin(),vector.end(),result.begin());
    return result;
}
int score(const fingerprint::Features& a,const fingerprint::Features& b) {
    return std::lround(1000 * fingerprint::fuseBranchScores(fingerprint::compareBranches(a,b),.22));
}
void orientation(const fs::path& graph, const std::string& mode, int seed, const fs::path& output) {
    research::Inference session(graph,2);
    const auto db=databases[1];
    auto folder=seed ? root/"images"/(mode+"-"+std::to_string(seed)) : fs::path("data/fvc");
    research::Vectors values;
    Histogram hist;
    int64_t kept=0;
    for(const auto& sample:fvc::scanDataset("data/fvc")) {
        if(sample.database!=db) continue;
        auto image=input(folder/sample.relativePath);
        auto gate=fingerprint::ridgeCoherenceGate(image);
        kept+=std::count(gate.begin(),gate.end(),1.f);
        auto f=feature(session.run(image,{"embedding"},{{"study_mask",&gate}}));
        const size_t i=values.size();
        if(sample.finger!=101+i/8 || sample.impression!=1+i%8) throw std::runtime_error("Unpaired orientation evaluation");
        for(size_t j=0;j<i;++j) hist.add(i/8==j/8,score(values[j],f));
        values.push_back(f);
    }
    if (values.size()!=80) throw std::runtime_error("Incomplete orientation set");
    const auto m=hist.measure();
    const int t=std::lround(1000*m.threshold);
    std::ofstream out(output);
    out<<"db,seed,mode,genuine,impostor,eer,threshold,fn,fp,gate_fraction\n"<<std::setprecision(14)
       <<db<<','<<seed<<','<<mode<<','<<hist.genuine<<','<<hist.impostor<<','<<m.eer<<','<<m.threshold
       <<','<<std::accumulate(hist.own.begin(),hist.own.begin()+t,int64_t{})
       <<','<<std::accumulate(hist.other.begin()+t,hist.other.end(),int64_t{})
       <<','<<double(kept)/(80*299*299)<<'\n';
    out.close();
    if(!out) throw std::runtime_error("Cannot save orientation result");
}
void gateArea(int seed, const std::string& mode, const fs::path& output) {
    auto folder = seed ? root / "images" / (mode + "-" + std::to_string(seed)) : fs::path("data/fvc");
    std::ofstream out(output);
    out << "seed,mode,index,finger,shot,gate_fraction,median_residual\n" << std::setprecision(12);
    size_t index = 0;
    for (const auto& sample : fvc::scanDataset("data/fvc")) {
        if (sample.database != databases[1]) continue;
        auto image = fvc::readTiff(folder / sample.relativePath);
        auto filtered = fingerprint::median3(image.pixels.data(), image.width, image.height);
        const double residual = fingerprint::medianResidual(image.pixels.data(), filtered);
        image.pixels = std::move(filtered);
        const auto gate = fingerprint::ridgeCoherenceGate(research::imageInput(image, "standard"));
        if (sample.finger != 101 + index / 8 || sample.impression != 1 + index % 8)
            throw std::runtime_error("Unexpected FVC2002 ordering");
        out << seed << ',' << mode << ',' << index++ << ',' << sample.finger << ',' << sample.impression
            << ',' << double(std::count(gate.begin(), gate.end(), 1.f)) / gate.size() << ',' << residual << '\n';
    }
    if (!out || index != 80) throw std::runtime_error("Could not score 80 FVC2002 gate areas");
}
void heldMedian(const fs::path& model, int seed, const std::string& mode, double cutoff, const fs::path& output) {
    research::Inference net(model, 2);
    const auto folder = seed ? root / "images" / (mode + "-" + std::to_string(seed)) : fs::path("data/fvc");
    using Observation = std::pair<unsigned, fingerprint::Features>;
    std::array<std::array<std::vector<Observation>, 2>, 2> banks;
    std::array<size_t, 2> triggers{};
    auto embed = [&](const auto& image) {
        auto pixels = research::imageInput(image, "standard");
        auto gate = fingerprint::ridgeCoherenceGate(pixels);
        auto result = feature(net.run(pixels, {"embedding"}, {{"study_mask", &gate}}));
        if (!std::all_of(result.begin(), result.end(), [](float x) { return std::isfinite(x); }))
            throw std::runtime_error("Nonfinite embedding");
        return result;
    };
    for (const auto& sample : fvc::scanDataset("data/fvc")) {
        if (sample.database != databases[1] || sample.finger <= 104) continue;
        const size_t split = sample.finger <= 107 ? 0 : 1;
        auto image = fvc::readTiff(folder / sample.relativePath);
        auto filtered = fingerprint::median3(image.pixels.data(), image.width, image.height);
        const bool trigger = fingerprint::medianResidual(image.pixels.data(), filtered) >= cutoff;
        image.pixels = std::move(filtered);
        const auto baseline = embed(image);
        auto candidate = baseline;
        if (trigger) {
            image.pixels = fingerprint::median3(image.pixels.data(), image.width, image.height);
            candidate = embed(image);
            ++triggers[split];
        }
        banks[split][0].emplace_back(sample.finger, baseline);
        banks[split][1].emplace_back(sample.finger, candidate);
    }
    std::ofstream out(output);
    out << "seed,mode,split,arm,triggered,genuine,impostor,eer,threshold,fixed_fn,fixed_fp\n" << std::setprecision(14);
    for (size_t split = 0; split < banks.size(); ++split) {
        int fixed = 0;
        for (size_t arm = 0; arm < banks[split].size(); ++arm) {
            Histogram h;
            const auto& bank = banks[split][arm];
            for (size_t i = 0; i < bank.size(); ++i)
                for (size_t j = 0; j < i; ++j)
                    h.add(bank[i].first == bank[j].first, score(bank[i].second, bank[j].second));
            if (h.genuine != 84 || h.impostor != 192) throw std::runtime_error("Invalid held-ID pair counts");
            const auto metric = h.measure();
            if (arm == 0) fixed = std::lround(1000 * metric.threshold);
            out << seed << ',' << mode << ',' << split << ',' << arm << ',' << triggers[split] << ','
                << h.genuine << ',' << h.impostor << ',' << metric.eer << ',' << metric.threshold << ','
                << std::accumulate(h.own.begin(), h.own.begin() + fixed, int64_t{}) << ','
                << std::accumulate(h.other.begin() + fixed, h.other.end(), int64_t{}) << '\n';
        }
    }
    if (!out) throw std::runtime_error("Could not write held-ID results");
}
void nativeHeldMedian(const fs::path& baseline, const fs::path& candidate, int seed,
                      const std::string& mode, const fs::path& output, bool full = false,
                      int tuningFold = -1, const std::string& database = databases[1], bool multiSensor = false) {
    const auto folder = seed ? root / "images" / (mode + "-" + std::to_string(seed)) : fs::path("data/fvc");
    std::ofstream out(output);
    out << "seed,mode,split,arm,genuine,impostor,eer,threshold,fixed_fn,fixed_fp,failed,asymmetric\n"
        << std::setprecision(14);
    std::array<int, 3> fixed{};
    const std::array<fs::path, 2> libraries{baseline, candidate};
    std::vector<int> controlScores;
    Bank bank;
    for (size_t arm = 0; arm < libraries.size(); ++arm) {
        KisaLibrary dll(libraries[arm]);
        // The sensor adapter changes comparison only. Score the same noise templates in both DLLs.
        if (!(tuningFold == 2 && seed && arm == 1)) {
            bank.clear();
            std::vector<unsigned char> buffer(1000000);
            for (const auto& sample : fvc::scanDataset("data/fvc")) {
                if (sample.database != database) continue;
                if (tuningFold >= 0) {
                    if ((multiSensor || database == databases[1]) && tuningFold < 2 &&
                        (sample.finger - 101) % 2 != static_cast<unsigned>(tuningFold))
                        continue;
                } else if (!full && sample.finger <= 104) continue;
                const auto image = fvc::readTiff(folder / sample.relativePath);
                Item item;
                item.finger = sample.finger;
                item.shot = sample.impression;
                for (int role = 0; role < 2; ++role) {
                    if (full && role == 1 && sample.impression != 1) {
                        item.bytes[1] = item.bytes[0];
                        continue;
                    }
                    auto pixels = image.pixels;
                    int size = 0, error = 0;
                    char message[256]{};
                    const auto extract = role == 0 ? dll.enroll : dll.attempt;
                    const int result = extract(image.type, pixels.data(), buffer.data(), &size, &error, message);
                    if (result != 1 || error || size != fingerprint::kTemplateSize)
                        throw std::runtime_error(std::string("Held DLL extraction failed: ") + message);
                    item.bytes[role].assign(buffer.begin(), buffer.begin() + size);
                }
                if (item.bytes[0] != item.bytes[1]) throw std::runtime_error("Held DLL role templates differ");
                bank.push_back(std::move(item));
            }
        }
        auto compare = [&](Item& a, Item& b) {
            double score = 0;
            int error = 0;
            char message[256]{};
            if (dll.compare(a.bytes[0].data(), b.bytes[1].data(), &score, &error, message) != 1 || error)
                return -1;
            return int(std::lround(1000 * score));
        };
        for (size_t split = 0; split < (tuningFold >= 0 ? 1u : full ? 3u : 2u); ++split) {
            Histogram h;
            int asymmetric = 0;
            auto included = [split, tuningFold](unsigned finger) {
                return tuningFold >= 0 || split == 2 || (split == 0 ? finger >= 105 && finger <= 107 : finger >= 108);
            };
            for (size_t i = 0; i < bank.size(); ++i)
                for (size_t j = i + 1; j < bank.size(); ++j) {
                    if (!included(bank[i].finger) || !included(bank[j].finger)) continue;
                    const int forward = compare(bank[i], bank[j]);
                    if (!multiSensor && tuningFold == 2 && database != databases[1]) {
                        if (arm == 0) controlScores.push_back(forward);
                        else if (forward != controlScores.at(i * (2 * bank.size() - i - 1) / 2 + j - i - 1))
                            throw std::runtime_error("Unaffected database score changed");
                    }
                    asymmetric += forward != compare(bank[j], bank[i]);
                    h.add(bank[i].finger == bank[j].finger, forward);
                }
            const auto expected = tuningFold >= 0
                ? ((multiSensor || database == databases[1]) && tuningFold < 2 ? std::pair{140, 640} : std::pair{280, 2880})
                : (split == 2 ? std::pair{280, 2880} : std::pair{84, 192});
            if (h.genuine != expected.first || h.impostor != expected.second || h.fail || asymmetric)
                throw std::runtime_error("Held DLL comparisons failed validation");
            const auto metric = h.measure();
            if (arm == 0) fixed[split] = std::lround(1000 * metric.threshold);
            out << seed << ',' << mode << ',' << split << ',' << arm << ',' << h.genuine << ',' << h.impostor
                << ',' << metric.eer << ',' << metric.threshold << ','
                << std::accumulate(h.own.begin(), h.own.begin() + fixed[split], int64_t{}) << ','
                << std::accumulate(h.other.begin() + fixed[split], h.other.end(), int64_t{}) << ','
                << h.fail << ',' << asymmetric << '\n';
        }
    }
    if (!out) throw std::runtime_error("Could not write held DLL results");
}
void test(const fs::path& model, const fs::path& outputDir) {
    fs::create_directories(outputDir);
    const auto hash = deepprint::sha256(model);
    const auto tapped = outputDir/(hash+"-mask.onnx"), injected = outputDir/(hash+"-override.onnx");
    if (!fs::exists(tapped)) research::exposeOutputs(model,tapped,{{mask,{1,1,299,299}}});
    if (!fs::exists(injected)) makeOverride(model,injected);
    research::Inference original(tapped,2), overrideSession(injected,2);
    std::ofstream out(outputDir/"mask-swap.csv");
    out << "seed,arm,images,genuine,impostor,eer,threshold,fn,fp,native_score_differences,max_own_embedding_error\n"
        << std::setprecision(14);
    for (int seed : {6121,6127}) {
        const auto db = databases[1];
        auto bank = load("refined-hard",db,"g40",seed);
        std::array<research::Vectors,3> embeddings;
        double maxOwnError = 0;
        for (const auto& sample : fvc::scanDataset("data/fvc")) {
            if (sample.database!=db) continue;
            const auto index = embeddings[0].size();
            if (bank.at(index).finger!=sample.finger || bank[index].shot!=sample.impression)
                throw std::runtime_error("Unpaired images");
            auto clean = input(fs::path("data/fvc")/sample.relativePath);
            auto noisy = input(root/"images"/("g40-"+std::to_string(seed))/sample.relativePath);
            auto cleanMask = original.run(clean,{mask}).at(mask);
            auto own = original.run(noisy,{mask,"embedding"});
            embeddings[0].push_back(feature(own));
            embeddings[1].push_back(feature(overrideSession.run(noisy,{"embedding"},{{"study_mask",&own.at(mask)}})));
            embeddings[2].push_back(feature(overrideSession.run(noisy,{"embedding"},{{"study_mask",&cleanMask}})));
            for (size_t k=0; k<embeddings[0].back().size(); ++k)
                maxOwnError = std::max(maxOwnError,std::abs(double(embeddings[1].back()[k])-embeddings[0].back()[k]));
        }
        for (size_t arm=0; arm<embeddings.size(); ++arm) {
            const auto& x = embeddings[arm];
            if (x.size()!=80) throw std::runtime_error("Expected 80 embeddings");
            Histogram h;
            int differences = 0;
            for (size_t i=0;i<x.size();++i)
                for (size_t j=i+1;j<x.size();++j) {
                    const int value=score(x[i],x[j]);
                    differences += value!=score(bank[i].embedding[0],bank[j].embedding[1]);
                    h.add(i/8==j/8,value);
                }
            if (arm<2 && (differences>2 || maxOwnError>1e-4))
                throw std::runtime_error("Self-mask control failed");
            const auto metric=h.measure();
            const int t=std::lround(metric.threshold*1000);
            out << seed << ',' << std::array<const char*,3>{"ordinary","own-mask","clean-mask"}[arm]
                << ",80," << h.genuine << ',' << h.impostor << ',' << metric.eer << ',' << metric.threshold
                << ',' << std::accumulate(h.own.begin(),h.own.begin()+t,int64_t{})
                << ',' << std::accumulate(h.other.begin()+t,h.other.end(),int64_t{})
                << ',' << differences << ',' << maxOwnError << std::endl;
        }
    }
    out.close();
    if (!out) throw std::runtime_error("Cannot save mask results");
}
}
int main(int argc,char** argv) {
    try {
        if (argc==2) test(argv[1],dir);
        else if (argc==4 && std::string(argv[1])=="diagnostic") test(argv[2],argv[3]);
        else if (argc==4 && std::string(argv[1])=="gate") makeOverride(argv[2],argv[3],true);
        else if (argc == 7 && std::string(argv[1]) == "held-median")
            heldMedian(argv[2], std::stoi(argv[3]), argv[4], std::stod(argv[5]), argv[6]);
        else if (argc == 7 && std::string(argv[1]) == "full-median-dll")
            nativeHeldMedian(argv[2], argv[3], std::stoi(argv[4]), argv[5], argv[6], true);
        else if (argc == 7 && std::string(argv[1]) == "held-median-dll")
            nativeHeldMedian(argv[2], argv[3], std::stoi(argv[4]), argv[5], argv[6]);
        else if (argc == 9 && (std::string(argv[1]) == "clean-tuning-dll" || std::string(argv[1]) == "sensor-adapters-dll")) {
            const int fold = std::stoi(argv[7]);
            if (fold < 0 || fold > 2) throw std::runtime_error("Expected tuning fold 0, 1 or all (2)");
            nativeHeldMedian(argv[2], argv[3], std::stoi(argv[4]), argv[5], argv[6], true, fold, argv[8],
                            std::string(argv[1]) == "sensor-adapters-dll");
        }
        else if (argc==5 && std::string(argv[1])=="gate-area")
            gateArea(std::stoi(argv[2]), argv[3], argv[4]);
        else if (argc==6 && std::string(argv[1])=="score-gate")
            orientation(argv[2],argv[3],std::stoi(argv[4]),argv[5]);
        else if (argc==5 && std::string(argv[1])=="orientation") {
            const auto hash = deepprint::sha256(argv[2]);
            const auto graph = dir/(hash+"-gate.onnx");
            if (!fs::exists(graph)) makeOverride(argv[2],graph,true);
            orientation(graph,argv[3],std::stoi(argv[4]),dir/(hash+"-"+argv[3]+"-"+argv[4]+".csv"));
        } else throw std::runtime_error("mask_swap MODEL | diagnostic MODEL DIR | gate MODEL GRAPH | "
                                        "score-gate GRAPH MODE SEED CSV | orientation MODEL MODE SEED");
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
