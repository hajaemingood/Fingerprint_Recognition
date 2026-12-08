#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <vector>
namespace geometry {
constexpr double pi = 3.141592653589793;
struct Point {
    float x, y, angle, quality;
    unsigned char type = 0; // 0 unknown, 1 ridge ending, 2 bifurcation.
};
struct Map {
    std::vector<Point> points;
    std::array<unsigned char, 256> mask{};
    bool inside(double x, double y) const {
        return x >= 0 && y >= 0 && x < 128 && y < 128 && mask[int(y / 8) * 16 + int(x / 8)];
    }
};
inline Map peaks(const float *heat, const float *mask) {
    Map m;
    for (int y = 0; y < 16; ++y)
        for (int x = 0; x < 16; ++x) {
            int count = 0;
            for (int j = 0; j < 8; ++j)
                for (int i = 0; i < 8; ++i)
                    count +=
                        mask[int((y * 8 + j + .5) * 299 / 128) * 299 + int((x * 8 + i + .5) * 299 / 128)] >
                        .5f;
            m.mask[y * 16 + x] = count >= 32;
        }
    std::array<float, 128 * 128> strength{}, angle{};
    for (int y = 1; y < 127; ++y)
        for (int x = 1; x < 127; ++x) {
            double vx = 0, vy = 0;
            for (int k = 0; k < 6; ++k) {
                double v = std::max(0.f, heat[(k * 129 + y) * 129 + x]);
                strength[y * 128 + x] = std::max(strength[y * 128 + x], float(v));
                vx += v * std::cos(k * pi / 3);
                vy += v * std::sin(k * pi / 3);
            }
            angle[y * 128 + x] = std::atan2(vy, vx);
        }
    std::vector<Point> candidates;
    for (int y = 3; y < 125; ++y)
        for (int x = 3; x < 125; ++x) {
            int i = y * 128 + x;
            float q = strength[i];
            if (q < .08f || !m.inside(x, y))
                continue;
            bool peak = true;
            for (int j = -2; j <= 2; ++j)
                for (int k = -2; k <= 2; ++k)
                    if (strength[i + 128 * j + k] > q)
                        peak = false;
            if (peak)
                candidates.push_back({float(x), float(y), angle[i], q});
        }
    std::stable_sort(candidates.begin(), candidates.end(),
                     [](const Point &a, const Point &b) { return a.quality > b.quality; });
    for (auto &p : candidates) {
        if (std::none_of(m.points.begin(), m.points.end(),
                         [&](const Point &a) { return std::hypot(a.x - p.x, a.y - p.y) < 4; }))
            m.points.push_back(p);
        if (m.points.size() == 36)
            break;
    }
    return m;
}
inline Map peaks(const std::vector<float> &heat, const std::vector<float> &mask) {
    return peaks(heat.data(), mask.data());
}
// The learned map has no type channel. Use a conservative local ridge-crossing estimate
// for the stored metadata. Scoring uses only the properties evaluated in the pilot.
inline unsigned char ridgeType(const Point &p, const float *binary) {
    int cx = int((p.x + .5) * 299 / 128), cy = int((p.y + .5) * 299 / 128);
    if (cx < 6 || cy < 6 || cx + 6 >= 299 || cy + 6 >= 299)
        return 0;
    int common = -1;
    for (int radius : {4, 5, 6}) {
        bool samples[32];
        for (int k = 0; k < 32; ++k) {
            double angle = 2 * pi * k / 32;
            int x = cx + std::lround(radius * std::cos(angle)),
                y = cy + std::lround(radius * std::sin(angle));
            samples[k] = binary[299 * y + x] > .5f;
        }
        int runs = 0;
        for (int k = 0; k < 32; ++k)
            runs += samples[k] && !samples[(k + 31) % 32];
        if (common >= 0 && common != runs)
            return 0;
        common = runs;
    }
    return common == 1 ? 1 : common == 3 ? 2 : 0;
}
struct Match {
    double score = 0;
    bool valid = false;
};
struct MatchEvidence {
    int pairs = 0, agreeingTypes = 0;
    double foregroundOverlap = 0;
    bool aligned = false;
};
struct AlignmentTrace {
    size_t sourceAnchor = 0, targetAnchor = 0;
    std::array<bool, 36> matchedTargets{};
};
inline Match directed(const Map &a, const Map &b, MatchEvidence* evidence = nullptr,
                      AlignmentTrace* trace = nullptr) {
    Match best;
    MatchEvidence scratch;
    if (trace) {
        *trace = {};
        if (!evidence) evidence = &scratch;
    }
    if (evidence) *evidence = {};
    double bestEvidence = -1;
    if (a.points.size() < 6 || b.points.size() < 6)
        return best;
    for (size_t i = 0; i < std::min<size_t>(6, a.points.size()); ++i)
        for (size_t j = 0; j < std::min<size_t>(6, b.points.size()); ++j) {
            auto p = a.points[i], q = b.points[j];
            double rot = std::remainder(q.angle - p.angle, 2 * pi);
            if (std::abs(rot) > pi / 4)
                continue;
            double c = std::cos(rot), s = std::sin(rot);
            std::array<bool, 36> used{};
            int support = 0, agreeingTypes = 0, na = 0, nb = 0;
            for (auto &v : b.points)
                nb += a.inside(p.x + c * (v.x - q.x) + s * (v.y - q.y),
                               p.y - s * (v.x - q.x) + c * (v.y - q.y));
            for (auto &v : a.points) {
                double x = q.x + c * (v.x - p.x) - s * (v.y - p.y),
                       y = q.y + s * (v.x - p.x) + c * (v.y - p.y);
                if (!b.inside(x, y))
                    continue;
                ++na;
                double nearest = 16.;
                int index = -1;
                for (size_t h = 0; h < b.points.size(); ++h) {
                    auto &t = b.points[h];
                    double dx = x - t.x, dy = y - t.y, d = dx * dx + dy * dy;
                    if (!used[h] && d < nearest &&
                        std::abs(std::remainder(t.angle - v.angle - rot, 2 * pi)) < pi / 4) {
                        nearest = d;
                        index = int(h);
                    }
                }
                if (index >= 0) {
                    used[index] = true;
                    ++support;
                    agreeingTypes += v.type && v.type == b.points[index].type;
                }
            }
            if (std::min(na, nb) < 8)
                continue;
            best.valid = true;
            const double geometricScore = 2. * support / (na + nb + 6);
            if (support >= 4) best.score = std::max(best.score, geometricScore);
            // Use the winning scoring alignment. For zero scores, record the strongest weak hypothesis.
            const double rank = (support >= 4 ? 1. : 0.) + geometricScore;
            if (evidence && rank > bestEvidence) {
                bestEvidence = rank;
                int active = 0, overlap = 0;
                for (int cell = 0; cell < 256; ++cell) {
                    if (!a.mask[cell]) continue;
                    const double dx = 8*(cell%16)+4-p.x, dy = 8*(cell/16)+4-p.y;
                    ++active;
                    overlap += b.inside(q.x+c*dx-s*dy, q.y+s*dx+c*dy);
                }
                *evidence = {support, agreeingTypes, active ? double(overlap)/active : 0., true};
                if (trace) *trace = {i, j, used};
            }
        }
    return best;
}
inline Match match(const Map &a, const Map &b) {
    auto x = directed(a, b), y = directed(b, a);
    return {(x.score + y.score) / 2, x.valid && y.valid};
}
} // namespace geometry
