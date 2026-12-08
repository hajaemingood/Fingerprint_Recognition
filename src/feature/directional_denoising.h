#pragma once

#include <algorithm>
#include <cmath>
#include <vector>

namespace fingerprint {

inline std::vector<unsigned char> denoiseAlongRidges(
    const unsigned char* original, const std::vector<unsigned char>& filtered,
    int width, int height, double residualCutoff)
{
    constexpr int blockSize = 16;
#ifdef FVC_DIRECTION_COHERENCE
    constexpr double minimumCoherence = FVC_DIRECTION_COHERENCE;
#else
    constexpr double minimumCoherence = 0.30;
#endif
    constexpr double sampleDistance = 1.5;
    auto result = filtered;
    const auto sample = [&](double x, double y) {
        const auto column = static_cast<int>(x);
        const auto row = static_cast<int>(y);
        const double fx = x - column;
        const double fy = y - row;
        const auto top = row * width + column;
        return (1 - fy) * ((1 - fx) * filtered[top] + fx * filtered[top + 1])
             + fy * ((1 - fx) * filtered[top + width] + fx * filtered[top + width + 1]);
    };

    for (int top = 1; top < height - 1; top += blockSize) {
        const int bottom = std::min(top + blockSize, height - 1);
        for (int left = 1; left < width - 1; left += blockSize) {
            const int right = std::min(left + blockSize, width - 1);
            double xx = 0.0, yy = 0.0, xy = 0.0, residual = 0.0;
            for (int y = top; y < bottom; ++y) {
                for (int x = left; x < right; ++x) {
                    const int index = y * width + x;
                    const double gx = filtered[index + 1] - filtered[index - 1];
                    const double gy = filtered[index + width] - filtered[index - width];
                    xx += gx * gx;
                    yy += gy * gy;
                    xy += gx * gy;
                    residual += std::abs(original[index] - filtered[index]);
                }
            }
            const int pixels = (right - left) * (bottom - top);
            const double energy = xx + yy;
            if (residual < residualCutoff * pixels || energy == 0.0 ||
                std::hypot(xx - yy, 2 * xy) < minimumCoherence * energy)
                continue;

            // The dominant gradient is normal to the ridges.
            const double normal = 0.5 * std::atan2(2 * xy, xx - yy);
            const double dx = -sampleDistance * std::sin(normal);
            const double dy = sampleDistance * std::cos(normal);
            for (int y = std::max(top, 2); y < std::min(bottom, height - 2); ++y) {
                for (int x = std::max(left, 2); x < std::min(right, width - 2); ++x) {
                    const int index = y * width + x;
                    const double neighbors = sample(x + dx, y + dy) + sample(x - dx, y - dy);
#ifdef FVC_WEAK_DIRECTION
                    result[index] = static_cast<unsigned char>(std::lround(0.7 * filtered[index] + 0.15 * neighbors));
#else
                    result[index] = static_cast<unsigned char>(std::lround(0.5 * filtered[index] + 0.25 * neighbors));
#endif
                }
            }
        }
    }
    return result;
}

} // namespace fingerprint
