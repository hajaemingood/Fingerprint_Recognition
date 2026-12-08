#pragma once
#include "template_manager.h"
#include <cstring>

namespace fingerprint::fvc2004_template {
inline constexpr int envelopeSize = 8;
inline constexpr int frameSize = fingerprint::kTemplateSize;
inline constexpr unsigned char compactHeader[] = {'D', 'P', 'R', 'C', 1, 3, 1, 0};
inline constexpr unsigned char sensorThreeHeader[] = {'D', 'P', 'T', 'M', 3, 3, 0, 2};

inline int writeRepairHeader(unsigned char* output, bool dual) {
    std::memcpy(output, compactHeader, envelopeSize);
    output[6] = dual ? 2 : 1;
    return envelopeSize + output[6] * frameSize;
}

inline void writeMirrorHeader(unsigned char* output, const unsigned char* original, const unsigned char* reflected) {
    const unsigned char header[] = {'D', 'P', 'M', 'R', 1, 3, original[6], reflected[6]};
    std::memcpy(output, header, sizeof header);
}

struct RepairViews {
    unsigned char *raw;
    unsigned char *repaired;
    bool wrapped;
};
inline bool openRepairViews(unsigned char *bytes, RepairViews &v) {
    v = {bytes, bytes, false};
    if (std::memcmp(bytes, "DPRC", 4))
        return true;
    if (bytes[4] != 1 || bytes[5] != 3 || (bytes[6] != 1 && bytes[6] != 2) || bytes[7] != 0)
        return false;
    v.raw = bytes + envelopeSize;
    v.repaired = bytes[6] == 2 ? v.raw + frameSize : v.raw;
    v.wrapped = true;
    return !std::memcmp(v.raw, sensorThreeHeader, 8) && !std::memcmp(v.repaired, sensorThreeHeader, 8);
}

struct MirrorViews {
    unsigned char *original;
    unsigned char *reflected;
};
inline bool openMirrorViews(unsigned char *frame, MirrorViews &out) {
    out = {frame, nullptr};
    if (std::memcmp(frame, "DPMR", 4) != 0)
        return true;
    if (frame[4] != 1 || frame[5] != 3 || frame[6] < 1 || frame[6] > 2 || frame[7] < 1 || frame[7] > 2)
        return false;
    out.original = frame + envelopeSize;
    if (std::memcmp(out.original, compactHeader, 6) != 0 || out.original[6] != frame[6] || out.original[7])
        return false;
    out.reflected = out.original + envelopeSize + frame[6] * frameSize;
    return std::memcmp(out.reflected, compactHeader, 6) == 0 && out.reflected[6] == frame[7] &&
           out.reflected[7] == 0;
}
} // namespace fingerprint::fvc2004_template
