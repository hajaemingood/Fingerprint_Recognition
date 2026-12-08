#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdlib>

namespace tone_detail {
struct Features {
    int q, darkDetail, brightDetail, darkLevel, brightLevel, slope;
    bool valid;
};
using Histogram=std::array<int,256>;

inline int select(const Histogram& histogram,int rank) {
    for(int value=0;value<256;++value) {
        rank-=histogram[value];
        if(rank<0)return value;
    }
    return 255;
}

inline Features measure(const unsigned char* image,int w,int h) {
    Histogram all{},light{},low{},high{};
    int n=0,usable=0;
    auto visit=[&](auto process) {
        for(int y=h/4;y+1<3*h/4;y+=2)for(int x=w/4;x+1<3*w/4;x+=2) {
            const auto* p=image+y*w+x;
            const int detail=std::min(255,std::abs(int(p[0])+p[w+1]-p[1]-p[w]));
            const int brightness=(int(p[0])+p[1]+p[w]+p[w+1]+2)/4;
            process(brightness,detail);
        }
    };
    visit([&](int b,int v) {
        ++all[v];++n;
        if(b>=32 && b<=223){++light[b];++usable;}
    });
    Features f{select(all,(n-1)/2),-1,-1,-1,-1,0,false};
    if(usable<256)return f;
    f.darkLevel=select(light,(usable-1)/4);
    f.brightLevel=select(light,3*(usable-1)/4);
    if(f.brightLevel-f.darkLevel<24)return f;
    int nl=0,nh=0;
    visit([&](int b,int v) {
        if(b>=32 && b<=f.darkLevel){++low[v];++nl;}
        if(b>=f.brightLevel && b<=223){++high[v];++nh;}
    });
    if(nl<128 || nh<128)return f;
    f.darkDetail=select(low,(nl-1)/2);
    f.brightDetail=select(high,(nh-1)/2);
    f.slope=int(std::floor(.5+100.*(f.brightDetail-f.darkDetail)/(1+f.brightDetail+f.darkDetail)));
    f.valid=true;
    return f;
}
}
