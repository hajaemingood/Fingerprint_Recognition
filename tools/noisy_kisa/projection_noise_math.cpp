// Small numerical helper. Template acquisition and all integer decisions use the KISA DLL.
#include "matching/fingerprint_matcher.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <numeric>
#include <vector>

extern "C" __declspec(dllexport) void residual(float* x,const float* matrix) {
    for (int b=0;b<2;++b) {
        float* branch=x+256*b;
        const float* down=matrix+4096*b;
        const float* up=matrix+8192+4096*b;
        float p[16]{};
        for(int r=0;r<16;++r)
            for(int j=0;j<256;++j) p[r]+=down[r*256+j]*branch[j];
        for(int j=0;j<256;++j)
            for(int r=0;r<16;++r) branch[j]+=up[j*16+r]*p[r];
    }
}

extern "C" __declspec(dllexport) void branches(const float* a,const float* b,double* out) {
    fingerprint::Features x,y;
    std::memcpy(x.data(),a,sizeof x);
    std::memcpy(y.data(),b,sizeof y);
    auto s=fingerprint::compareBranches(x,y);
    out[0]=s.texture;
    out[1]=s.minutiae;
}

// Cyclic Jacobi on the smaller sample Gram matrix. The input rows are uncentered
// differences on the same capture. Stop by relative off-diagonal error.
extern "C" __declspec(dllexport) int fit_drift(const double* rows,int n,float* matrix,double* diagnostics) {
    if(n<4 || n>240) return 0;
    std::fill_n(matrix,16384,0.f);
    for(int b=0;b<2;++b) {
        std::vector<double> g(n*n),v(n*n);
        for(int i=0;i<n;++i) {
            v[i*n+i]=1;
            const double* x=rows+i*512+b*256;
            for(int j=0;j<=i;++j)
                g[i*n+j]=g[j*n+i]=std::inner_product(x,x+256,rows+j*512+b*256,0.);
        }
        double trace=0;
        for(int i=0;i<n;++i) trace+=g[i*n+i];
        if(!(trace>0)) return 0;
        bool converged=false;
        for(int sweep=0;sweep<65;++sweep) {
            double maxOff=0;
            for(int i=0;i<n;++i) for(int j=i+1;j<n;++j) {
                const double xy=g[i*n+j];
                maxOff=std::max(maxOff,std::abs(xy));
                if(std::abs(xy)<trace*1.e-13/n) continue;
                const double tau=(g[j*n+j]-g[i*n+i])/(2*xy);
                const double t=std::copysign(1.,tau)/(std::abs(tau)+std::hypot(1.,tau));
                const double c=1/std::sqrt(1+t*t),s=t*c;
                for(int k=0;k<n;++k) {
                    if(k!=i && k!=j) {
                        const double a=g[k*n+i],d=g[k*n+j];
                        g[i*n+k]=g[k*n+i]=c*a-s*d;
                        g[j*n+k]=g[k*n+j]=s*a+c*d;
                    }
                    const double a=v[k*n+i],d=v[k*n+j];
                    v[k*n+i]=c*a-s*d;
                    v[k*n+j]=s*a+c*d;
                }
                g[i*n+i]-=t*xy;
                g[j*n+j]+=t*xy;
                g[i*n+j]=g[j*n+i]=0;
            }
            if(maxOff<trace*1.e-11) {converged=true;break;}
        }
        if(!converged) return 0;
        std::vector<int> order(n);
        std::iota(order.begin(),order.end(),0);
        std::stable_sort(order.begin(),order.end(),[&](int i,int j){return g[i*n+i]>g[j*n+j];});
        for(int r=0;r<4;++r) {
            const int col=order[r];
            if(g[col*n+col]<=0) return 0;
            diagnostics[4*b+r]=g[col*n+col]/trace;
            for(int j=0;j<256;++j) {
                double total=0;
                for(int i=0;i<n;++i) total+=v[i*n+col]*rows[i*512+b*256+j];
                float u=static_cast<float>(total/std::sqrt(g[col*n+col]));
                matrix[b*4096+r*256+j]=u;
                matrix[8192+b*4096+j*16+r]=-.25f*u;
            }
        }
    }
    return 1;
}
