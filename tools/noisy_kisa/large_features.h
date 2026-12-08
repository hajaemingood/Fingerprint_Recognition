#pragma once
#include "feature/skeleton_minutiae.h"
#include <cstdint>
#include <limits>

namespace large_study {
// Fixed-size serialized extension, with no pointers or images needed at matching time.
struct Local {
    std::array<unsigned char,256> mask{};
    std::array<signed char,256> ox{},oy{};
    std::array<float,36> x{},y{},angle{};
    std::array<unsigned char,36> types{};
    std::array<std::array<unsigned char,81>,36> patches{};
    unsigned count=0;
};
inline float tensor(const unsigned char* pixels,int w,int h,Local* local) {
    double total=0;
    int blocks=0;
    for(int k=0;k<256;++k) {
        int lo=255,hi=0;
        double xx=0,xy=0,yy=0;
        for(int y=std::max(1,k/16*h/16);y<std::min(h-1,(k/16+1)*h/16);++y) {
            for(int x=std::max(1,k%16*w/16);x<std::min(w-1,(k%16+1)*w/16);++x) {
                const auto* p=pixels+y*w+x;
                int dx=p[1]-p[-1],dy=p[w]-p[-w];
                lo=std::min(lo,int(*p)); hi=std::max(hi,int(*p));
                xx+=dx*dx; xy+=dx*dy; yy+=dy*dy;
            }
        }
        double norm=std::hypot(xx-yy,2*xy);
        if(hi-lo<32 || norm==0) continue;
        total+=norm/(xx+yy); ++blocks;
        if(local) {
            local->ox[k]=std::lround(127*(xx-yy)/norm);
            local->oy[k]=std::lround(254*xy/norm);
        }
    }
    return blocks ? float(total/blocks) : 0.f;
}

inline Local extract(const unsigned char* pixels,int w,int h) {
    Local local{};
    const auto map=fingerprint::skeletonMinutiae(pixels,w,h);
    local.count=static_cast<unsigned>(map.points.size());
    local.mask=map.mask;
    tensor(pixels,w,h,&local);
    for(unsigned i=0;i<local.count;++i) {
        const auto& p=map.points[i];
        local.x[i]=p.x; local.y[i]=p.y; local.angle[i]=p.angle; local.types[i]=p.type;
        double c=std::cos(p.angle),s=std::sin(p.angle);
        for(int y=-4;y<=4;++y) for(int x=-4;x<=4;++x) {
            int px=std::clamp(int(std::lround((p.x+c*x-s*y)*w/128)),0,w-1);
            int py=std::clamp(int(std::lround((p.y+s*x+c*y)*h/128)),0,h-1);
            local.patches[i][(y+4)*9+x+4]=pixels[py*w+px];
        }
    }
    return local;
}
inline geometry::Map mapOf(const Local& local) {
    geometry::Map map;
    map.mask=local.mask;
    if(local.count>36) throw std::runtime_error("Invalid skeleton size");
    for(unsigned i=0;i<local.count;++i)
        map.points.push_back({local.x[i],local.y[i],local.angle[i],0,local.types[i]});
    return map;
}

inline double correlation(const std::array<unsigned char,81>& a,const std::array<unsigned char,81>& b) {
    double x=0,y=0,xx=0,yy=0,xy=0;
    for(unsigned i=0;i<a.size();++i) {
        x+=a[i]; y+=b[i]; xx+=a[i]*a[i]; yy+=b[i]*b[i]; xy+=a[i]*b[i];
    }
    double norm=std::sqrt((81*xx-x*x)*(81*yy-y*y));
    return norm ? (81*xy-x*y)/norm : NAN;
}
using Values=std::array<double,3>;
inline Values directedValues(const Local& a,const Local& b,const geometry::Map& ma,const geometry::Map& mb) {
    Values out{NAN,NAN,NAN};
    geometry::MatchEvidence evidence;
    geometry::AlignmentTrace trace;
    geometry::directed(ma,mb,&evidence,&trace);
    if(!evidence.aligned || evidence.pairs<4) return out;
    auto p=ma.points[trace.sourceAnchor],q=mb.points[trace.targetAnchor];
    double rot=std::remainder(q.angle-p.angle,2*geometry::pi);
    double c=std::cos(rot),s=std::sin(rot),c2=std::cos(2*rot),s2=std::sin(2*rot);
    auto transform=[&](double x,double y) {
        return std::array<double,2>{q.x+c*(x-p.x)-s*(y-p.y),q.y+s*(x-p.x)+c*(y-p.y)};
    };
    auto quadrant=[](double x,double y) {return (x>=64)+2*(y>=64);};
    std::array<bool,4> common{},occupied{};
    int overlap=0,oriented=0;
    double agreement=0;
    for(int k=0;k<256;++k) {
        if(!a.mask[k]) continue;
        auto [x,y]=transform(8*(k%16)+4,8*(k/16)+4);
        if(!mb.inside(x,y)) continue;
        ++overlap; common[quadrant(x,y)]=true;
        const int l=int(y/8)*16+int(x/8);
        double ax=a.ox[k],ay=a.oy[k],bx=b.ox[l],by=b.oy[l];
        double norm=std::hypot(ax,ay)*std::hypot(bx,by);
        if(!norm) continue;
        ++oriented;
        agreement+=((c2*ax-s2*ay)*bx+(s2*ax+c2*ay)*by)/norm;
    }
    if(overlap<8) return out;
    if(oriented>=8) out[0]=agreement/oriented;
    std::array<bool,36> used{};
    double corr=0;
    int patches=0;
    for(unsigned i=0;i<a.count;++i) {
        auto [x,y]=transform(a.x[i],a.y[i]);
        if(!mb.inside(x,y)) continue;
        int best=-1;
        double limit=16.;
        for(unsigned j=0;j<b.count;++j) {
            double dx=x-b.x[j],dy=y-b.y[j],d=dx*dx+dy*dy;
            if(!used[j] && d<limit && std::abs(std::remainder(b.angle[j]-a.angle[i]-rot,2*geometry::pi))<geometry::pi/4) {
                best=int(j); limit=d;
            }
        }
        if(best<0) continue;
        used[best]=true;
        occupied[quadrant(b.x[best],b.y[best])]=true;
        double ncc=correlation(a.patches[i],b.patches[best]);
        if(std::isfinite(ncc)) {corr+=ncc; ++patches;}
    }
    if(used!=trace.matchedTargets) throw std::runtime_error("Correspondence replay mismatch");
    if(patches>=4) out[1]=corr/patches;
    int filled=0;
    for(int i=0;i<4;++i) filled+=occupied[i]&&common[i];
    out[2]=double(filled)/std::count(common.begin(),common.end(),true);
    return out;
}
inline Values compare(const Local& a,const Local& b) {
    const auto ma=mapOf(a),mb=mapOf(b);
    auto x=directedValues(a,b,ma,mb),y=directedValues(b,a,mb,ma);
    for(int k=0;k<3;++k) x[k]=(x[k]+y[k])/2;
    return x;
}
}
