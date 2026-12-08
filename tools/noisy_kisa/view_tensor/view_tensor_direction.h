#pragma once
#include <utility>

namespace fingerprint {
using TensorLog=std::vector<std::pair<int,double>>;

inline double neighborNormal(const std::vector<unsigned char>& image, int width,int height,
                             int left,int top,int block,double difference,double twiceXY,double fallback) {
    double a=2*difference,b=2*twiceXY;
    const int xs[]={left-block,left+block,left,left};
    const int ys[]={top,top,top-block,top+block};
    for (int k=0;k<4;++k) {
        if (xs[k]<1 || ys[k]<1 || xs[k]>=width-1 || ys[k]>=height-1) continue;
        for (int y=ys[k];y<std::min(ys[k]+block,height-1);++y)
            for (int x=xs[k];x<std::min(xs[k]+block,width-1);++x) {
                const auto* p=image.data()+y*width+x;
                const int gx=p[1]-p[-1],gy=p[width]-p[-width];
                a+=gx*gx-gy*gy;
                b+=2*gx*gy;
            }
    }
    return (a==0 && b==0) ? fallback : 0.5*std::atan2(b,a);
}
}
