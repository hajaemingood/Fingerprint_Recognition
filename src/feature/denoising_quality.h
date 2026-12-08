#pragma once
#include <algorithm>
#include <cmath>
#include <vector>

namespace fingerprint {
inline double medianBlockCoherence(const std::vector<unsigned char>& image,int w,int h) {
    double total=0;
    int blocks=0;
    for(int y0=1;y0<h-1;y0+=16) for(int x0=1;x0<w-1;x0+=16) {
        double xx=0,yy=0,xy=0;
        int lo=255,hi=0;
        for(int y=y0;y<std::min(y0+16,h-1);++y) for(int x=x0;x<std::min(x0+16,w-1);++x) {
            const auto* p=image.data()+y*w+x;
            const int gx=p[1]-p[-1],gy=p[w]-p[-w];
            xx+=gx*gx; yy+=gy*gy; xy+=gx*gy;
            lo=std::min(lo,int(*p)); hi=std::max(hi,int(*p));
        }
        if(hi-lo>=32 && xx+yy>0) {total+=std::hypot(xx-yy,2*xy)/(xx+yy); ++blocks;}
    }
    return blocks ? total/blocks : 0.;
}
}
