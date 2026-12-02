#include "matching/minutiae_geometry.h"
#include "feature/median3.h"
#include "tiff_image.h"
#include <fstream>
#include <iomanip>
#include <iostream>

namespace {
geometry::Map extract(const fvc::GrayImage& image) {
    const int w = image.width, h = image.height;
    const auto gray = fingerprint::median3(image.pixels.data(), w, h);
    std::vector<unsigned char> ridge(w*h), contrast(w*h);
    for (int y = 8; y < h-8; ++y) for (int x = 8; x < w-8; ++x) {
        int sum = 0, low = 255, high = 0;
        for (int dy = -8; dy <= 8; dy += 2) for (int dx = -8; dx <= 8; dx += 2) {
            const int v = gray[(y+dy)*w+x+dx];
            sum += v;
            low = std::min(low,v);
            high = std::max(high,v);
        }
        contrast[y*w+x] = high-low;
        ridge[y*w+x] = high-low >= 32 && 81*(gray[y*w+x]+4) < sum;
    }
    const int offsets[] = {-w,-w+1,1,w+1,w,w-1,-1,-w-1};
    auto neighbors = [&](int i) {
        std::array<int,8> p{};
        for (int k=0;k<8;++k) p[k] = ridge[i+offsets[k]];
        return p;
    };
    auto crossings = [](const auto& p) {
        int runs=0;
        for (int k=0;k<8;++k) runs += p[k] && !p[(k+7)%8];
        return runs;
    };
    bool changed;
    do {
        changed=false;
        for (int pass=0;pass<2;++pass) {
            std::vector<int> remove;
            for (int i=w+1;i<w*(h-1)-1;++i) if (ridge[i]) {
                auto p=neighbors(i);
                const auto count=std::count(p.begin(),p.end(),1);
                if (count<2 || count>6 || crossings(p)!=1) continue;
                const bool protect=pass ? (p[0]*p[2]*p[6] || p[0]*p[4]*p[6])
                                        : (p[0]*p[2]*p[4] || p[2]*p[4]*p[6]);
                if (!protect) remove.push_back(i);
            }
            for (int i: remove) ridge[i]=0;
            changed |= !remove.empty();
        }
    } while (changed);
    geometry::Map result;
    std::vector<geometry::Point> candidates;
    for (int y=16;y<h-16;++y) for(int x=16;x<w-16;++x) {
        const int i=y*w+x;
        if (contrast[i]<48) continue;
        const float px=128.f*x/w, py=128.f*y/h;
        result.mask[int(py/8)*16+int(px/8)]=1;
        if (!ridge[i]) continue;
        auto p=neighbors(i);
        const int runs=crossings(p);
        if (runs!=1 && runs!=3) continue;
        double xx=0, yy=0, xy=0;
        for(int dy=-4;dy<=4;++dy) for(int dx=-4;dx<=4;++dx) {
            const int at=i+dy*w+dx;
            const int gx=gray[at+1]-gray[at-1], gy=gray[at+w]-gray[at-w];
            xx+=gx*gx; yy+=gy*gy; xy+=gx*gy;
        }
        const double quality=std::hypot(xx-yy,2*xy)/std::max(1.,xx+yy);
        float angle=float(.5*std::atan2(2*xy,xx-yy)+geometry::pi/2);
        if (runs==1) {
            const auto k=std::find(p.begin(),p.end(),1)-p.begin();
            const double neighborAngle=(k-2)*geometry::pi/4;
            if (std::cos(angle-neighborAngle)<0) angle+=float(geometry::pi);
        }
        candidates.push_back({px,py,angle,float(quality*contrast[i]),static_cast<unsigned char>(runs==1?1:2)});
    }
    std::stable_sort(candidates.begin(),candidates.end(),[](const auto& a,const auto& b){return a.quality>b.quality;});
    for (const auto& p:candidates) {
        if (std::none_of(result.points.begin(),result.points.end(),[&](const auto& q){return std::hypot(p.x-q.x,p.y-q.y)<4;}))
            result.points.push_back(p);
        if (result.points.size()==36) break;
    }
    return result;
}
}

int main(int argc,char** argv) {
    try {
        if (argc!=3) throw std::runtime_error("Expected image directory and output CSV");
        std::vector<geometry::Map> maps;
        for(int id=101;id<=110;++id) for(int shot=1;shot<=8;++shot)
            maps.push_back(extract(fvc::readTiff(std::filesystem::path(argv[1])/
                (std::to_string(id)+"_"+std::to_string(shot)+".tif"))));
        std::ofstream scores(argv[2]);
        scores << "i,j,valid,local,pairs_ab,pairs_ba,typed_ab,typed_ba,overlap_ab,overlap_ba\n"
               << std::setprecision(12);
        for(size_t i=0;i<maps.size();++i) for(size_t j=i+1;j<maps.size();++j) {
            geometry::MatchEvidence ab, ba;
            const auto forward=geometry::directed(maps[i],maps[j], &ab);
            const auto reverse=geometry::directed(maps[j],maps[i], &ba);
            scores<<i<<','<<j<<','<<(forward.valid && reverse.valid)<<','<<(forward.score+reverse.score)/2
                  <<','<<ab.pairs<<','<<ba.pairs<<','<<ab.agreeingTypes<<','<<ba.agreeingTypes
                  <<','<<ab.foregroundOverlap<<','<<ba.foregroundOverlap<<'\n';
        }
        scores.close();
        if (!scores) throw std::runtime_error("Could not write pair scores");
    } catch(const std::exception& error) {std::cerr<<error.what()<<'\n';return 1;}
}
