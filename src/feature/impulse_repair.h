#pragma once
#include <algorithm>
#include <array>
#include <vector>
#include "skeleton_minutiae.h"

namespace fingerprint {
inline std::vector<unsigned char> minutiaNeighborhood(const unsigned char* image,int w,int h) {
    const auto map=skeletonMinutiae(image,w,h);
    std::vector<unsigned char> nearby(w*h);
    for(const auto& p:map.points) {
        const int left=std::max(0,int((p.x-4)*w/128)),right=std::min(w-1,int((p.x+4)*w/128)+1);
        const int top=std::max(0,int((p.y-4)*h/128)),bottom=std::min(h-1,int((p.y+4)*h/128)+1);
        for(int y=top;y<=bottom;++y) for(int x=left;x<=right;++x) {
            double dx=128.*x/w-p.x,dy=128.*y/h-p.y;
            if(dx*dx+dy*dy<=16) nearby[y*w+x]|=p.type;
        }
    }
    return nearby;
}
inline std::vector<unsigned char> repairImpulse(const unsigned char* image,int w,int h,
                                                  const std::vector<unsigned char>& preserve={}) {
    std::vector<unsigned char> result(image,image+w*h);
    for(int y=1;y<h-1;++y) for(int x=1;x<w-1;++x) {
        const int i=y*w+x,center=image[i];
        if((center!=0 && center!=255) || (!preserve.empty() && preserve[i])) continue;
        std::array<unsigned char,8> neighbors{};
        int n=0;
        for(int dy=-1;dy<=1;++dy) for(int dx=-1;dx<=1;++dx)
            if(dx||dy)neighbors[n++]=image[i+dy*w+dx];
        std::sort(neighbors.begin(),neighbors.end());
        if((center==0 && neighbors[1]>=40) || (center==255 && neighbors[6]<=215))
            result[i]=static_cast<unsigned char>((neighbors[3]+neighbors[4]+1)/2);
    }
    return result;
}
}
