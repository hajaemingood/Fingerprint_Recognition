#include "deepprint_alignment.h"
#include "deepprint_preprocessing.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <memory>
#include <utility>
#include <vector>

namespace ridge {
constexpr int side=96, grid=10, patch=8;
struct Shift {int x,y;};
struct Result {double fixed,local,coherence,evidence; int blocks,edges;};

void descriptor(const unsigned char* pixels,unsigned char* out) {
    using namespace fingerprint;
    auto aligned=alignInput(preprocessDeepPrint(pixels,imageFormat(3),DeepPrintPreprocessing::ForegroundCrop),"half-center");
    for(int y=0;y<side;++y) for(int x=0;x<side;++x) {
        double sum=0;
        for(int j=0;j<3;++j) for(int i=0;i<3;++i)
            sum+=aligned[(5+3*y+j)*299+5+3*x+i];
        out[y*side+x]=static_cast<unsigned char>(std::lround(255*sum/9));
    }
}

struct Stats {int sum=0,squares=0,dark=0;};
struct View {
    const unsigned char* data;
    std::array<Stats,side*side> stats{};
    explicit View(const unsigned char* pixels):data(pixels) {
        // Summed area tables keep the support and normalization independent of each comparison.
        std::array<Stats,(side+1)*(side+1)> integral{};
        constexpr int stride=side+1;
        for(int y=0;y<side;++y) {
            Stats row{};
            for(int x=0;x<side;++x) {
                const int v=data[y*side+x];
                row.sum+=v;row.squares+=v*v;row.dark+=(v<180);
                const auto& top=integral[y*stride+x+1];
                integral[(y+1)*stride+x+1]={row.sum+top.sum,row.squares+top.squares,row.dark+top.dark};
            }
        }
        for(int y=0;y<=side-patch;++y) for(int x=0;x<=side-patch;++x) {
            const auto &a=integral[y*stride+x], &b=integral[y*stride+x+patch],
                       &c=integral[(y+patch)*stride+x], &d=integral[(y+patch)*stride+x+patch];
            stats[y*side+x]={d.sum+a.sum-b.sum-c.sum,d.squares+a.squares-b.squares-c.squares,
                             d.dark+a.dark-b.dark-c.dark};
        }
    }
};

inline int variance(const Stats& p) {return 64*p.squares-p.sum*p.sum;}
inline bool foreground(const Stats& p) {return variance(p)>=144*64*64 && p.dark>=6;}
double ncc(const View& a,int i,const View& b,int j) {
    const auto& left=a.stats[i];const auto& right=b.stats[j];
    double norm=std::sqrt(double(variance(left))*variance(right));
    if(norm==0)return 0;
    int dot=0;
    for(int y=0;y<patch;++y) for(int x=0;x<patch;++x)
        dot+=int(a.data[i+y*side+x])*b.data[j+y*side+x];
    return (64.*dot-double(left.sum)*right.sum)/norm;
}

std::vector<Shift> offsets(int extent,int step) {
    std::vector<Shift> all;
    for(int y=-extent;y<=extent;y+=step) for(int x=-extent;x<=extent;x+=step)all.push_back({x,y});
    std::stable_sort(all.begin(),all.end(),[](Shift a,Shift b){return a.x*a.x+a.y*a.y < b.x*b.x+b.y*b.y;});
    return all;
}
Result direction(const View& a,const View& b) {
    static const auto global=offsets(6,3),local=offsets(2,2);
    Shift alignment{};double best=-2;
    for (auto d:global) {
        double total=0;int n=0;
        for(int y=8;y<=80;y+=8) for(int x=8;x<=80;x+=8) {
            int i=y*side+x,j=i+d.y*side+d.x;
            if(foreground(a.stats[i]) && foreground(b.stats[j])) {total+=ncc(a,i,b,j);++n;}
        }
        if(n>=16 && total/n>best){best=total/n;alignment=d;}
    }
    Result result{};
    if(best < -1)return result;
    std::array<bool,grid*grid> valid{};
    std::array<Shift,grid*grid> shifts{};
    int consistent=0;
    for(int row=0;row<grid;++row) for(int col=0;col<grid;++col) {
        int k=row*grid+col, i=(8+row*8)*side+8+col*8,j=i+alignment.y*side+alignment.x;
        if(!foreground(a.stats[i]) || !foreground(b.stats[j]))continue;
        double fixed=ncc(a,i,b,j), high=fixed;
        for(auto d:local) {
            double value=ncc(a,i,b,j+d.y*side+d.x);
            if(value>high){high=value;shifts[k]=d;}
        }
        result.fixed+=fixed;result.local+=high;++result.blocks;valid[k]=true;
        for(int neighbor:{col>0?k-1:-1,row>0?k-grid:-1}) {
            if(neighbor<0 || !valid[neighbor])continue;
            const int dx=shifts[k].x-shifts[neighbor].x,dy=shifts[k].y-shifts[neighbor].y;
            consistent+=dx*dx+dy*dy<=4;++result.edges;
        }
    }
    if(result.edges) {
        result.fixed/=result.blocks; result.local/=result.blocks;
        result.coherence=double(consistent)/result.edges;
        result.evidence=(result.local-result.fixed)*result.coherence;
    }
    return result;
}
}
extern "C" __declspec(dllexport) void ridgeDescriptor(const unsigned char* p,unsigned char* out){ridge::descriptor(p,out);}
extern "C" __declspec(dllexport) int ridgeEvidence(const unsigned char* left,const unsigned char* right,double* out){
    // Views are heap-allocated because Windows callers may have a small default thread stack.
    auto a=std::make_unique<ridge::View>(left),b=std::make_unique<ridge::View>(right);
    auto f=ridge::direction(*a,*b),r=ridge::direction(*b,*a);
    out[0]=f.blocks;out[1]=r.blocks;out[2]=f.edges;out[3]=r.edges;
    if(!f.edges || !r.edges)return 0;
    out[4]=(f.fixed+r.fixed)/2;out[5]=(f.local+r.local)/2;
    out[6]=(f.coherence+r.coherence)/2;out[7]=(f.evidence+r.evidence)/2;
    return 1;
}
