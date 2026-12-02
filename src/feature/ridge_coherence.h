#pragma once
#include <array>
#include <cmath>
#include <stdexcept>
#include <vector>
#include <algorithm>

namespace fingerprint {
// Sobel structure tensor with a 17x17 window.
inline std::vector<float> ridgeCoherence(const std::vector<float>& image, double threshold = -1.0) {
    constexpr int side=299, stride=side+1;
    if (image.size()!=side*side) throw std::runtime_error("Unexpected image size for ridge coherence");
    using Tensor=std::array<double,3>;
    std::vector<Tensor> integral(stride*stride);
    for (int y=0;y<side;++y) {
        Tensor sum{};
        for (int x=0;x<side;++x) {
            if (x>0 && x+1<side && y>0 && y+1<side) {
                const int i=y*side+x;
                const double gx=image[i-side+1]-image[i-side-1]+2*(image[i+1]-image[i-1])+image[i+side+1]-image[i+side-1];
                const double gy=image[i+side-1]-image[i-side-1]+2*(image[i+side]-image[i-side])+image[i+side+1]-image[i-side+1];
                sum[0]+=gx*gx; sum[1]+=gy*gy; sum[2]+=gx*gy;
            }
            for (int k=0;k<3;++k)
                integral[(y+1)*stride+x+1][k]=integral[y*stride+x+1][k]+sum[k];
        }
    }
    std::vector<float> coherence(image.size(),0.f);
    for (int y=0;y<side;++y)
        for (int x=0;x<side;++x) {
            const int l=std::max(0,x-8),r=std::min(side,x+9),t=std::max(0,y-8),b=std::min(side,y+9);
            Tensor a{};
            for (int k=0;k<3;++k)
                a[k]=integral[b*stride+r][k]-integral[t*stride+r][k]-integral[b*stride+l][k]+integral[t*stride+l][k];
            const double energy=a[0]+a[1];
            if (energy > 1e-8) {
                const double direction = std::hypot(a[0]-a[1],2*a[2]);
                coherence[y*side+x] = threshold < 0.0
                    ? static_cast<float>(direction/energy)
                    : static_cast<float>(direction >= threshold*energy);
            }
        }
    return coherence;
}

inline std::vector<float> ridgeCoherenceGate(const std::vector<float>& image, double threshold = .18) {
    constexpr int side = 299;
    auto coherence = ridgeCoherence(image, threshold);
#if FINGERPRINT_MASK_SPATIAL_SUPPORT
    // Reject small pockets of coherence before the two-pixel dilation.
    constexpr int radius = 5;
    constexpr int stride = side + 1;
    std::vector<int> support(stride * stride);
    for (int y = 0; y < side; ++y) {
        int rowCount = 0;
        for (int x = 0; x < side; ++x) {
            rowCount += coherence[y * side + x] != 0;
            support[(y + 1) * stride + x + 1] = support[y * stride + x + 1] + rowCount;
        }
    }
    for (int y = 0; y < side; ++y) {
        const int top = std::max(0, y - radius), bottom = std::min(side, y + radius + 1);
        for (int x = 0; x < side; ++x) {
            const int left = std::max(0, x - radius), right = std::min(side, x + radius + 1);
            const int count = support[bottom * stride + right] - support[top * stride + right]
                            - support[bottom * stride + left] + support[top * stride + left];
            if (2 * count < (bottom - top) * (right - left))
                coherence[y * side + x] = 0.f;
        }
    }
#endif
    std::vector<float> gate(image.size(), 0.f);
    for (int y=0;y<side;++y)
        for (int x=0;x<side;++x) {
            if (coherence[y*side+x] == 0) continue;
            for (int row=std::max(0,y-2);row<std::min(side,y+3);++row)
                std::fill(gate.begin()+row*side+std::max(0,x-2),gate.begin()+row*side+std::min(side,x+3),1.f);
        }
    return gate;
}

inline bool preservesRidgeCoherence(const std::vector<float>& first, const std::vector<float>& second,
                                    double foregroundThreshold) {
    const auto before = ridgeCoherence(first);
    const auto after = ridgeCoherence(second);
    double change = 0.0;
    bool hasForeground = false;
    for (std::size_t i = 0; i < before.size(); ++i) {
        if (before[i] > 0 && before[i] >= foregroundThreshold) {
            change += after[i] - before[i];
            hasForeground = true;
        }
    }
    return hasForeground && change >= 0.0;
}
} // namespace fingerprint
