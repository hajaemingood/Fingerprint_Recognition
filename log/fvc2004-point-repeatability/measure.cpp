// The build extracts the unchanged describe/compare functions from the archived MCC probe.
#include "mcc_core.h"
#define API extern "C" __declspec(dllexport)
namespace {
constexpr int width=640, height=480;
struct Patch { double coherence, spread; };
Patch patch(const std::vector<unsigned char>& g,int x,int y,int side) {
    std::array<unsigned char,289> sorted{};
    int n=0;double xx=0,xy=0,yy=0;
    for(int j=0;j<side;++j) for(int i=0;i<side;++i) {
        int k=(y+j)*width+x+i;
        sorted[n++]=g[k];
        if(i==0 || j==0 || i==side-1 || j==side-1)continue;
        double dx=int(g[k+1])-g[k-1],dy=int(g[k+width])-g[k-width];
        xx+=dx*dx;xy+=dx*dy;yy+=dy*dy;
    }
    std::sort(sorted.begin(),sorted.begin()+n);
    return {std::hypot(xx-yy,2*xy)/std::max(1.,xx+yy),
        double(sorted[9*(n-1)/10]-sorted[(n-1)/10])};
}
}

// Each point holds x,y,angle,type,orientation coherence,clarity.
API int points(const unsigned char* pixels,double* out,unsigned char* mask) {
    auto map=fingerprint::skeletonMinutiae(pixels,width,height);
    auto gray=fingerprint::median3(pixels,width,height);
    std::copy(map.mask.begin(),map.mask.end(),mask);
    for(auto& p:map.points) {
        auto q=patch(gray,std::lround(p.x*width/128.)-8,std::lround(p.y*height/128.)-8,17);
        for(double v:{double(p.x),double(p.y),double(p.angle),double(p.type),q.coherence,q.spread/255.})*out++=v;
    }
    return static_cast<int>(map.points.size());
}
API void* cylinder(const double* points,int n,const unsigned char* mask,unsigned long long keep) {
    geometry::Map map;
    std::copy_n(mask,256,map.mask.begin());
    for(int i=0;i<n;++i) if(keep&(1ULL<<i)) {
        const auto* p=points+6*i;
        map.points.push_back({float(p[0]),float(p[1]),float(p[2]),0,static_cast<unsigned char>(p[3])});
    }
    return new Print(describe(map));
}
API double local(const Print* a,const Print* b,int* support) {
    auto m=compare(*a,*b);*support=m.support;return m.score;
}
API void releasePrint(Print* p) { delete p; }

// 1200 blocks; foreground, luminance bin, coherent contrast, raw mean.
API void blocks(const unsigned char* pixels,double* out) {
    auto gray=fingerprint::median3(pixels,width,height);
    for(int y=0;y<height;y+=16)for(int x=0;x<width;x+=16) {
        std::int64_t sum=0,sq=0;int dark=0;
        for(int j=0;j<16;++j)for(int i=0;i<16;++i) {
            int v=pixels[(y+j)*width+x+i];sum+=v;sq+=v*v;dark+=v<180;
        }
        auto p=patch(gray,x,y,16);
        double mu=sum/256.;
        *out++=(256*sq-sum*sum>=144LL*256*256 && dark*100>=256*8)?1.:0.;
        *out++=mu<96?0:mu<160?1:2;
        *out++=p.coherence*p.spread;
        *out++=mu;
    }
}
