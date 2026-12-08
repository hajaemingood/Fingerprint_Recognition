// Measurement helper for the held-finger experiment. No identity information enters the DLL.
#include "kisa_library.h"
#include "image_transform.h"
#include "tiff_image.h"
#include "matching/fingerprint_matcher.h"
#include <array>
#include <algorithm>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <cmath>
#include <vector>
namespace fs = std::filesystem;
using Frame = std::array<unsigned char,2056>;
using Bank = std::array<Frame,80>;
using Matrix = std::array<std::array<float,4096>,2>;
using V = fingerprint::Features;

Bank load(const char* name) {
    Bank bank{};
    std::ifstream f(name,std::ios::binary);
    if (!f.read(reinterpret_cast<char*>(&bank),sizeof bank) || f.peek()!=EOF)
        throw std::runtime_error(name);
    return bank;
}

void extract(char** v) {
    KisaLibrary dll(v[2]);
    Bank bank{};
    std::ofstream output(v[6],std::ios::binary);
    const int mask=std::stoi(v[4]),angle=std::stoi(v[5]);
    std::vector<unsigned char> a(1000000),b(1000000);
    for (int i=0;i<80;++i) {
        if (!(mask & (1<<(i/8)))) continue;
        const auto name=std::to_string(101+i/8)+"_"+std::to_string(i%8+1)+".tif";
        auto image=fvc::readTiff(fs::path(v[3])/name);
        if (angle) fvc::Rotation(angle).apply(image,0);
        int size=0,error=0; char message[256]{};
        auto first=i%2?dll.attempt:dll.enroll;
        if (first(image.type,image.pixels.data(),a.data(),&size,&error,message)!=1 || error || size!=2056)
            throw std::runtime_error(name+" "+message);
        if (i%8==0) {
            if (dll.attempt(image.type,image.pixels.data(),b.data(),&size,&error,message)!=1 || error || size!=2056 ||
                std::memcmp(a.data(),b.data(),size)) throw std::runtime_error("Role mismatch "+name);
        }
        std::copy_n(a.data(),size,bank[i].begin());
        // FNV-1a of the actual 8-bit input, independent of TIFF encoding.
        uint64_t hash=14695981039346656037ULL;
        for (auto pixel:image.pixels) hash=(hash^pixel)*1099511628211ULL;
        std::cout<<name<<','<<std::hex<<hash<<std::dec<<'\n';
    }
    if (!output.write(reinterpret_cast<const char*>(&bank),sizeof bank)) throw std::runtime_error("Bank write");
}

double quality(const V& v) {
    double q[2]{};
    for (int b=0;b<2;++b) {
        double s=0,fourth=0;
        for (int k=0;k<256;++k) {double x=v[256*b+k]; s+=x*x; fourth+=x*x*x*x;}
        q[b]=s?256*fourth/(s*s):0.;
    }
    return q[0]-q[1];
}
void prepare(const Bank& bank,std::array<V,80>& vec,std::array<double,80>& q,const Matrix& down,const Matrix& up,bool adapt) {
    for (int i=0;i<80;++i) {
        std::memcpy(vec[i].data(),bank[i].data()+8,2048); q[i]=quality(vec[i]);
        if (!adapt) continue;
        for (int b=0;b<2;++b) {
            float* x=vec[i].data()+256*b; float p[16]{};
            for(int r=0;r<16;++r) for(int j=0;j<256;++j) p[r]+=down[b][r*256+j]*x[j];
            for(int j=0;j<256;++j) for(int r=0;r<16;++r) x[j]+=up[b][j*16+r]*p[r];
        }
    }
}
void score(char** v) {
    auto a=load(v[2]),b=load(v[3]);
    Matrix down{},up{};
    bool adapt=std::string(v[4])!="-";
    if(adapt) {
        std::ifstream f(v[4],std::ios::binary);
        if(!f.read(reinterpret_cast<char*>(&down),sizeof down) || !f.read(reinterpret_cast<char*>(&up),sizeof up) || f.peek()!=EOF)
            throw std::runtime_error("Bad coefficient file");
    }
    std::unique_ptr<KisaLibrary> dll;
    if(std::string(v[5])!="-") dll=std::make_unique<KisaLibrary>(v[5]);
    std::array<V,80> va,vb;std::array<double,80> qa,qb;
    prepare(a,va,qa,down,up,adapt); prepare(b,vb,qb,down,up,adapt);
    std::cout<<std::setprecision(15);
    for(int i=0;i<80;++i) for(int j=i+1;j<80;++j) {
        if(!a[i][0] || !b[j][0]) continue;
        auto sim=fingerprint::compareBranches(va[i],vb[j]);
        int scaled=-1;
        if(dll) {
            double s=0;int error=0;char msg[256]{};
            if(dll->compare(a[i].data(),b[j].data(),&s,&error,msg)!=1 || error) throw std::runtime_error("Compare failed");
            scaled=std::lround(1000*s);
        }
        std::cout<<i<<','<<j<<','<<sim.texture<<','<<sim.minutiae<<','<<(qa[i]+qb[j])/2<<','<<scaled<<'\n';
    }
}
int main(int argc,char** argv) {
    try {
        if(argc==7 && std::string(argv[1])=="extract") extract(argv);
        else if(argc==6 && std::string(argv[1])=="score") score(argv);
        else return 2;
    } catch(const std::exception& e) { std::cerr<<e.what()<<'\n';return 1; }
}
