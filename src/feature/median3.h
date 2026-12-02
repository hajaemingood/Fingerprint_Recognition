#pragma once
#include <algorithm>
#include <array>
#include <cstdlib>
#include <vector>

namespace fingerprint {
inline std::vector<unsigned char> median3(const unsigned char *pixels, int width, int height) {
    std::vector<unsigned char> result(pixels, pixels + width * height);
    for (int y = 1; y + 1 < height; ++y) {
        for (int x = 1; x + 1 < width; ++x) {
            std::array<unsigned char, 9> window{};
            int k = 0;
            for (int dy = -1; dy <= 1; ++dy)
                for (int dx = -1; dx <= 1; ++dx)
                    window[k++] = pixels[(y + dy) * width + x + dx];
            std::nth_element(window.begin(), window.begin() + 4, window.end());
            result[y * width + x] = window[4];
        }
    }
    return result;
}
inline double medianResidual(const unsigned char* pixels, const std::vector<unsigned char>& filtered) {
    double difference = 0;
    for (std::size_t i = 0; i < filtered.size(); ++i)
        difference += std::abs(int(pixels[i]) - int(filtered[i]));
    return difference / filtered.size();
}
} // namespace fingerprint
