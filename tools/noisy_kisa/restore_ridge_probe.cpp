#include "study_skeleton.h"
#include "tiff_image.h"
#include <fstream>
#include <iostream>
#include <stdexcept>

struct Descriptor {
    geometry::Map map;
    std::array<std::array<int,36>,36> counts{};
};

int intervening(const geometry::Point& a,const geometry::Point& b,const geometry::Map& map,
                const std::vector<unsigned char>& binary,const std::vector<unsigned char>& contrast,int w,int h) {
    const double span=std::hypot(a.x-b.x,a.y-b.y);
    if(span<16 || span>64)return -1;
    const int x0=std::lround(a.x*w/128.),x1=std::lround(b.x*w/128.);
    const int y0=std::lround(a.y*h/128.),y1=std::lround(b.y*h/128.);
    const int steps=std::max(std::abs(x1-x0),std::abs(y1-y0));
    int runs=0;
    bool previous=false,first=false;
    for(int t=0;t<=steps;++t) {
        const int x=x0+std::lround(double((x1-x0)*t)/steps);
        const int y=y0+std::lround(double((y1-y0)*t)/steps);
        if(!map.inside(128.*x/w,128.*y/h) || contrast[y*w+x]<32)return -1;
        const bool on=binary[y*w+x]!=0;
        if(!t)first=on;
        runs+=on && !previous;
        previous=on;
    }
    return std::max(0,runs-int(first)-int(previous));
}

Descriptor extract(const fvc::GrayImage& im) {
    Descriptor d;
    std::vector<unsigned char> binary,contrast;
    d.map=fingerprint::skeletonMinutiae(im.pixels.data(),im.width,im.height,&binary,&contrast);
    for(size_t i=0;i<d.map.points.size();++i)
        for(size_t j=i+1;j<d.map.points.size();++j)
            d.counts[i][j]=d.counts[j][i]=intervening(d.map.points[i],d.map.points[j],d.map,binary,contrast,im.width,im.height);
    return d;
}

struct Support {int agreed=0, measured=0;};
Support support(const Descriptor& a,const Descriptor& b) {
    geometry::MatchEvidence ev;
    geometry::AlignmentTrace trace;
    geometry::directed(a.map,b.map,&ev,&trace);
    Support result;
    if(!ev.aligned)return result;
    const auto p=a.map.points[trace.sourceAnchor],q=b.map.points[trace.targetAnchor];
    const double rot=std::remainder(q.angle-p.angle,2*geometry::pi),c=std::cos(rot),s=std::sin(rot);
    std::array<bool,36> used{};
    std::vector<std::pair<int,int>> matched;
    for(size_t i=0;i<a.map.points.size();++i) {
        const auto v=a.map.points[i];
        const double x=q.x+c*(v.x-p.x)-s*(v.y-p.y), y=q.y+s*(v.x-p.x)+c*(v.y-p.y);
        if(!b.map.inside(x,y))continue;
        int nearest=-1;
        double limit=16.;
        for(size_t j=0;j<b.map.points.size();++j) {
            const auto t=b.map.points[j];
            const double dx=x-t.x,dy=y-t.y,d=dx*dx+dy*dy;
            if(!used[j] && d<limit && std::abs(std::remainder(t.angle-v.angle-rot,2*geometry::pi))<geometry::pi/4) {
                nearest=int(j);limit=d;
            }
        }
        if(nearest<0)continue;
        used[nearest]=true;
        for(const auto& pair:matched) {
            int l=a.counts[i][pair.first],r=b.counts[nearest][pair.second];
            if(l<0 || r<0)continue;
            ++result.measured;
            result.agreed+=std::abs(l-r)<=1;
        }
        matched.emplace_back(i,nearest);
    }
    if(used!=trace.matchedTargets || int(matched.size())!=ev.pairs)throw std::runtime_error("alignment replay");
    return result;
}

int main(int argc,char** argv) {
    try {
        if(argc!=5)throw std::runtime_error("expected left/right directory, mask, output");
        std::vector<Descriptor> left(80),right(80);
        int mask=std::stoi(argv[3]);
        for(int i=0;i<80;++i)if(mask&(1<<(i/8))) {
            const auto file=std::to_string(101+i/8)+"_"+std::to_string(1+i%8)+".tif";
            left[i]=extract(fvc::readTiff(std::filesystem::path(argv[1])/file));
            right[i]=std::string(argv[1])==argv[2]?left[i]:extract(fvc::readTiff(std::filesystem::path(argv[2])/file));
        }
        std::ofstream out(argv[4]);
        out<<"i,j,agreed_forward,edges_forward,agreed_reverse,edges_reverse\n";
        for(int i=0;i<80;++i)for(int j=i+1;j<80;++j)if((mask&(1<<(i/8))) && (mask&(1<<(j/8)))) {
            auto l=support(left[i],right[j]),r=support(right[j],left[i]);
            out<<i<<','<<j<<','<<l.agreed<<','<<l.measured<<','<<r.agreed<<','<<r.measured<<'\n';
        }
        out.close();
        if(!out)throw std::runtime_error("write failed");
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
