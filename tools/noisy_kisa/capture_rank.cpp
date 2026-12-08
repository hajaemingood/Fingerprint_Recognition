#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <numeric>
#include <random>
#include <vector>

namespace {
constexpr int width=256, rank=4;
using Vec=std::array<double,width>;
using Basis=std::array<Vec,rank>;
struct Input { Vec x; std::array<double,rank> projection; };
struct Output { Vec unit; double length; };

double dot(const Vec& x,const Vec& y) {
    return std::inner_product(x.begin(),x.end(),y.begin(),0.);
}
double normalize(Vec& x) {
    double n=std::sqrt(dot(x,x));
    if(n>0) for(auto& value:x)value/=n;
    return n;
}
Basis directions(const std::vector<Input>& source,std::mt19937& rng) {
    Vec mean{};
    for(const auto& item:source)
        for(int j=0;j<width;++j)mean[j]+=item.x[j]/source.size();
    std::vector<Vec> centered(source.size());
    for(size_t i=0;i<source.size();++i)
        for(int j=0;j<width;++j)centered[i][j]=source[i].x[j]-mean[j];
    Basis basis{};
    for(int r=0;r<rank;++r) {
        Vec v{};
        for(auto& x:v)x=(rng()&1)?1.:-1.;
        for(int step=0;step<12;++step) {
            Vec next{};
            for(const auto& z:centered) {
                const double a=dot(z,v);
                for(int j=0;j<width;++j)next[j]+=a*z[j];
            }
            for(int k=0;k<r;++k) {
                const double a=dot(next,basis[k]);
                for(int j=0;j<width;++j)next[j]-=a*basis[k][j];
            }
            normalize(next);v=next;
        }
        basis[r]=v;
    }
    return basis;
}
Output forward(const Input& item,const Basis& up) {
    Output out{item.x,0.};
    for(int r=0;r<rank;++r)
        for(int j=0;j<width;++j)out.unit[j]+=up[r][j]*item.projection[r];
    out.length=normalize(out.unit);
    return out;
}
// Backpropagate the derivative of a cosine through y/||y|| and U*(D*x).
void accumulate(Basis& gradient,const Input& item,const Output& output,const Vec& upstream,double scale) {
    const double radial=dot(output.unit,upstream);
    for(int r=0;r<rank;++r) {
        const double factor=scale*item.projection[r]/output.length;
        for(int j=0;j<width;++j)
            gradient[r][j]+=factor*(upstream[j]-radial*output.unit[j]);
    }
}
}

extern "C" __declspec(dllexport) int fit_capture(const float* bank,int fingers,float* matrix,double* trace) {
    if(fingers!=3 && fingers!=5)return 0;
    std::mt19937 rng(241207);
    const int size=7*fingers*8, batch=fingers*6*3;
    std::array<std::vector<Input>,2> inputs;
    std::array<Basis,2> down{},up{};
    for(int b=0;b<2;++b) {
        inputs[b].resize(size);
        for(int i=0;i<size;++i) {
            auto& x=inputs[b][i].x;
            std::copy_n(bank+i*512+b*width,width,x.begin());
            if(normalize(x)==0.)return 0;
        }
        down[b]=directions(inputs[b],rng);
        for(auto& item:inputs[b])for(int r=0;r<rank;++r)item.projection[r]=dot(item.x,down[b][r]);
    }
    const double weight[2]={.22,.78};
    for(int step=0;step<120;++step) {
        std::array<Basis,2> grad{};
        double loss=0.;
        for(int f=0;f<fingers;++f)for(int m=1;m<=6;++m)for(int role=0;role<3;++role) {
            const int a=rng()%8, p=(a+1+int(rng()%7))%8, n=rng()%8;
            const int other=(f+1+(step+m+role)%(fingers-1))%fingers;
            const int am=(role==2 || (role==1 && step%2))?m:0;
            const int pm=(role==2 || (role==1 && !(step%2)))?m:0;
            const int index[3]={(am*fingers+f)*8+a,(pm*fingers+f)*8+p,(pm*fingers+other)*8+n};
            std::array<std::array<Output,3>,2> rep;
            double hinge=.06;
            for(int b=0;b<2;++b) {
                for(int k=0;k<3;++k)rep[b][k]=forward(inputs[b][index[k]],up[b]);
                hinge+=.5*weight[b]*(dot(rep[b][0].unit,rep[b][2].unit)-dot(rep[b][0].unit,rep[b][1].unit));
            }
            if(hinge<=0)continue;
            loss+=hinge;
            for(int b=0;b<2;++b) {
                auto& v=rep[b];
                Vec delta{};
                for(int j=0;j<width;++j)delta[j]=v[2].unit[j]-v[1].unit[j];
                double scale=.5*weight[b]/batch;
                accumulate(grad[b],inputs[b][index[0]],v[0],delta,scale);
                accumulate(grad[b],inputs[b][index[1]],v[1],v[0].unit,-scale);
                accumulate(grad[b],inputs[b][index[2]],v[2],v[0].unit,scale);
            }
        }
        double norm2=0;
        for(int b=0;b<2;++b)for(int r=0;r<rank;++r)for(int j=0;j<width;++j) {
            double& u=up[b][r][j];
            norm2+=u*u;u-=.15*(grad[b][r][j]+.01*u);
        }
        trace[step]=loss/batch+.005*norm2;
    }
    std::fill_n(matrix,16384,0.f);
    for(int b=0;b<2;++b)for(int r=0;r<rank;++r)for(int j=0;j<width;++j) {
        matrix[b*4096+r*width+j]=float(down[b][r][j]);
        matrix[8192+b*4096+j*16+r]=float(up[b][r][j]);
    }
    return 1;
}
