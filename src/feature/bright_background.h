#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <vector>

namespace fingerprint {
// Whiten bright, locally flat 16-pixel tiles after the median filter (8-bit units).
// Bilinear interpolation of tile confidence avoids a rectangular edge in the CNN input.
inline void whitenBrightBackground(std::vector<unsigned char>& pixels, int width, int height, bool relative = false) {
    constexpr int tile = 16;
    double lower = 205., span = 20.;
    if (relative) {
        std::array<size_t,256> counts{};
        for (const auto p : pixels) ++counts[p];
        size_t cumulative=0;
        for (size_t q=0; q<counts.size(); ++q) {
            cumulative += counts[q];
            if (10*cumulative >= 9*pixels.size()) {
                lower = .82*q;
                span = std::max(1., .14*q);
                break;
            }
        }
    }
    const int cols = (width + tile - 1) / tile, rows = (height + tile - 1) / tile;
    std::vector<double> confidence(cols * rows);
    for (int by = 0; by < rows; ++by) {
        for (int bx = 0; bx < cols; ++bx) {
            double sum = 0, squares = 0;
            const int right = std::min((bx + 1) * tile, width), bottom = std::min((by + 1) * tile, height);
            const int n = (right - bx * tile) * (bottom - by * tile);
            for (int y = by * tile; y < bottom; ++y) {
                for (int x = bx * tile; x < right; ++x) {
                    const int p = pixels[y * width + x];
                    sum += p;
                    squares += p * p;
                }
            }
            const double mean = sum / n, sd = std::sqrt(std::max(0., squares / n - mean * mean));
            confidence[by * cols + bx] = std::clamp((mean - lower) / span, 0., 1.)
                * std::clamp((25. - sd) / 12., 0., 1.);
        }
    }
    for (int y = 0; y < height; ++y) {
        const double v = std::clamp((y + .5) / tile - .5, 0., double(rows - 1));
        const int top = int(v), bottom = std::min(top + 1, rows - 1);
        for (int x = 0; x < width; ++x) {
            const double u = std::clamp((x + .5) / tile - .5, 0., double(cols - 1));
            const int left = int(u), right = std::min(left + 1, cols - 1);
            auto blend = [&](int row) {
                return confidence[row * cols + left] * (1 - (u - left)) + confidence[row * cols + right] * (u - left);
            };
            const double weight = blend(top) * (1 - (v - top)) + blend(bottom) * (v - top);
            auto& p = pixels[y * width + x];
            p = static_cast<unsigned char>(std::lround(p + weight * (255 - p)));
        }
    }
}
}
