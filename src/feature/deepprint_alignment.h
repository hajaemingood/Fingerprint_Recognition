#pragma once
#include <vector>
#include <string>

namespace fingerprint {
struct AlignmentInfo {
    int blocks, dx, dy;
};
std::vector<float> alignInput(const std::vector<float> &image, const std::string &mode,
                              AlignmentInfo *info = nullptr);
} // namespace fingerprint
