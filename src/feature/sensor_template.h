#pragma once
#include "template_manager.h"
#include <array>
#include <cstring>

namespace fingerprint {
// v3 stores the sensor in header byte 5. Embeddings retain the v1 length and offset.
inline int encodeSensorTemplate(const Features& features, int sensor, unsigned char* output) {
    const int size = encodeTemplate(features, output);
    output[4] = 3;
    output[5] = static_cast<unsigned char>(sensor);
    return size;
}

inline bool decodeSensorTemplate(const unsigned char* input, Features& features, int& sensor) {
    sensor = 0;
    if (input[4] != 3)
        return decodeTemplate(input, features);
    if (std::memcmp(input,"DPTM",4) != 0 || input[5] < 1 || input[5] > 3 || input[6] != 0 || input[7] != 2)
        return false;
    std::array<unsigned char, kTemplateSize> legacy;
    std::memcpy(legacy.data(), input, legacy.size());
    legacy[4] = 1;
    legacy[5] = 0;
    if (!decodeTemplate(legacy.data(), features))
        return false;
    sensor = input[5];
    return true;
}
}
