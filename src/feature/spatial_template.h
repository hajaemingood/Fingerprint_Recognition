#pragma once
#include "template_manager.h"
#include "matching/minutiae_geometry.h"
#include <array>
#include <cstring>
#include <limits>
#include <stdexcept>

namespace fingerprint {
// v2 retains the 512 floats at the v1 offset. The length and point count follow
// the embedding, then the 16x16 overlap mask and packed x/y/angle/quality/type records.
inline constexpr std::size_t kSpatialPrefix = kTemplateSize + 4 + 256;
inline constexpr std::size_t kSpatialPointBytes = 17;
inline constexpr std::size_t kSpatialMax = kSpatialPrefix + 36 * kSpatialPointBytes;
static_assert(kSpatialMax < 1000000 && kSpatialMax <= 65535);

inline int encodeSpatial(const Features &features, const geometry::Map &map, unsigned char *out) {
    if (map.points.size() > 36)
        throw std::runtime_error("Too many minutiae");
    encodeTemplate(features, out);
    out[4] = 2;
    auto n = map.points.size(), size = kSpatialPrefix + n * kSpatialPointBytes;
    out[kTemplateSize] = static_cast<unsigned char>(size & 255);
    out[kTemplateSize + 1] = static_cast<unsigned char>(size >> 8);
    out[kTemplateSize + 2] = static_cast<unsigned char>(n);
    out[kTemplateSize + 3] = 16;
    std::memcpy(out + kTemplateSize + 4, map.mask.data(), map.mask.size());
    auto *point = out + kSpatialPrefix;
    for (auto &p : map.points) {
        std::array<float, 4> fields{p.x, p.y, p.angle, p.quality};
        std::memcpy(point, fields.data(), 16);
        point[16] = p.type;
        point += kSpatialPointBytes;
    }
    return static_cast<int>(size);
}

inline bool decodeSpatial(const unsigned char *in, std::size_t available, Features &features,
                          geometry::Map *map = nullptr) {
    if (available < kTemplateSize)
        return false;
    if (in[4] == 1) {
        if (map)
            *map = {};
        return decodeTemplate(in, features);
    }
    constexpr unsigned char header[] = {'D', 'P', 'T', 'M', 2, 0, 0, 2};
    if (available < kSpatialPrefix || std::memcmp(in, header, sizeof header) != 0)
        return false;
    const auto *extra = in + kTemplateSize;
    const std::size_t count = extra[2], declared = extra[0] + (unsigned(extra[1]) << 8);
    if (count > 36 || extra[3] != 16 || declared != kSpatialPrefix + count * kSpatialPointBytes ||
        declared > available)
        return false;
    std::array<unsigned char, kTemplateSize> base;
    std::memcpy(base.data(), in, kTemplateSize);
    base[4] = 1;
    if (!decodeTemplate(base.data(), features))
        return false;
    if (!map)
        return true;
    map->points.clear();
    map->points.reserve(count);
    std::copy_n(extra + 4, map->mask.size(), map->mask.begin());
    if (std::any_of(map->mask.begin(), map->mask.end(), [](auto v) { return v > 1; }))
        return false;
    for (size_t i = 0; i < count; ++i) {
        auto point = in + kSpatialPrefix + i * kSpatialPointBytes;
        std::array<float, 4> f;
        std::memcpy(f.data(), point, 16);
        if (!std::all_of(f.begin(), f.end(), [](float x) { return std::isfinite(x); }) || f[0] < 0 ||
            f[0] >= 128 || f[1] < 0 || f[1] >= 128 || std::abs(f[2]) > 3.142 || f[3] < 0 || point[16] > 2)
            return false;
        map->points.push_back({f[0], f[1], f[2], f[3], point[16]});
    }
    return true;
}
} // namespace fingerprint
