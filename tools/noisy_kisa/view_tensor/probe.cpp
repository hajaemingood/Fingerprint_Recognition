#include "kisa_library.h"
#include "tiff_image.h"
#include "image_transform.h"
#include "feature/median3.h"
#include "feature/directional_denoising.h"
#include <array>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>

int main(int argc,char** argv) {
    if(argc!=8)return 2;
    try {
        const std::string task=argv[1];
        KisaLibrary dll(argv[2]);
        using ExtractViews=int (*)(const unsigned char*,float*,int*);
        auto views=reinterpret_cast<ExtractViews>(GetProcAddress(GetModuleHandleW(L"IndustryAlgorithm.dll"),"StudyViews"));
        const int mask=std::stoi(argv[4]),angle=std::stoi(argv[5]);
        std::ofstream dat(argv[6],std::ios::binary),log(argv[7]);
        log<<std::setprecision(14);
        if(task=="views")log<<"i,roi_width,dx,dy\n";
        else if(task=="tensor")log<<"i,global_gate,base_blocks,new_blocks,mask_differences,mean_angle_deg,max_angle_deg,changed_pixels\n";
        else if(task=="timing")log<<"i,repeat,ms,template_bytes\n";
        else throw std::runtime_error(task);
        bool warmed=false;
        for(int i=0;i<80;++i) {
            if(!(mask&(1<<(i/8))))continue;
            auto im=fvc::readTiff(std::filesystem::path(argv[3])/(std::to_string(101+i/8)+"_"+std::to_string(1+i%8)+".tif"));
            if(angle)fvc::Rotation(angle).apply(im,0);
            if(task=="views") {
                std::array<float,1536> v{};int info[3]{};
                if(!views||!views(im.pixels.data(),v.data(),info))throw std::runtime_error("view extraction");
                dat.write(reinterpret_cast<char*>(v.data()),sizeof(v));
                log<<i<<','<<info[0]<<','<<info[1]<<','<<info[2]<<'\n';
            } else if(task=="tensor") {
                const auto med=fingerprint::median3(im.pixels.data(),im.width,im.height);
                const bool gate=fingerprint::medianResidual(im.pixels.data(),med)>=21.09145;
                fingerprint::TensorLog a,b;
                size_t changed=0;double sum=0,largest=0;
                if(gate) {
                    auto old=fingerprint::denoiseAlongRidges(im.pixels.data(),med,im.width,im.height,21.09145,false,&a);
                    auto next=fingerprint::denoiseAlongRidges(im.pixels.data(),med,im.width,im.height,21.09145,true,&b);
                    if(a.size()!=b.size())throw std::runtime_error("mask size");
                    for(size_t k=0;k<a.size();++k) {
                        if(a[k].first!=b[k].first)throw std::runtime_error("mask mismatch");
                        double deg=std::abs(std::remainder(b[k].second-a[k].second,std::acos(-1.)))*180/std::acos(-1.);
                        sum+=deg;largest=std::max(largest,deg);
                    }
                    for(size_t k=0;k<old.size();++k)changed+=old[k]!=next[k];
                }
                log<<i<<','<<gate<<','<<a.size()<<','<<b.size()<<",0,"<<(a.empty()?0:sum/a.size())<<','<<largest<<','<<changed<<'\n';
            } else {
                std::vector<unsigned char> buf(1000000);
                for(int rep=warmed?0:-1;rep<2;++rep) {
                    int size=0,error=0;char msg[256]{};
                    auto start=std::chrono::steady_clock::now();
                    if(dll.enroll(im.type,im.pixels.data(),buf.data(),&size,&error,msg)!=1||error||size!=2056)throw std::runtime_error("enroll");
                    double ms=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
                    if(rep>=0)log<<i<<','<<rep<<','<<ms<<','<<size<<'\n';
                }
                warmed=true;
            }
        }
        if(!dat||!log)throw std::runtime_error("probe output");
    } catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
