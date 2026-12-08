#pragma once
#include <algorithm>
#include <array>
#include <cstdlib>

inline int noiseLevel(const unsigned char* image,int w,int h) {
    std::array<int,256> bins{};
    int n=0;
    for(int y=h/4;y+1<3*h/4;y+=2) {
        for(int x=w/4;x+1<3*w/4;x+=2) {
            const auto* p=image+y*w+x;
            const int detail=std::abs(int(p[0])-p[1]-p[w]+p[w+1]);
            ++bins[std::min(detail,255)];
            ++n;
        }
    }
    int accumulated=0;
    for(int q=0;q<256;++q) {
        accumulated+=bins[q];
        if(accumulated>(n-1)/2)return q;
    }
    return 0;
}
