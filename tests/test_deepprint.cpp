#include "feature/deepprint_preprocessing.h"
#include "feature/template_manager.h"
#if FINGERPRINT_SENSOR_FUSION
#include "feature/sensor_template.h"
#endif
#include "kisa_api.h"
#include "tiff_image.h"
#include "matching/fingerprint_matcher.h"
#if FINGERPRINT_SENSOR_ADAPTER
#include "fvc2002_adapter_weights.h"
#endif

#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {

template <class T>
std::vector<T> readValues(const std::filesystem::path& path, std::size_t count)
{
    std::ifstream file(path, std::ios::binary);
    std::vector<T> values(count);
    const auto bytes = static_cast<std::streamsize>(count * sizeof(T));
    if (!file.read(reinterpret_cast<char*>(values.data()), bytes) || file.peek() != EOF) {
        throw std::runtime_error("Invalid reference data: " + path.u8string());
    }
    return values;
}

double maximumError(const float* current, const std::vector<float>& expected)
{
    double error = 0.0;
    for (std::size_t i = 0; i < expected.size(); ++i) {
        error = std::max(error, std::abs(double(current[i]) - expected[i]));
    }
    return error;
}

#if FINGERPRINT_SENSOR_ADAPTER
// The synthetic minutiae inputs are basis vectors e0 and e1. Their transformed
// values are columns 0 and 1 of I + up * down; the texture inputs are identical.
double adaptedBasisScore(const float (&down)[2][4096], const float (&up)[2][4096], double textureWeight)
{
    double dot = 0, leftNorm = 0, rightNorm = 0;
    for (int row = 0; row < 256; ++row) {
        double left = row == 0, right = row == 1;
        for (int k = 0; k < 16; ++k) {
            left += double(up[1][16 * row + k]) * down[1][256 * k];
            right += double(up[1][16 * row + k]) * down[1][256 * k + 1];
        }
        dot += left * right;
        leftNorm += left * left;
        rightNorm += right * right;
    }
    const double minutiae = (1 + dot / std::sqrt(leftNorm * rightNorm)) / 2;
    return std::round(1000 * (textureWeight + (1 - textureWeight) * minutiae)) / 1000;
}
#endif

void verifyWeightedComparison()
{
    fingerprint::Features registered{};
    fingerprint::Features probe{};
    registered[0] = 1.0f;
    registered[256] = 1.0f;
    probe[0] = 1.0f;
    probe[257] = 1.0f;
    std::array<unsigned char, fingerprint::kTemplateSize> enrolled{};
    std::array<unsigned char, fingerprint::kTemplateSize> attempted{};
    fingerprint::encodeTemplate(registered, enrolled.data());
    fingerprint::encodeTemplate(probe, attempted.data());

    const double expected = std::round((0.5 + 0.5 * fingerprint::kTextureWeight) * 1000.0) / 1000.0;
    int error = 0;
    char message[256]{};
    double actual = 0.0;
    if (KISA_Compare(enrolled.data(), attempted.data(), &actual, &error, message) != 1
        || std::abs(actual - expected) > 1e-12) {
        throw std::runtime_error("KISA_Compare did not apply the configured branch weights");
    }
#if FINGERPRINT_SENSOR_FUSION
    const auto check = [&](int gallery, int attempt, double reference) {
        fingerprint::encodeSensorTemplate(registered, gallery, enrolled.data());
        fingerprint::encodeSensorTemplate(probe, attempt, attempted.data());
        if (KISA_Compare(enrolled.data(), attempted.data(), &actual, &error, message) != 1 ||
            std::abs(actual - reference) > 1e-12)
            throw std::runtime_error("Unexpected sensor-pair comparison score");
    };
    check(1, 3, expected);
    check(2, 1, expected);
#if FINGERPRINT_SENSOR_ADAPTER
    check(2, 2, adaptedBasisScore(fingerprint::sensorAdapter_down, fingerprint::sensorAdapter_up, fingerprint::kTextureWeight));
#endif
#ifdef FINGERPRINT_MULTI_SENSOR_ADAPTER
    check(1, 1, adaptedBasisScore(fingerprint::fvc2000::sensorAdapter_down, fingerprint::fvc2000::sensorAdapter_up, .5));
    check(3, 3, adaptedBasisScore(fingerprint::fvc2004::sensorAdapter_down, fingerprint::fvc2004::sensorAdapter_up, fingerprint::kTextureWeight));
#else
    check(1, 1, .750);
    check(3, 3, expected);
#endif
#endif
}

void verifyEmptyForegroundFallback()
{
    const auto format = fingerprint::imageFormat(3);
    const std::vector<unsigned char> image(format.width * format.height, 255);
    const auto full = fingerprint::preprocessDeepPrint(image.data(), format);
    if (fingerprint::preprocessDeepPrint(image.data(), format,
                                         fingerprint::DeepPrintPreprocessing::ForegroundCrop) != full) {
        throw std::runtime_error("Empty foreground must use the full frame");
    }
}

} // namespace

int wmain(int argc, wchar_t** argv)
{
    if (argc != 2 && argc != 3) {
        return 2;
    }
    try {
        verifyWeightedComparison();
        verifyEmptyForegroundFallback();
        const std::filesystem::path references = argv[1];
        for (const int type : {1, 2, 3}) {
            const auto format = fingerprint::imageFormat(type);
            const auto stem = std::to_string(type);
            const std::array<const char*, 3> folders{"FVC2000_DB3_B","FVC2002_DB2_B","FVC2004_DB1_B"};
            auto pixels = argc == 3 ? fvc::readTiff(std::filesystem::path(argv[2]) / folders[type - 1] / "101_1.tif").pixels
                                    : readValues<unsigned char>(references / (stem + ".raw"),format.width * format.height);
            if (pixels.size() != static_cast<std::size_t>(format.width * format.height))
                throw std::runtime_error("Unexpected reference image dimensions");
            const auto preprocessing = fingerprint::deepPrintPreprocessingForType(type, FINGERPRINT_FVC2004_ROI);
            const auto input = fingerprint::preprocessDeepPrint(pixels.data(), format, preprocessing);
            auto referenceStem = stem;
            if (preprocessing == fingerprint::DeepPrintPreprocessing::Bilateral) {
                referenceStem += ".bilateral12";
            } else if (preprocessing == fingerprint::DeepPrintPreprocessing::ForegroundCrop) {
                referenceStem += ".roi20";
            }
            const auto expectedInput = readValues<float>(references / (referenceStem + ".input.f32"), input.size());
            const auto embeddingFile = FINGERPRINT_RELEASE_REFERENCE
                ? references / "ft-ordinary-gate" / (stem + ".embedding.f32")
                : references / (referenceStem + ".embedding.f32");
            const auto expected = readValues<float>(embeddingFile, fingerprint::kFeatureCount);

            std::vector<unsigned char> enrolled(1000000);
            std::vector<unsigned char> probe(1000000);
            int enrollSize = 0;
            int attemptSize = 0;
            int errorCode = 0;
            char message[256]{};
            double score = 0;
            fingerprint::Features embedding{};
            if (KISA_Enroll(type, pixels.data(), enrolled.data(), &enrollSize, &errorCode, message) != 1
                || KISA_Attempt(type, pixels.data(), probe.data(), &attemptSize, &errorCode, message) != 1
                || attemptSize != enrollSize
                || !std::equal(enrolled.begin(), enrolled.begin() + enrollSize, probe.begin())
                || KISA_Compare(enrolled.data(), probe.data(), &score, &errorCode, message) != 1
                || score != 1.0) {
                throw std::runtime_error("DeepPrint KISA round trip failed: " + std::string(message));
            }

            auto* primary = enrolled.data();
            if (type == 3 && FINGERPRINT_RELEASE_ENVELOPE) {
                const int first = enrolled[6], second = enrolled[7];
                if (std::memcmp(primary, "DPMR", 4) || enrolled[4] != 1 || enrolled[5] != 3
                    || first < 1 || first > 2 || second < 1 || second > 2
                    || enrollSize != 24 + (first + second) * 2056
                    || std::memcmp(primary + 8, "DPRC", 4))
                    throw std::runtime_error("Invalid FVC2004 reflection envelope");
                // The original orientation can also be stored by either older template generation.
                for (int offset : {8, 16}) {
                    auto* legacy = enrolled.data() + offset;
                    if (KISA_Compare(legacy, probe.data(), &score, &errorCode, message) != 1 || score != 1.0 ||
                        KISA_Compare(probe.data(), legacy, &score, &errorCode, message) != 1 || score != 1.0)
                        throw std::runtime_error("FVC2004 mixed-generation comparison failed");
                }
                // A valid outer header must not conceal a corrupted inner sensor identifier.
                const auto innerSensor = probe[16 + 5];
                probe[16 + 5] = 1;
                if (KISA_Compare(enrolled.data(), probe.data(), &score, &errorCode, message) != 0 ||
                    errorCode != 4 || score != 0.0)
                    throw std::runtime_error("Invalid nested FVC2004 sensor was accepted");
                probe[16 + 5] = innerSensor;
                primary += 16; // Original orientation, unrepaired sensor template.
            } else if (enrollSize != 2056) {
                throw std::runtime_error("Unexpected sensor template size");
            }
#if FINGERPRINT_SENSOR_FUSION
            int sensor = 0;
            if (!fingerprint::decodeSensorTemplate(primary, embedding, sensor) || sensor != type) {
#else
            if (!fingerprint::decodeTemplate(enrolled.data(), embedding)) {
#endif
                throw std::runtime_error("Unexpected DeepPrint template format");
            }

            const double resizeError = maximumError(input.data(), expectedInput);
            const double modelError = maximumError(embedding.data(), expected);
            std::cout << "iType " << type << ": resize error " << resizeError
                      << ", embedding error " << modelError << '\n';
            if (resizeError > 2e-6 || modelError > 7e-5) {
                throw std::runtime_error("DeepPrint reference parity failed");
            }
            probe[4] = 0;
            if (KISA_Compare(enrolled.data(), probe.data(), &score, &errorCode, message) != 0
                || errorCode != 4) {
                throw std::runtime_error("Invalid template version was accepted");
            }
        }
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
