#include "tiff_image.h"
#include <algorithm>
#include <cstdio>
#include <exception>

// The Python driver uses the same WIC decoding path as the production FVC evaluator.
extern "C" __declspec(dllexport) int readGray(const wchar_t* path, unsigned char* out, int capacity) {
    try {
        const auto image = fvc::readTiff(path);
        if (image.pixels.size() > static_cast<size_t>(capacity)) return 0;
        std::copy(image.pixels.begin(), image.pixels.end(), out);
        return image.type;
    } catch (const std::exception& error) {
        std::fprintf(stderr, "%s\n", error.what());
        return 0;
    }
}
