// Study-only native scorer. Run from the repo root using run.ps1.
#include "kisa_library.h"
#include "tiff_image.h"
#include "verification_metrics.h"
#include "sha256.h"
#include <array>
#include <cmath>
#include <future>
#include <iostream>
#include <set>

namespace fs = std::filesystem;
using Bytes = std::vector<unsigned char>;
constexpr int images = 80;
constexpr int pairs = 3160;
fs::path work = "build/fvc2004-adapter-lr";
fs::path reports = "log/fvc2004-adapter-lr";

struct Input {
    std::string db, mode, file, imageHash, cached, expected, scoreHash;
    int seed, finger, shot;
};

std::string digest(const Bytes& data) {
    checksum::Sha256 hash;
    hash.update(data.data(), static_cast<ULONG>(data.size()));
    return hash.finish();
}

Bytes readBytes(const fs::path& file, size_t maxSize) {
    const auto size = fs::file_size(file);
    if (!size || size > maxSize) throw std::runtime_error("Invalid file size: " + file.string());
    Bytes bytes(size);
    if (!std::ifstream(file, std::ios::binary).read(reinterpret_cast<char*>(bytes.data()),size))
        throw std::runtime_error("Cannot read " + file.string());
    return bytes;
}

void saveBytes(const fs::path& path, const Bytes& bytes) {
    std::ofstream out(path,std::ios::binary);
    out.write(reinterpret_cast<const char*>(bytes.data()),bytes.size());
    out.close();
    if (!out) throw std::runtime_error("Cannot save " + path.string());
}

Bytes extract(decltype(&KISA_Enroll) api, fvc::GrayImage& image) {
    Bytes bytes(1000000);
    int size = 0, error = 0;
    char message[256]{};
    if (api(image.type,image.pixels.data(),bytes.data(),&size,&error,message) != 1 || error ||
        size <= 0 || static_cast<size_t>(size) > bytes.size())
        throw std::runtime_error(std::string("Extraction failed: ") + message);
    bytes.resize(size);
    return bytes;
}

Bytes frame(const Input& row, const KisaLibrary& dll, bool baseline, bool checkBoth) {
    if (checksum::file(row.file) != row.imageHash) throw std::runtime_error("TIFF hash: " + row.file);
    const auto local = work / "inputs" / (row.imageHash + ".bin");
    Bytes bytes;
    std::string expected = row.expected;
    if (row.cached != "-" && fs::is_regular_file(row.cached)) {
        bytes = readBytes(row.cached,1000000);
    } else if (fs::is_regular_file(local)) {
        bytes = readBytes(local,1000000);
        if (expected == "-" && !(std::ifstream(local.string()+".sha256") >> expected))
            throw std::runtime_error("Missing extraction receipt");
    } else {
        if (!baseline) throw std::runtime_error("Baseline must run first: " + row.file);
        auto image = fvc::readTiff(row.file);
        bytes = extract(dll.enroll,image);
        const auto actual = digest(bytes);
        if (expected != "-" && actual != expected) throw std::runtime_error("New extraction disagrees with receipt");
        expected = actual;
        saveBytes(local,bytes);
        std::ofstream receipt(local.string()+".sha256");
        if (!(receipt << expected << '\n')) throw std::runtime_error("Cannot save extraction receipt");
    }
    if (digest(bytes) != expected) throw std::runtime_error("Invalid template: " + row.file);
    if (checkBoth) {
        auto image = fvc::readTiff(row.file);
        if (extract(dll.enroll,image) != bytes || extract(dll.attempt,image) != bytes)
            throw std::runtime_error("Extractor changed: " + row.file);
    }
    return bytes;
}

void scoreCell(const KisaLibrary& dll, const std::array<Input,images>& rows, const std::string& stage,
               const std::string& arm, std::ostream& metrics, std::ostream& changes) {
    const auto& cell = rows.front();
    const auto key = cell.db+"-"+cell.mode+"-"+std::to_string(cell.seed);
    const bool baseline = arm == "dist";
    const double cut = cell.db == "FVC2004_DB1_B" ? .855 : cell.db == "FVC2002_DB2_B" ? .743 : .833;
    std::array<Bytes,images> frames;
    std::set<std::string> hashes;
    for (int i=0; i<images; ++i) {
        const auto& r=rows[i];
        if (r.finger != 101+i/8 || r.shot != 1+i%8 || r.db != cell.db || r.mode != cell.mode ||
            r.seed != cell.seed || r.scoreHash != cell.scoreHash || !hashes.insert(r.imageHash).second)
            throw std::runtime_error("Invalid capture order in " + key);
    }
    std::array<std::future<void>,4> workers;
    const bool checkExtractor = stage != "review" || cell.mode == "clean" ||
                                (cell.mode == "g40" && cell.seed == 10501);
    for (int k=0; k<4; ++k) workers[k]=std::async(std::launch::async,[&,k] {
        for (int i=k; i<images; i+=4) frames[i]=frame(rows[i],dll,baseline,checkExtractor && i==0);
    });
    for (auto& job: workers) job.get();
    const auto cache=work / stage / "dist" / (key+".u16");
    Bytes reference;
    if (!baseline) {
        reference=readBytes(cache,pairs*2);
        if (reference.size()!=pairs*2) throw std::runtime_error("Incomplete score baseline");
        std::string expected;
        if (!(std::ifstream(cache.string()+".sha256") >> expected) || digest(reference)!=expected)
            throw std::runtime_error("Invalid score baseline");
    }
    std::vector<VerificationScore> scores;
    Bytes packed;
    int fa=0,fr=0,changed=0,newFa=0,recFa=0,newFr=0,recFr=0;
    for(int i=0;i<images;++i) for(int j=i+1;j<images;++j) {
        double value=0;
        int error=0;
        char message[256]{};
        if(dll.compare(frames[i].data(),frames[j].data(),&value,&error,message)!=1 || error ||
           !std::isfinite(value) || value<0 || value>1) throw std::runtime_error("Compare failed in "+key);
        const int s=static_cast<int>(std::lround(1000*value));
        if (std::abs(value*1000-s)>1e-8) throw std::runtime_error("Unexpected score scale");
        const bool genuine=i/8==j/8;
        const bool accept=s>=std::lround(cut*1000);
        const size_t k=packed.size();
        if (!baseline) {
            int before=reference[k]+256*reference[k+1];
            bool was=before>=std::lround(cut*1000);
            changed += before!=s;
            if (was!=accept) {
                if (genuine) (accept ? recFr : newFr)++;
                else (accept ? newFa : recFa)++;
                changes << cell.db << ',' << cell.mode << ',' << cell.seed << ',' << rows[i].finger << ',' << rows[i].shot
                        << ',' << rows[j].finger << ',' << rows[j].shot << ',' << genuine << ',' << before << ',' << s << '\n';
            }
        }
        packed.push_back(static_cast<unsigned char>(s));
        packed.push_back(static_cast<unsigned char>(s>>8));
        scores.push_back({s/1000.,genuine});
        fa+=!genuine && accept; fr+=genuine && !accept;
    }
    const auto fingerprint=digest(packed);
    if(baseline && cell.scoreHash!="-" && fingerprint!=cell.scoreHash) throw std::runtime_error("Published score digest differs: "+key);
    const auto out=work/stage/arm/(key+".u16");
    saveBytes(out,packed);
    if (baseline && !(std::ofstream(out.string()+".sha256") << fingerprint)) throw std::runtime_error("Cannot save score hash");
    const auto op=equalErrorOperatingPoint(scores,{280,2880}).value();
    metrics << cell.db << ',' << cell.mode << ',' << cell.seed << ',' << arm << ',' << cut << ',' << 100*op.averageError()
            << ',' << op.threshold << ",280,2880," << fa << ',' << fr << ',' << 100.*fa/2880 << ',' << 100.*fr/280
            << ",0,0," << changed << ',' << newFa << ',' << recFa << ',' << newFr << ',' << recFr << ',' << fingerprint << std::endl;
}

int main(int argc,char** argv) {
    try {
        if(argc!=4 && argc!=6) throw std::runtime_error("score STAGE ARM DLL [WORK_DIR REPORT_DIR]");
        if(argc==6){ work=argv[4]; reports=argv[5]; }
        const std::string stage=argv[1],arm=argv[2];
        std::ifstream plan(work/(stage+".tsv"));
        if (!plan) throw std::runtime_error("Missing input manifest");
        KisaLibrary dll(argv[3]);
        fs::create_directories(work/"inputs");
        fs::create_directories(work/stage/arm);
        const auto folder=reports/stage;
        fs::create_directories(folder);
        std::ofstream metrics(folder/(arm+"-cells.csv")),changes(folder/(arm+"-changes.csv"));
        metrics.exceptions(std::ios::badbit|std::ios::failbit);
        changes.exceptions(std::ios::badbit|std::ios::failbit);
        metrics << "db,condition,seed,arm,fixed,eer_pct,eer_threshold,genuine,impostor,fa,fr,far_pct,frr_pct,extract_failures,compare_failures,changed_scores,new_fa,recovered_fa,new_fr,recovered_fr,score_sha256\n" << std::setprecision(16);
        changes << "db,condition,seed,finger_a,shot_a,finger_b,shot_b,genuine,before,after\n";
        std::array<Input,images> rows;
        int n=0;
        std::string line;
        while(std::getline(plan,line)){
            auto& row=rows[n%images];
            std::istringstream in(line);
            if(!(in>>row.db>>row.mode>>row.seed>>row.finger>>row.shot>>row.file>>row.imageHash>>row.cached>>row.expected>>row.scoreHash))
                throw std::runtime_error("Invalid TSV");
            if(++n%images==0){
                scoreCell(dll,rows,stage,arm,metrics,changes);
                std::cout << arm << ' ' << row.db << ' ' << row.mode << ' ' << row.seed << std::endl;
            }
        }
        if(n!=(stage=="development"?13:93)*images) throw std::runtime_error("Wrong cell count");
        metrics.close(); changes.close();
        return 0;
    } catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
