#pragma once
#include "gaussian_noise.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <random>
#include <stdexcept>
#include <string>

namespace fvc {
inline constexpr std::array<const char *, 5> officialNoise{"g5", "g20", "g40", "impulse", "speckle"};

inline void applyOfficialNoise(std::vector<unsigned char> &pixels, const std::string &mode,
                               std::uint64_t seed) {
    if (mode == "g5" || mode == "g20" || mode == "g40") {
        addGaussianNoise(pixels, std::stoi(mode.substr(1)), seed);
        return;
    }
    std::mt19937_64 random(seed);
    if (mode == "impulse") {
        std::uniform_real_distribution<double> draw(0, 1);
        for (auto &p : pixels) {
            const double value = draw(random);
            if (value < .02)
                p = 0;
            else if (value < .04)
                p = 255;
        }
    } else if (mode == "speckle") {
        std::normal_distribution<double> factor(1, .15);
        for (auto &p : pixels)
            p = static_cast<unsigned char>(std::clamp(std::lround(p * factor(random)), 0L, 255L));
    } else {
        throw std::invalid_argument("Unknown FVC noise condition: " + mode);
    }
}
} // namespace fvc
