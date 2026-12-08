#include "conditional_median.h"
#include "kisa_library.h"
#include "tiff_image.h"
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>

using Clock=std::chrono::steady_clock;
double elapsed(Clock::time_point from) {
    return std::chrono::duration<double,std::milli>(Clock::now()-from).count();
}

int main(int argc,char** argv) {
    try {
        if (argc!=3) throw std::runtime_error("Expected deploy DLL and cache directory");
        KisaLibrary dll(argv[1]);
        std::vector<unsigned char> buffer(1000000);
        std::string hash,path;
        bool first=true;
        while (std::cin>>hash && std::getline(std::cin>>std::ws,path)) {
            if (hash.size()!=64 || hash.find_first_not_of("0123456789abcdef")!=std::string::npos)
                throw std::runtime_error("Expected TIFF digest");
            auto im=fvc::readTiff(path);
            if (im.type!=3) throw std::runtime_error(path);
            auto tick=Clock::now();
            auto med=fingerprint::median3(im.pixels.data(),im.width,im.height);
            double medianMs=elapsed(tick);
            tick=Clock::now();
            double a=fingerprint::medianResidual(im.pixels.data(),med);
            double aMs=elapsed(tick);
            tick=Clock::now();
            const auto b=study_median::foreground(im.pixels.data(),med,im.width,im.height);
            double bMs=elapsed(tick);
            const auto base=std::filesystem::path(argv[2])/hash;
            std::ofstream bin(base.string()+".tmp",std::ios::binary);
            bin.exceptions(std::ios::failbit|std::ios::badbit);
            double times[2]{};
            for (int side=0;side<2;++side) {
                auto pixels=side?med.data():im.pixels.data();
                int n=0,err=0;char msg[256]{};
                tick=Clock::now();
                if (dll.enroll(3,pixels,buffer.data(),&n,&err,msg)!=1 || err || n!=2056)
                    throw std::runtime_error(path+" "+msg);
                times[side]=elapsed(tick);
                bin.write(reinterpret_cast<const char*>(buffer.data()),n);
                if (first) {
                    std::vector<unsigned char> expected(buffer.begin(),buffer.begin()+n);
                    if (dll.attempt(3,pixels,buffer.data(),&n,&err,msg)!=1 || err || n!=2056 ||
                        !std::equal(expected.begin(),expected.end(),buffer.begin())) throw std::runtime_error("Role parity");
                }
            }
            first=false;
            bin.close();
            std::filesystem::rename(base.string()+".tmp",base.string()+".bin");
            std::cout<<std::setprecision(17)<<hash<<','<<a<<','<<b.value<<','<<b.blocks<<','<<b.rows<<','<<b.columns
                     <<','<<int(b.valid())<<','<<medianMs<<','<<aMs<<','<<bMs<<','<<times[0]<<','<<times[1]<<'\n';
        }
    } catch (const std::exception& e) { std::cerr<<e.what()<<'\n';return 1; }
}
