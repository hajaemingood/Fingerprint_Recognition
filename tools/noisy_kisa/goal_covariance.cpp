// Shrink the leading axes of within-finger variation with a rank-16 residual map.
// All inputs have been masked to the inner training fingers before this process runs.
#include <array>
#include <vector>
#include <filesystem>
#include <fstream>
#include <cmath>
#include <random>
#include <stdexcept>
#include <iostream>
using V=std::array<double,256>;
using Frames=std::array<std::array<float,512>,80>;
double dot(const V& a,const V& b) {
    double s=0;for(int i=0;i<256;++i)s+=a[i]*b[i];return s;
}
int main(int argc,char** argv) {
    try {
        if(argc!=4)return 2;
        const unsigned ids=std::stoul(argv[2]);
        if(!ids || (ids&~682u))return 2;
        std::vector<Frames> banks(3);
        int n=0;
        for(auto name:{"0-clean.f32","13513-g40.f32","13513-mixed.f32"}) {
            std::ifstream f(std::filesystem::path(argv[1])/name,std::ios::binary);
            if(!f.read(reinterpret_cast<char*>(&banks[n++]),sizeof(Frames)))return 3;
        }
        std::array<float,16384> weights{};
        for(int b=0;b<2;++b){
            std::array<V,256> cov{};std::vector<V> axes;
            for(int finger=0;finger<10;++finger)if(ids&(1u<<finger)){
                V mean{};
                for(const auto& bank:banks)for(int j=0;j<8;++j)for(int k=0;k<256;++k)
                    mean[k]+=bank[finger*8+j][256*b+k]/24.;
                for(const auto& bank:banks)for(int j=0;j<8;++j){
                    V diff{};
                    for(int k=0;k<256;++k)diff[k]=bank[finger*8+j][256*b+k]-mean[k];
                    for(int i=0;i<256;++i)for(int k=0;k<256;++k)cov[i][k]+=diff[i]*diff[k];
                }
            }
            std::mt19937 rng(104);
            std::uniform_real_distribution<double> uniform(-1.,1.);
            for(int r=0;r<16;++r){
                V axis{};for(double& v:axis)v=uniform(rng);
                for(int pass=0;pass<40;++pass){
                    V next{};
                    for(int k=0;k<256;++k)next[k]=dot(cov[k],axis);
                    for(const auto& prev:axes){
                        double projection=dot(prev,next);
                        for(int k=0;k<256;++k)next[k]-=projection*prev[k];
                    }
                    double norm=std::sqrt(dot(next,next));
                    if(norm<1e-12)throw std::runtime_error("Singular within-finger covariance");
                    for(int k=0;k<256;++k)axis[k]=next[k]/norm;
                }
                axes.push_back(axis);
                for(int k=0;k<256;++k){
                    weights[b*4096+r*256+k]=float(axis[k]);
                    weights[8192+b*4096+k*16+r]=float(-.65*axis[k]);
                }
            }
        }
        std::ofstream f(argv[3],std::ios::binary);
        return f.write(reinterpret_cast<const char*>(weights.data()),sizeof(weights))?0:4;
    }catch(const std::exception& e){std::cerr<<e.what();return 1;}
}
