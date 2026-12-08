#include <stdexcept>
#include "large_features.h"
#include "image_transform.h"
#include "tiff_image.h"
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>

using Clock=std::chrono::steady_clock;
using large_study::Local;
template<class T> void write(std::ostream& out,const T& value) {
    if(!out.write(reinterpret_cast<const char*>(&value),sizeof(value))) throw std::runtime_error("Bank write failed");
}
template<class T> void read(std::istream& in,T& value) {
    if(!in.read(reinterpret_cast<char*>(&value),sizeof(value))) throw std::runtime_error("Truncated bank");
}
void extract(const char* directory,int mask,int angle,const char* output,bool spatial) {
    std::ofstream out(output,std::ios::binary);
    for(int i=0;i<80;++i) {
        if(!(mask&(1<<(i/8)))) continue;
        auto path=std::filesystem::path(directory)/(std::to_string(101+i/8)+"_"+std::to_string(1+i%8)+".tif");
        auto im=fvc::readTiff(path);
        if(angle) fvc::Rotation(angle).apply(im,0);
        auto t=Clock::now();
        if(spatial) write(out,large_study::extract(im.pixels.data(),im.width,im.height));
        else write(out,large_study::tensor(im.pixels.data(),im.width,im.height,nullptr));
        std::cout<<i<<','<<(spatial?sizeof(Local):sizeof(float))<<','<<std::chrono::duration<double,std::micro>(Clock::now()-t).count()<<'\n';
    }
}
template<class T> std::vector<T> load(const char* path,int mask) {
    std::ifstream in(path,std::ios::binary);
    std::vector<T> records(80);
    for(int i=0;i<80;++i) if(mask&(1<<(i/8))) read(in,records[i]);
    if(in.peek()!=EOF) throw std::runtime_error("Oversized bank");
    return records;
}
void compare(const char* left,const char* right,int mask,bool spatial) {
    if(!spatial) {
        auto a=load<float>(left,mask),b=load<float>(right,mask);
        for(int i=0;i<80;++i) for(int j=i+1;j<80;++j)
            if((mask&(1<<(i/8)))&&(mask&(1<<(j/8)))) std::cout<<i<<','<<j<<','<<std::min(a[i],b[j])<<'\n';
        return;
    }
    auto a=load<Local>(left,mask),b=load<Local>(right,mask);
    for(int i=0;i<80;++i) for(int j=i+1;j<80;++j) {
        if(!(mask&(1<<(i/8))) || !(mask&(1<<(j/8)))) continue;
        auto v=large_study::compare(a[i],b[j]);
        std::cout<<i<<','<<j;
        for(double x:v) {
            std::cout<<',';
            if(std::isfinite(x)) std::cout<<x;
        }
        std::cout<<'\n';
    }
}
int main(int argc,char** argv) {
    try {
        std::cout<<std::setprecision(17);
        if(argc==7 && std::string(argv[1])=="extract")
            extract(argv[2],std::stoi(argv[3]),std::stoi(argv[4]),argv[5],std::stoi(argv[6])==3);
        else if(argc==6 && std::string(argv[1])=="compare")
            compare(argv[2],argv[3],std::stoi(argv[4]),std::stoi(argv[5])==3);
        else return 2;
    } catch(const std::exception& e) {std::cerr<<e.what()<<'\n';return 1;}
}
