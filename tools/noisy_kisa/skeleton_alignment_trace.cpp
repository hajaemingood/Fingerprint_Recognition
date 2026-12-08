#include "feature/skeleton_minutiae.h"
#include "image_transform.h"
#include "tiff_image.h"
#include <iomanip>
#include <iostream>

namespace {
geometry::Map extract(const fvc::GrayImage& image) {
    return fingerprint::skeletonMinutiae(image.pixels.data(), image.width, image.height);
}

struct XY { double x, y; };
struct Transform {
    double c, s, dx, dy;
    XY operator()(XY v) const { return {dx+c*v.x-s*v.y, dy+s*v.x+c*v.y}; }
};

Transform transform(const geometry::Map& a, const geometry::Map& b, const geometry::AlignmentTrace& tr) {
    const auto& p = a.points.at(tr.sourceAnchor);
    const auto& q = b.points.at(tr.targetAnchor);
    const double angle = std::remainder(q.angle-p.angle,2*geometry::pi);
    const double c = std::cos(angle), s = std::sin(angle);
    return {c,s,q.x-c*p.x+s*p.y,q.y-s*p.x-c*p.y};
}

double roundTrip(const Transform& ab, const Transform& ba) {
    const XY points[] = {{64,64},{32,64},{96,64},{64,32},{64,96}};
    double sum = 0;
    for (const auto& p : points) {
        const auto q = ba(ab(p));
        sum += (p.x-q.x)*(p.x-q.x) + (p.y-q.y)*(p.y-q.y);
    }
    return std::sqrt(sum/5);
}

void traceBank(const std::filesystem::path& directory, int mask, int angle) {
    if (mask<=0 || mask>1023) throw std::runtime_error("Invalid finger mask");
    std::array<geometry::Map,80> originals, rotated;
    const auto& probes = angle ? rotated : originals;
    for (int i=0; i<80; ++i) {
        if (!(mask & (1<<(i/8)))) continue;
        auto image = fvc::readTiff(directory/(std::to_string(101+i/8)+"_"+std::to_string(1+i%8)+".tif"));
        originals[i] = extract(image);
        if (angle) {
            fvc::Rotation(angle).apply(image,0);
            rotated[i] = extract(image);
        }
    }
    std::cout << "i,j,valid,local,cycle_rms\n" << std::setprecision(12);
    for (int i=0; i<80; ++i) for (int j=i+1; j<80; ++j) {
        if (!(mask & (1<<(i/8))) || !(mask & (1<<(j/8)))) continue;
        const auto& a = originals[i];
        const auto& b = probes[j];
        geometry::AlignmentTrace forward, reverse;
        const auto ab = geometry::directed(a,b,nullptr,&forward);
        const auto ba = geometry::directed(b,a,nullptr,&reverse);
        const bool valid = ab.valid && ba.valid;
        std::cout << i << ',' << j << ',' << valid << ',' << (ab.score+ba.score)/2 << ',';
        if (valid) {
            const auto t = transform(a,b,forward), u = transform(b,a,reverse);
            std::cout << std::max(roundTrip(t,u),roundTrip(u,t));
        }
        std::cout << '\n';
    }
}

int quadrant(double x, double y) {
    return int(x >= 64) + 2 * int(y >= 64);
}

void traceDirection(const geometry::Map& source, const geometry::Map& target, const char* direction) {
    geometry::MatchEvidence evidence;
    geometry::AlignmentTrace trace;
    const auto match = geometry::directed(source, target, &evidence, &trace);
    if (!evidence.aligned) throw std::runtime_error("No winning alignment for diagnostic pair");
    const auto& p = source.points.at(trace.sourceAnchor);
    const auto& q = target.points.at(trace.targetAnchor);
    const double angle = std::remainder(q.angle - p.angle, 2 * geometry::pi);
    const double c = std::cos(angle), s = std::sin(angle);
    std::array<int, 4> active{}, overlap{}, matches{};
    for (int i = 0; i < 256; ++i) {
        if (!source.mask[i]) continue;
        const int x = 8 * (i % 16) + 4, y = 8 * (i / 16) + 4;
        const int k = quadrant(x, y);
        ++active[k];
        overlap[k] += target.inside(q.x + c*(x-p.x) - s*(y-p.y), q.y + s*(x-p.x) + c*(y-p.y));
    }
    for (size_t i = 0; i < target.points.size(); ++i) {
        if (trace.matchedTargets.at(i)) ++matches[quadrant(target.points[i].x, target.points[i].y)];
    }
    const char* names[] = {"top_left","top_right","bottom_left","bottom_right"};
    for (int i = 0; i < 4; ++i) {
        std::cout << direction << ',' << names[i] << ',' << active[i] << ',' << overlap[i] << ','
                  << matches[i] << ',' << evidence.agreeingTypes << ',' << match.score << '\n';
    }
}
}

int main(int argc, char** argv) {
    try {
        if (argc==5 && std::string(argv[1])=="--bank") {
            traceBank(argv[2],std::stoi(argv[3]),std::stoi(argv[4]));
            return 0;
        }
        if (argc != 3) throw std::runtime_error("Expected source and target TIFF paths");
        const auto a = extract(fvc::readTiff(argv[1])), b = extract(fvc::readTiff(argv[2]));
        std::cout << "direction,quadrant,source_active,source_overlap,target_matches,typed_total,score\n"
                  << std::setprecision(12);
        traceDirection(a, b, "ab");
        traceDirection(b, a, "ba");
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
