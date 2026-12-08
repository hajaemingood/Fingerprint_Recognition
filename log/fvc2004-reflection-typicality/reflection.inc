// Included after the frozen release extraction and comparison functions.
namespace {
int extract(int type, const unsigned char* pixels, unsigned char* output, int* size, int* error, char* message) {
    if (type != 3 || !pixels || !output || !size)
        return extractRelease(type, pixels, output, size, error, message);
    *size = 0;
    try {
        const auto fmt = fingerprint::imageFormat(type);
        std::vector<unsigned char> mirrored(fmt.height * fmt.width);
        for (int y = 0; y < fmt.height; ++y) {
            const auto row = pixels + y * fmt.width;
            std::reverse_copy(row, row + fmt.width, mirrored.begin() + y * fmt.width);
        }
        auto original = output + 8;
        int first = 0, second = 0;
        if (!extractRelease(type, pixels, original, &first, error, message)) return 0;
        auto reflected = original + first;
        if (!extractRelease(type, mirrored.data(), reflected, &second, error, message)) return 0;
        const unsigned char header[] = {'D','P','M','R',1,3,original[6],reflected[6]};
        std::memcpy(output, header, sizeof header);
        *size = 8 + first + second;
        return report(0, "", error, message);
    } catch (const std::exception& e) { return report(3, e.what(), error, message); }
      catch (...) { return report(3, "Reflection extraction failed", error, message); }
}

struct MirrorViews { unsigned char* original; unsigned char* reflected; };
bool mirrorViews(unsigned char* frame, MirrorViews& out) {
    out = {frame, nullptr};
    if (std::memcmp(frame, "DPMR", 4) != 0) return true;
    if (frame[4] != 1 || frame[5] != 3 || frame[6] < 1 || frame[6] > 2 ||
        frame[7] < 1 || frame[7] > 2) return false;
    out.original = frame + 8;
    if (std::memcmp(out.original, compactHeader, 6) != 0 || out.original[6] != frame[6] || out.original[7])
        return false;
    out.reflected = out.original + envelopeSize + frame[6] * frameSize;
    return std::memcmp(out.reflected, compactHeader, 6) == 0 &&
           out.reflected[6] == frame[7] && out.reflected[7] == 0;
}
}

int __cdecl KISA_Compare(unsigned char* enroll, unsigned char* probe, double* score, int* error, char* message) {
    if (!enroll || !probe || !score) return compareRelease(enroll, probe, score, error, message);
    *score = 0;
    MirrorViews a{}, b{};
    if (!mirrorViews(enroll, a) || !mirrorViews(probe, b))
        return report(4, "Invalid reflection template", error, message);
    if (!a.reflected || !b.reflected)
        return compareRelease(a.original, b.original, score, error, message);
    double original = 0, reflected = 0;
    if (!compareRelease(a.original, b.original, &original, error, message) ||
        !compareRelease(a.reflected, b.reflected, &reflected, error, message)) return 0;
    const int base = static_cast<int>(std::lround(original*1000));
    const int other = static_cast<int>(std::lround(reflected*1000));
    const int delta = static_cast<int>(std::floor((other-base)/4.0 + reflectionOffset + 0.5));
    *score = std::clamp(base + std::clamp(delta, -30, 30), 0, 1000)/1000.0;
    return report(0, "", error, message);
}
