#pragma once
#include "gaussian_noise.h"
#include <algorithm>
#include <cmath>
#include <random>

namespace idstudy {
inline void corrupt(std::vector<unsigned char> &pixels, unsigned kind, double strength, uint64_t key) {
    if (kind == 0) {
        fvc::addGaussianNoise(pixels, strength, key);
        return;
    }
    std::mt19937_64 rng(key);
    std::uniform_real_distribution<double> unit(0., 1.);
    std::normal_distribution<double> multiplier(1., strength);
    for (auto &pixel : pixels) {
        if (kind == 1) {
            const auto u = unit(rng);
            if (u < strength / 2)
                pixel = 0;
            else if (u < strength)
                pixel = 255;
        } else {
            pixel = static_cast<unsigned char>(std::clamp(std::lround(pixel * multiplier(rng)), 0L, 255L));
        }
    }
}
} // namespace idstudy
