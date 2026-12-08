// Feed a second sensor's denoising front end into the unmodified FVC2004 KISA path.
#include "feature/directional_denoising.h"
#include "feature/median3.h"
#include "kisa_library.h"
#include "tiff_image.h"
#include <array>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <string>

int main(int argc, char** argv) {
    try {
        if (argc != 3) throw std::runtime_error("Expected DLL and plain/filter/stats mode");
        const std::string mode=argv[2];
        if (mode!="plain" && mode!="filter" && mode!="stats") throw std::runtime_error("Invalid mode");
        if (mode=="stats") std::cout<<"i,black_pct,white_pct,residual\n"<<std::setprecision(16);
        KisaLibrary dll(argv[1]);
        struct Template { int index; std::array<unsigned char,2056> data; };
        std::vector<Template> prints;
        std::vector<unsigned char> buffer(1000000);
        std::string path;
        int index, gated=0, directionalChanges=0;
        while (std::cin>>index && std::getline(std::cin>>std::ws,path)) {
            auto image=fvc::readTiff(path);
            if (mode=="stats") {
                auto median=fingerprint::median3(image.pixels.data(),image.width,image.height);
                const double scale=100./image.pixels.size();
                std::cout<<index<<','<<scale*std::count(image.pixels.begin(),image.pixels.end(),0)<<','
                         <<scale*std::count(image.pixels.begin(),image.pixels.end(),255)<<','
                         <<fingerprint::medianResidual(image.pixels.data(),median)<<'\n';
                continue;
            }
            if (image.type!=3) throw std::runtime_error("Expected a sensor-3 TIFF");
            if (mode=="filter") {
                auto median=fingerprint::median3(image.pixels.data(),image.width,image.height);
                constexpr double cutoff=21.09145;
                if (fingerprint::medianResidual(image.pixels.data(),median)>=cutoff) {
                    ++gated;
                    auto smooth=fingerprint::denoiseAlongRidges(image.pixels.data(),median,image.width,image.height,cutoff);
                    directionalChanges+=smooth!=median;
                    median.swap(smooth);
                }
                image.pixels.swap(median);
            }
            char msg[256]{};
            int size=0,error=0;
            if (dll.enroll(image.type,image.pixels.data(),buffer.data(),&size,&error,msg)!=1 || error || size!=2056)
                throw std::runtime_error(path+" "+msg);
            Template t{index,{}};
            std::copy_n(buffer.begin(),size,t.data.begin());
            if (prints.empty()) {
                if (dll.attempt(image.type,image.pixels.data(),buffer.data(),&size,&error,msg)!=1 || error ||
                    size!=2056 || !std::equal(t.data.begin(),t.data.end(),buffer.begin()))
                    throw std::runtime_error("Enrollment/probe mismatch");
            }
            prints.push_back(t);
        }
        if (mode=="stats") return 0;
        if (prints.size()!=40) throw std::runtime_error("Expected 40 development inputs");
        std::cout<<"i,j,score\n";
        for (size_t i=0;i<prints.size();++i) for (size_t j=i+1;j<prints.size();++j) {
            char msg[256]{}; double score=0; int error=0;
            if (dll.compare(prints[i].data.data(),prints[j].data.data(),&score,&error,msg)!=1 || error)
                throw std::runtime_error(msg);
            std::cout<<prints[i].index<<','<<prints[j].index<<','<<std::lround(score*1000)<<'\n';
        }
        std::cerr<<gated<<','<<directionalChanges<<'\n';
    } catch (const std::exception& e) {
        std::cerr<<e.what()<<'\n'; return 1;
    }
}
