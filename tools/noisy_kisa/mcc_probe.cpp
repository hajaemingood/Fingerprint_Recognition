#include "feature/skeleton_minutiae.h"
#include "tiff_image.h"
#include <chrono>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {
using Bits = std::uint64_t;
using Clock = std::chrono::steady_clock;
constexpr double pi = geometry::pi;
constexpr int directions = 6;
struct Cylinder {
    Bits valid = 0;
    std::array<Bits, directions> active{};
};
using Print = std::vector<Cylinder>;
int count(Bits bits) { return __builtin_popcountll(bits); }

Print describe(const geometry::Map& map) {
    Print result;
    for (const auto& center : map.points) {
        if (center.type != 1) continue; // Endings provide an oriented reference frame.
        const double cs = std::cos(center.angle), sn = std::sin(center.angle);
        struct Neighbor { double x, y, angle; };
        std::vector<Neighbor> neighbors;
        int inner = 0;
        for (const auto& point : map.points) {
            if (&center == &point) continue;
            const double dx = point.x-center.x, dy = point.y-center.y;
            const double radius = std::hypot(dx,dy);
            if (radius > 30) continue;
            inner += radius <= 24;
            neighbors.push_back({cs*dx+sn*dy, -sn*dx+cs*dy, point.angle-center.angle});
        }
        if (inner < 3) continue;
        Cylinder cylinder;
        int occupied = 0;
        for (int i=0; i<64; ++i) {
            const double x = (i%8-3.5)*6, y = (i/8-3.5)*6;
            if (x*x+y*y > 24*24 || !map.inside(center.x+cs*x-sn*y, center.y+sn*x+cs*y)) continue;
            const Bits bit = Bits{1} << i;
            cylinder.valid |= bit;
            std::array<double,directions> mass{};
            for (const auto& n : neighbors) {
                const double dx = x-n.x, dy = y-n.y, dist2 = dx*dx+dy*dy;
                if (dist2 > 100.) continue;
                for (int bin=0; bin<directions; ++bin) {
                    const double angle = std::remainder(n.angle - bin*pi/directions, pi);
                    mass[bin] += std::exp(-dist2/32. - angle*angle/(2*(pi/9)*(pi/9)));
                }
            }
            for (int bin=0; bin<directions; ++bin) {
                if (mass[bin] >= .55) {
                    cylinder.active[bin] |= bit;
                    ++occupied;
                }
            }
        }
        if (count(cylinder.valid)>=24 && occupied>=6) result.push_back(cylinder);
    }
    return result;
}

double similarity(const Cylinder& a, const Cylinder& b) {
    const Bits common = a.valid & b.valid;
    if (count(common)<24) return 0;
    int na=0, nb=0, diff=0;
    for (int k=0; k<directions; ++k) {
        const Bits x = a.active[k]&common, y = b.active[k]&common;
        na+=count(x); nb+=count(y); diff+=count(x^y);
    }
    if (std::min(na,nb)<6) return 0;
    return 1-std::sqrt(diff)/(std::sqrt(na)+std::sqrt(nb));
}

struct Match { double score; int support; };
Match compare(const Print& a, const Print& b) {
    using Best = std::pair<double,int>;
    std::vector<Best> ab(a.size(), {0,-1}), ba(b.size(), {0,-1});
    for (int i=0; i<int(a.size()); ++i) for (int j=0; j<int(b.size()); ++j) {
        const double score = similarity(a[i],b[j]);
        if (score>ab[i].first) ab[i]={score,j};
        if (score>ba[j].first) ba[j]={score,i};
    }
    std::vector<double> mutual;
    for (int i=0; i<int(ab.size()); ++i) {
        const auto [value,j] = ab[i];
        if (j>=0 && ba[j].second==i) mutual.push_back(value);
    }
    if (mutual.size()<4) return {-1,int(mutual.size())};
    std::partial_sort(mutual.begin(),mutual.begin()+4,mutual.end(),std::greater<double>());
    return {(mutual[0]+mutual[1]+mutual[2]+mutual[3])/4,int(mutual.size())};
}
}

int main(int argc,char** argv) {
    try {
        if (argc != 3) throw std::runtime_error("Expected captures.csv and pairs.csv destinations");
        std::ofstream captures(argv[1]), pairs(argv[2]);
        captures.exceptions(std::ios::badbit|std::ios::failbit);
        pairs.exceptions(std::ios::badbit|std::ios::failbit);
        captures << "i,points,endings,cylinders,extract_ms\n";
        pairs << "i,j,local,support\n" << std::setprecision(17);
        std::vector<std::pair<int,Print>> templates;
        int index; std::string path;
        while (std::cin>>index && std::getline(std::cin>>std::ws,path)) {
            auto image=fvc::readTiff(path);
            const auto begin=Clock::now();
            auto map=fingerprint::skeletonMinutiae(image.pixels.data(),image.width,image.height);
            auto cylinders=describe(map);
            auto ms=std::chrono::duration<double,std::milli>(Clock::now()-begin).count();
            auto endings=std::count_if(map.points.begin(),map.points.end(),[](auto& p){return p.type==1;});
            captures<<index<<','<<map.points.size()<<','<<endings<<','<<cylinders.size()<<','<<ms<<'\n';
            templates.emplace_back(index,std::move(cylinders));
        }
        for (size_t i=0;i<templates.size();++i) for (size_t j=i+1;j<templates.size();++j) {
            auto m=compare(templates[i].second,templates[j].second);
            auto reverse=compare(templates[j].second,templates[i].second);
            if (m.support!=reverse.support || m.score!=reverse.score) throw std::runtime_error("Asymmetric local score");
            pairs<<templates[i].first<<','<<templates[j].first<<','<<m.score<<','<<m.support<<'\n';
        }
        return 0;
    } catch (const std::exception& e) {
        std::cerr<<e.what()<<'\n';
        return 1;
    }
}
