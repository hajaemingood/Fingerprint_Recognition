#define FINGERPRINT_DLL_EXPORTS
#include "kisa_api.h"

#include "feature/feature_extractor.h"
#include "feature/fvc2004_template.h"
#include "feature/impulse_repair.h"
#include "feature/sensor_template.h"
#include "image_format.h"
#include "matching/sensor_matcher.h"
#include "reflection_offset.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <exception>
#include <vector>

namespace frames = fingerprint::fvc2004_template;

namespace {

int report(int code, const char *message, int *errorCode, char *errorMessage) {
    if (errorCode) {
        *errorCode = code;
    }
    if (errorMessage) {
        std::snprintf(errorMessage, 256, "%s", message);
    }
    return code == 0 ? 1 : 0;
}

int extractBase(int iType, const unsigned char *image, unsigned char *output, int *outputSize, int *errorCode,
                char *errorMessage) {
    if (outputSize) {
        *outputSize = 0;
    }
    if (!image || !output || !outputSize) {
        return report(1, "Missing image or template output", errorCode, errorMessage);
    }

    try {
        fingerprint::Features descriptor{};
        if (!fingerprint::extractFeatures(iType, image, descriptor)) {
            return report(2, "Unsupported iType", errorCode, errorMessage);
        }
        *outputSize = fingerprint::encodeSensorTemplate(descriptor, iType, output);
        return report(0, "", errorCode, errorMessage);
    } catch (const std::exception &error) {
        return report(3, error.what(), errorCode, errorMessage);
    } catch (...) {
        return report(3, "Feature extraction failed", errorCode, errorMessage);
    }
}

int compareBase(unsigned char *enroll, unsigned char *attempt, double *score, int *errorCode,
                char errorMessage[256]) {
    if (score) {
        *score = 0.0;
    }
    if (!enroll || !attempt || !score) {
        return report(1, "Missing template or score output", errorCode, errorMessage);
    }

    fingerprint::Features enrolled{};
    fingerprint::Features probe{};
    int gallerySensor = 0, probeSensor = 0;
    if (!fingerprint::decodeSensorTemplate(enroll, enrolled, gallerySensor) ||
        !fingerprint::decodeSensorTemplate(attempt, probe, probeSensor))
        return report(4, "Invalid or incompatible fingerprint template", errorCode, errorMessage);
    const double similarity = fingerprint::compareSensorFeatures(enrolled, gallerySensor, probe, probeSensor);
    *score = std::round(similarity * 1000.0) / 1000.0;
    return report(0, "", errorCode, errorMessage);
}

int extractRepaired(int type, const unsigned char *image, unsigned char *output, int *size, int *error,
                   char *message) {
    if (type != 3 || !image || !output || !size)
        return extractBase(type, image, output, size, error, message);
    *size = 0;
    try {
        const auto fmt = fingerprint::imageFormat(type);
        auto raw = output + frames::envelopeSize;
        int n = 0;
        if (!extractBase(type, image, raw, &n, error, message))
            return 0;
        if (n != frames::frameSize)
            return report(3, "Unexpected raw template size", error, message);
        auto repaired = fingerprint::repairImpulse(image, fmt.width, fmt.height);
        bool dual = false;
        if (std::memcmp(image, repaired.data(), repaired.size()) != 0) {
            std::array<unsigned char, frames::frameSize> second{};
            if (!extractBase(type, repaired.data(), second.data(), &n, error, message))
                return 0;
            if (n != frames::frameSize)
                return report(3, "Unexpected repair template size", error, message);
            dual = std::memcmp(second.data(), raw, frames::frameSize) != 0;
            if (dual)
                std::memcpy(raw + frames::frameSize, second.data(), frames::frameSize);
        }
        *size = frames::writeRepairHeader(output, dual);
        return report(0, "", error, message);
    } catch (const std::exception &e) {
        return report(3, e.what(), error, message);
    } catch (...) {
        return report(3, "Repair extraction failed", error, message);
    }
}

int compareRepaired(unsigned char *enroll, unsigned char *attempt, double *score, int *error,
                                  char *message) {
    if (!score || !enroll || !attempt)
        return compareBase(enroll, attempt, score, error, message);
    *score = 0;
    frames::RepairViews a{}, b{};
    if (!frames::openRepairViews(enroll, a) || !frames::openRepairViews(attempt, b))
        return report(4, "Invalid repair template", error, message);
    double base = 0, full = 0;
    if (!compareBase(a.raw, b.raw, &base, error, message))
        return 0;
    if (!a.wrapped || !b.wrapped || (a.raw == a.repaired && b.raw == b.repaired)) {
        *score = base;
        return 1;
    }
    if (!compareBase(a.repaired, b.repaired, &full, error, message))
        return 0;
    if (full <= base) {
        *score = full;
        return 1;
    }
    if (a.raw != a.repaired && b.raw != b.repaired) {
        double left = 0, right = 0;
        if (!compareBase(a.repaired, b.raw, &left, error, message))
            return 0;
        if (left > base) {
            if (!compareBase(a.raw, b.repaired, &right, error, message))
                return 0;
            if (right > base) {
                *score = full;
                return 1;
            }
        }
    }
    *score = base;
    return 1;
}

int extract(int type, const unsigned char *pixels, unsigned char *output, int *size, int *error,
            char *message) {
    if (type != 3 || !pixels || !output || !size)
        return extractRepaired(type, pixels, output, size, error, message);
    *size = 0;
    try {
        const auto fmt = fingerprint::imageFormat(type);
        std::vector<unsigned char> mirrored(fmt.height * fmt.width);
        for (int y = 0; y < fmt.height; ++y) {
            const auto row = pixels + y * fmt.width;
            std::reverse_copy(row, row + fmt.width, mirrored.begin() + y * fmt.width);
        }
        auto original = output + frames::envelopeSize;
        int first = 0, second = 0;
        if (!extractRepaired(type, pixels, original, &first, error, message))
            return 0;
        auto reflected = original + first;
        if (!extractRepaired(type, mirrored.data(), reflected, &second, error, message))
            return 0;
        frames::writeMirrorHeader(output, original, reflected);
        *size = frames::envelopeSize + first + second;
        return report(0, "", error, message);
    } catch (const std::exception &e) {
        return report(3, e.what(), error, message);
    } catch (...) {
        return report(3, "Reflection extraction failed", error, message);
    }
}

} // namespace

int __cdecl KISA_Enroll(int iType, unsigned char *image, unsigned char *enroll, int *enrollSize,
                        int *errorCode, char errorMessage[256]) {
    return extract(iType, image, enroll, enrollSize, errorCode, errorMessage);
}

int __cdecl KISA_Attempt(int iType, unsigned char *image, unsigned char *attempt, int *attemptSize,
                         int *errorCode, char errorMessage[256]) {
    return extract(iType, image, attempt, attemptSize, errorCode, errorMessage);
}

int __cdecl KISA_Compare(unsigned char *enroll, unsigned char *probe, double *score, int *error,
                         char *message) {
    if (!enroll || !probe || !score)
        return compareRepaired(enroll, probe, score, error, message);
    *score = 0;
    frames::MirrorViews a{}, b{};
    if (!frames::openMirrorViews(enroll, a) || !frames::openMirrorViews(probe, b))
        return report(4, "Invalid reflection template", error, message);
    if (!a.reflected || !b.reflected)
        return compareRepaired(a.original, b.original, score, error, message);
    double original = 0, reflected = 0;
    if (!compareRepaired(a.original, b.original, &original, error, message) ||
        !compareRepaired(a.reflected, b.reflected, &reflected, error, message))
        return 0;
    const int base = static_cast<int>(std::lround(original * 1000));
    const int other = static_cast<int>(std::lround(reflected * 1000));
    const int delta = static_cast<int>(std::floor((other - base) / 4.0 + reflectionOffset + 0.5));
    *score = std::clamp(base + std::clamp(delta, -30, 30), 0, 1000) / 1000.0;
    return report(0, "", error, message);
}
