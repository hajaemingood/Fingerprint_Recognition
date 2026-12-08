#include <stdexcept>
#include "feature/denoising_quality.h"
#include "feature/directional_denoising.h"
#include "feature/impulse_repair.h"
#include "image_transform.h"
#include "tiff_image.h"
#include <fstream>
#include <iomanip>
#include <iostream>

namespace {
using Point=geometry::Point;
struct Shape {std::array<double,3> edge,angle;double turn;bool valid;};
Shape shape(Point a,Point b,Point c) {
    std::array<double,3> e{std::hypot(b.x-c.x,b.y-c.y),std::hypot(c.x-a.x,c.y-a.y),std::hypot(a.x-b.x,a.y-b.y)};
    auto mm=std::minmax_element(e.begin(),e.end());
    double cross=(b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);
    Shape v{e,{},cross,*mm.first>=8 && *mm.second<=4*(*mm.first) && std::abs(cross)>1e-6};
    if(!v.valid)return v;
    for(int i=0;i<3;++i) {
        double l=e[(i+1)%3],r=e[(i+2)%3];
        v.angle[i]=std::acos(std::clamp((l*l+r*r-e[i]*e[i])/(2*l*r),-1.,1.));
        v.edge[i]/=e[0]+e[1]+e[2];
    }
    return v;
}
using V=std::array<double,3>;
V triangle(const geometry::Map& a,const geometry::Map& b) {
    geometry::MatchEvidence ev;
    geometry::AlignmentTrace trace;
    geometry::directed(a,b,&ev,&trace);
    if(!ev.aligned || ev.pairs<3)return {double(ev.pairs),0,NAN};
    auto p=a.points[trace.sourceAnchor],q=b.points[trace.targetAnchor];
    double rot=std::remainder(q.angle-p.angle,2*geometry::pi),c=std::cos(rot),s=std::sin(rot);
    auto transform=[&](double x,double y) {
        return std::array<double,2>{q.x+c*(x-p.x)-s*(y-p.y),q.y+s*(x-p.x)+c*(y-p.y)};
    };
    auto quad=[](double x,double y){return (x>=64)+2*(y>=64);};
    std::array<bool,4> common{},covered{};
    for(int k=0;k<256;++k) if(a.mask[k]) {
        auto [x,y]=transform(8*(k%16)+4,8*(k/16)+4);
        if(b.inside(x,y))common[quad(x,y)]=true;
    }
    std::array<bool,36> used{};
    std::vector<std::pair<Point,Point>> aligned;
    for(auto& src:a.points) {
        auto [x,y]=transform(src.x,src.y);
        if(!b.inside(x,y))continue;
        double limit=16;int index=-1;
        for(size_t j=0;j<b.points.size();++j) {
            auto& dst=b.points[j];
            double dx=x-dst.x,dy=y-dst.y,d=dx*dx+dy*dy;
            if(!used[j] && d<limit && std::abs(std::remainder(dst.angle-src.angle-rot,2*geometry::pi))<geometry::pi/4) {
                limit=d;index=int(j);
            }
        }
        if(index<0)continue;
        used[index]=true;auto dst=b.points[index];aligned.emplace_back(src,dst);
        covered[quad(dst.x,dst.y)]=true;
    }
    if(used!=trace.matchedTargets)throw std::runtime_error("Alignment replay mismatch");
    int count=0,consistent=0,occupied=0;
    for(int i=0;i<4;++i)occupied+=common[i]&&covered[i];
    for(size_t i=0;i<aligned.size();++i)for(size_t j=i+1;j<aligned.size();++j)for(size_t k=j+1;k<aligned.size();++k) {
        auto u=shape(aligned[i].first,aligned[j].first,aligned[k].first);
        auto v=shape(aligned[i].second,aligned[j].second,aligned[k].second);
        if(!u.valid || !v.valid)continue;
        ++count;
        bool good=u.turn*v.turn>0;
        for(int h=0;h<3;++h)
            good &= std::max(u.edge[h],v.edge[h])<=1.15*std::min(u.edge[h],v.edge[h]) &&
                    std::abs(u.angle[h]-v.angle[h])<=12*geometry::pi/180;
        consistent+=good;
    }
    return {double(ev.pairs),double(occupied)/std::max(1,int(std::count(common.begin(),common.end(),true))),
            count?double(consistent)/count:NAN};
}
}
int main(int argc,char** argv) {
    try {
        if(argc!=8 && argc!=9)throw std::runtime_error("Expected action, image folder, mask, rotation, image CSV, pair CSV, pixel CSV, optional probe directory");
        std::string action=argv[1];int mask=std::stoi(argv[3]),angle=std::stoi(argv[4]);
        std::ofstream shots(argv[5]),pairs(argv[6]),pixels(argv[7]);
        if(!shots||!pairs||!pixels)throw std::runtime_error("Open failed");
        shots<<"i,residual,coherence,dir_gate,quality_gate,dir_changed,quality_changed,impulse,near,near_end,near_branch,area\n"<<std::setprecision(14);
        pairs<<"i,j,matches,spread,triangle\n"<<std::setprecision(14);
        pixels<<"i,x,y,old,repaired,near_type\n";
        std::array<geometry::Map,80> gallery,probe;
        for(int i=0;i<80;++i) {
            if(!(mask&(1<<(i/8))))continue;
            auto im=fvc::readTiff(std::filesystem::path(argv[2])/(std::to_string(101+i/8)+"_"+std::to_string(1+i%8)+".tif"));
            auto w=im.width,h=im.height;
            if(action=="triangle") {
                gallery[i]=fingerprint::skeletonMinutiae(im.pixels.data(),w,h);
                if(argc==9)im=fvc::readTiff(std::filesystem::path(argv[8])/(std::to_string(101+i/8)+"_"+std::to_string(1+i%8)+".tif"));
                if(angle)fvc::Rotation(angle).apply(im,0);
                probe[i]=(angle||argc==9)?fingerprint::skeletonMinutiae(im.pixels.data(),w,h):gallery[i];
            } else if(action=="direction") {
                if(angle)fvc::Rotation(angle).apply(im,0);
                auto filtered=fingerprint::median3(im.pixels.data(),w,h);
                double residual=fingerprint::medianResidual(im.pixels.data(),filtered);
                double coh=fingerprint::medianBlockCoherence(filtered,w,h);
                bool dir=residual>=21.09145,qual=dir&&coh>=.45;
                int changed=0;
                if(dir) {
                    auto v=fingerprint::denoiseAlongRidges(im.pixels.data(),filtered,w,h,21.09145);
                    for(size_t j=0;j<v.size();++j)changed+=v[j]!=filtered[j];
                }
                shots<<i<<','<<residual<<','<<coh<<','<<dir<<','<<qual<<','<<changed<<','<<(qual?changed:0)<<",0,0,0,0,"<<w*h<<'\n';
            } else if(action=="repair") {
                if(angle)fvc::Rotation(angle).apply(im,0);
                auto v=fingerprint::repairImpulse(im.pixels.data(),w,h);
                auto near=fingerprint::minutiaNeighborhood(im.pixels.data(),w,h);
                int changed=0,n=0,end=0,fork=0;
                for(size_t j=0;j<v.size();++j)if(v[j]!=im.pixels[j]) {
                    ++changed;n+=near[j]!=0;end+=(near[j]&1)!=0;fork+=(near[j]&2)!=0;
                    pixels<<i<<','<<j%w<<','<<j/w<<','<<int(im.pixels[j])<<','<<int(v[j])<<','<<int(near[j])<<'\n';
                }
                shots<<i<<",0,0,0,0,0,0,"<<changed<<','<<n<<','<<end<<','<<fork<<','<<w*h<<'\n';
            } else throw std::runtime_error("Unknown action");
        }
        if(action=="triangle")for(int i=0;i<80;++i)for(int j=i+1;j<80;++j) {
            if(!(mask&(1<<(i/8)))||!(mask&(1<<(j/8))))continue;
            const auto ab=triangle(gallery[i],probe[j]),ba=triangle(probe[j],gallery[i]);
            pairs<<i<<','<<j;
            for(int k=0;k<3;++k) {pairs<<',';if(std::isfinite(ab[k]+ba[k]))pairs<<(ab[k]+ba[k])/2;}
            pairs<<'\n';
        }
        shots.close();pairs.close();pixels.close();
        if(!shots||!pairs||!pixels)throw std::runtime_error("CSV write failed");
    } catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
