#include "kisa_library.h"
#include "tiff_image.h"
#include "sha256.h"
#include <array>
#include <cmath>
#include <fstream>
#include <future>
#include <iostream>
#include <sstream>
namespace fs = std::filesystem;
using Bytes = std::vector<unsigned char>;
struct Capture { std::string mode, path, sha, templateHash; int finger, shot; Bytes frame; };

Bytes extract(decltype(&KISA_Enroll) function, fvc::GrayImage& image) {
    Bytes out(1000000);
    int size=0,error=0; char message[256]{};
    if(function(image.type,image.pixels.data(),out.data(),&size,&error,message)!=1 || error ||
       size<=0 || size>int(out.size())) throw std::runtime_error(std::string("Extraction failed: ")+message);
    out.resize(size);
    return out;
}
int native(const KisaLibrary& dll, Bytes& a, Bytes& b) {
    int error=0; char message[256]{}; double s=0;
    if(dll.compare(a.data(),b.data(),&s,&error,message)!=1 || error || !std::isfinite(s) || s<0 || s>1)
        throw std::runtime_error("KISA comparison failed");
    return int(std::lround(s*1000));
}
int main(int argc,char** argv) try {
    if(argc!=5) throw std::runtime_error("extract WORK REPORT DIST PRIOR");
    fs::path work=argv[1], report=argv[2];
    KisaLibrary dist(argv[3]), prior(argv[4]);
    fs::create_directories(work/"frames");
    std::ifstream input(work/"training.tsv");
    std::ofstream receipts(report/"training-templates.csv"), pairs(report/"native-training-pairs.csv");
    receipts.exceptions(std::ios::badbit|std::ios::failbit);
    pairs.exceptions(std::ios::badbit|std::ios::failbit);
    receipts<<"condition,finger,shot,input_sha256,template_sha256\n";
    pairs<<"condition,a,b,dist,previous\n";
    for(std::string mode:{"clean","g40","mixed"}){
        std::array<Capture,80> rows;
        for(int i=0;i<80;i++){
            auto& r=rows[i];
            if(!(input>>r.mode>>r.finger>>r.shot>>r.path>>r.sha) || r.mode!=mode ||
               r.finger!=101+i/8 || r.shot!=1+i%8) throw std::runtime_error("Invalid training manifest");
        }
        std::array<std::future<void>,4> jobs;
        for(int k=0;k<4;k++) jobs[k]=std::async(std::launch::async,[&,k]{
            for(int i=k;i<80;i+=4){
                auto& r=rows[i];
                if(checksum::file(r.path)!=r.sha) throw std::runtime_error("Input digest mismatch "+r.path);
                auto image=fvc::readTiff(r.path);
                r.frame=extract(dist.enroll,image);
                if(r.frame!=extract(dist.attempt,image)) throw std::runtime_error("Training template role mismatch");
                const auto file=work/"frames"/(r.sha+".bin");
                std::ofstream bytes(file,std::ios::binary);
                bytes.exceptions(std::ios::badbit|std::ios::failbit);
                bytes.write(reinterpret_cast<const char*>(r.frame.data()),r.frame.size());
                bytes.close();
                checksum::Sha256 sha; sha.update(r.frame.data(),static_cast<ULONG>(r.frame.size()));
                r.templateHash=sha.finish();
            }
        });
        for(auto& job:jobs) job.get();
        for(int i=0;i<80;i++){
            auto& a=rows[i];
            receipts<<mode<<','<<a.finger<<','<<a.shot<<','<<a.sha<<','<<a.templateHash<<'\n';
            for(int j=i+1;j<(i/8+1)*8;j++)
                pairs<<mode<<','<<i<<','<<j<<','<<native(dist,a.frame,rows[j].frame)<<','<<native(prior,a.frame,rows[j].frame)<<'\n';
        }
        std::cout<<mode<<" training templates and control scores verified"<<std::endl;
    }
    std::string extra;
    if(input>>extra) throw std::runtime_error("Unexpected training entries");
    return 0;
} catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
