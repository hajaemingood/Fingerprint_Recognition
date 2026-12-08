#include <algorithm>
#include <array>
#include <cmath>
#include <vector>

extern "C" int fit_drift(const double*,int,float*,double*);

// The clean target is provided only at fit time. Compute a four-dimensional
// target from the paired differences and solve one positive-definite system per branch.
extern "C" __declspec(dllexport) int fit_restore(const float* clean,const float* noisy,int shots,
                                                 float* matrix,double* energies) {
    constexpr int dim=256,rank=4;
    const int n=6*shots;
    std::vector<double> difference(n*512);
    for(int i=0;i<n;++i)for(int j=0;j<512;++j)
        difference[i*512+j]=double(clean[(i%shots)*512+j])-noisy[i*512+j];
    std::array<float,16384> basis{};
    if(!fit_drift(difference.data(),n,basis.data(),energies))return 0;
    std::fill_n(matrix,16384,0.f);
    for(int b=0;b<2;++b) {
        std::vector<double> gram(dim*dim),rhs(dim*rank);
        for(int i=0;i<dim;++i)gram[i*dim+i]=double(n)/dim;
        for(int i=0;i<n+shots;++i) {
            bool original=i>=n;
            const float* x=(original?clean+(i-n)*512:noisy+i*512)+b*dim;
            double target[rank]{};
            for(int r=0;!original && r<rank;++r)
                for(int j=0;j<dim;++j)
                    target[r]+=basis[b*4096+r*dim+j]*difference[i*512+b*dim+j];
            for(int j=0;j<dim;++j) {
                const double val=(original?6.:1.)*x[j];
                for(int k=0;k<=j;++k) gram[j*dim+k]+=val*x[k];
                for(int r=0;r<rank;++r)rhs[j*rank+r]+=val*target[r];
            }
        }
        for(int j=0;j<dim;++j)for(int k=0;k<=j;++k) {
            double a=gram[j*dim+k];
            for(int t=0;t<k;++t)a-=gram[j*dim+t]*gram[k*dim+t];
            if(j==k && !(a>0))return 0;
            gram[j*dim+k]=j==k?std::sqrt(a):a/gram[k*dim+k];
        }
        for(int r=0;r<rank;++r) {
            std::array<double,dim> w{};
            for(int j=0;j<dim;++j) {
                double a=rhs[j*rank+r];
                for(int k=0;k<j;++k)a-=gram[j*dim+k]*w[k];
                w[j]=a/gram[j*dim+j];
            }
            for(int j=dim-1;j>=0;--j) {
                double a=w[j];
                for(int k=j+1;k<dim;++k)a-=gram[k*dim+j]*w[k];
                w[j]=a/gram[j*dim+j];
                matrix[b*4096+r*dim+j]=float(w[j]);
                matrix[8192+b*4096+j*16+r]=basis[b*4096+r*dim+j];
            }
        }
    }
    return 1;
}
