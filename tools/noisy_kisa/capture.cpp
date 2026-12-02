// Build and run using workflow.py. Templates are local, hash-identified research data.
#include "fvc_dataset.h"
#include "tiff_image.h"
#include "image_transform.h"
#include "gaussian_noise.h"
#include "id_noise.h"
#include "kisa_library.h"
#include "onnx_model.h"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <random>

namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;
const fs::path work = "experiments/noisy-kisa";
const fs::path source = "data/fvc";
const std::vector<std::string> noise{"g5", "g20", "g40", "impulse", "speckle"};
const std::vector<std::string> poses{"rotate", "shift", "bright", "contrast", "flip"};

void transform(fvc::GrayImage &image, const std::string &name, std::uint64_t seed) {
    if (name == "clean")
        return;
    if (name == "compound") {
        fvc::addGaussianNoise(image.pixels, 15, seed);
        idstudy::corrupt(image.pixels, 1, .02, fvc::noiseSeed(seed, "impulse", 0));
        return;
    }
    if (name.front() == 'g') {
        fvc::addGaussianNoise(image.pixels, std::stoi(name.substr(1)), seed);
        return;
    }
    if (name == "rotate") {
        fvc::Rotation(10).apply(image, seed);
        return;
    }
    if (name == "bright") {
        fvc::Brightness(15).apply(image, seed);
        return;
    }
    if (name == "flip") {
        fvc::HorizontalFlip().apply(image, seed);
        return;
    }
    if (name == "shift") {
        auto original = image.pixels;
        int dx = std::lround(image.width * .03);
        for (unsigned y = 0; y < image.height; ++y)
            for (unsigned x = 0; x < image.width; ++x)
                image.pixels[y * image.width + x] = int(x) < dx ? 255 : original[y * image.width + x - dx];
        return;
    }
    std::mt19937_64 rng(seed);
    std::uniform_real_distribution<double> unit(0, 1);
    std::normal_distribution<double> normal(1, .15);
    for (auto &p : image.pixels) {
        double v = p;
        if (name == "impulse") {
            double u = unit(rng);
            if (u < .02)
                v = 0;
            else if (u < .04)
                v = 255;
        } else if (name == "speckle")
            v *= normal(rng);
        else if (name == "contrast")
            v = 127.5 + 1.1 * (v - 127.5);
        else
            throw std::runtime_error("Unknown transform " + name);
        p = static_cast<unsigned char>(std::clamp(std::lround(v), 0L, 255L));
    }
}
void images(const std::vector<int> &seeds, const std::string &manifestName, bool stress = false) {
    auto samples = fvc::scanDataset(source);
    fs::create_directories(work);
    auto temporary = work / (manifestName + ".tmp");
    std::ofstream manifest(temporary);
    manifest << "condition,base_seed,database,finger,shot,path,pixel_seed,tiff_sha256\n";
    for (int seed : seeds) {
        auto modes = seed == 0 ? poses : noise;
        if (stress) modes.insert(modes.end(), {"g30","compound"});
        if (!seed)
            modes.insert(modes.begin(), "clean");
        for (const auto &s : samples) {
            auto raw = fvc::readTiff(source / s.relativePath);
            for (size_t n = 0; n < modes.size(); ++n) {
                auto name = modes[n];
                auto key = fvc::noiseSeed(seed, s.relativePath.generic_string() + "/" + name, 0);
                auto file = name == "clean"
                                ? source / s.relativePath
                                : work / "images" / (name + "-" + std::to_string(seed)) / s.relativePath;
                if (name != "clean") {
                    fs::create_directories(file.parent_path());
                    auto changed = raw;
                    transform(changed, name, key);
                    fvc::writeTiff(file, changed);
                }
                auto hash = deepprint::sha256(file);
                auto record = [&](const std::string &mode, const fs::path &path) {
                    manifest << mode << ',' << seed << ',' << s.database << ',' << s.finger << ','
                             << s.impression << ',' << path.generic_string() << ',' << key << ',' << hash
                             << '\n';
                };
                record(name, file);
                if (seed && n == (s.finger - 101 + s.impression - 1 + seed) % noise.size()) {
                    auto mixed = work / "images" / ("mixed-" + std::to_string(seed)) / s.relativePath;
                    fs::create_directories(mixed.parent_path());
                    fs::copy_file(file, mixed, fs::copy_options::overwrite_existing);
                    record("mixed", mixed);
                }
            }
        }
    }
    manifest.close();
    if (!manifest)
        throw std::runtime_error("Manifest write failed");
    fs::rename(temporary, work / manifestName);
}
class CacheLock {
    HANDLE handle;

  public:
    explicit CacheLock(const fs::path &file) {
        const auto path = fs::absolute(file).lexically_normal().generic_u8string();
        auto name = L"Local\\DeepPrintCache" + std::to_wstring(fvc::noiseSeed(0, path, 0));
        handle = CreateMutexW(nullptr, FALSE, name.c_str());
        if (!handle)
            throw std::runtime_error("Cannot create cache mutex");
        auto state = WaitForSingleObject(handle, INFINITE);
        if (state != WAIT_OBJECT_0 && state != WAIT_ABANDONED) {
            CloseHandle(handle);
            throw std::runtime_error("Cannot lock template cache");
        }
    }
    CacheLock(const CacheLock &) = delete;
    CacheLock &operator=(const CacheLock &) = delete;
    ~CacheLock() {
        ReleaseMutex(handle);
        CloseHandle(handle);
    }
};
void capture(const fs::path &dll, const fs::path &directory, const std::string &condition, int seed,
             const std::string &db, bool sharedExtraction = false) {
    KisaLibrary kisa(dll);
    const auto dllHash = deepprint::sha256(dll);
    if (!fs::exists(work / "manifest.csv"))
        throw std::runtime_error("Generate input manifest first");
    auto extra = work / ("manifest-" + std::to_string(seed) + ".csv");
    auto manifestHash = deepprint::sha256(fs::exists(extra) ? extra : work / "manifest.csv");
    fs::create_directories(directory);
    auto file = directory / (db + "_" + condition + "_" + std::to_string(seed) + ".bin");
    CacheLock lock(file);
    const std::string identity =
        dllHash + " " + deepprint::sha256(dll.parent_path() / "onnxruntime.dll") + " " + manifestHash;
    auto identityFile = file;
    identityFile += ".id";
    std::string saved;
    std::getline(std::ifstream(identityFile), saved);
    const std::string sharedIdentity = identity + " shared-extraction-v1";
    if (fs::exists(file) && (saved == identity || (sharedExtraction && saved == sharedIdentity)))
        return;
    fs::remove(identityFile);
    std::ofstream out(file.string() + ".tmp", std::ios::binary);
    auto put = [&](const auto &v) { out.write(reinterpret_cast<const char *>(&v), sizeof v); };
    std::vector<unsigned char> buffer(1000000);
    std::vector<unsigned char> roleCheck(sharedExtraction ? buffer.size() : 0);
    unsigned sample = 0;
    for (auto &s : fvc::scanDataset(source)) {
        if (s.database != db)
            continue;
        auto path = condition == "clean"
                        ? source / s.relativePath
                        : work / "images" / (condition + "-" + std::to_string(seed)) / s.relativePath;
        auto im = fvc::readTiff(path);
        put(s.finger);
        put(s.impression);
        if (sharedExtraction) {
            // These DLLs route both entry points through the same extraction function.
            // Exercise both exports across the bank and check equivalence once per finger.
            const auto primary = sample % 2 == 0 ? kisa.enroll : kisa.attempt;
            const auto secondary = sample % 2 == 0 ? kisa.attempt : kisa.enroll;
            int size = 0, error = 0;
            char msg[256]{};
            auto start = Clock::now();
            const int ok = primary(im.type, im.pixels.data(), buffer.data(), &size, &error, msg);
            const double ms = std::chrono::duration<double, std::milli>(Clock::now() - start).count();
            if (ok != 1 || error || size <= 0 || size > static_cast<int>(buffer.size()))
                throw std::runtime_error("Cannot reuse a failed extraction across roles");
            if (sample % 8 == 0) {
                int checkSize = 0, checkError = 0;
                if (secondary(im.type, im.pixels.data(), roleCheck.data(), &checkSize, &checkError, msg) != 1
                    || checkError || size != checkSize
                    || !std::equal(buffer.begin(), buffer.begin() + size, roleCheck.begin()))
                    throw std::runtime_error("Enrollment and attempt templates differ");
            }
            ++sample;
            for (int role = 0; role < 2; ++role) {
                put(size);
                put(ms);
                out.write(reinterpret_cast<const char *>(buffer.data()), size);
            }
            continue;
        }
        for (auto fn : {kisa.enroll, kisa.attempt}) {
            int size = 0, error = 0;
            char msg[256]{};
            auto pixels = im.pixels;
            auto start = Clock::now();
            int ok = fn(im.type, pixels.data(), buffer.data(), &size, &error, msg);
            double ms = std::chrono::duration<double, std::milli>(Clock::now() - start).count();
            if (ok != 1 || error || size <= 0 || size > 1000000)
                size = 0;
            put(size);
            put(ms);
            out.write(reinterpret_cast<const char *>(buffer.data()), size);
        }
    }
    out.close();
    if (!out)
        throw std::runtime_error("Cache write failed");
    if (!MoveFileExW(fs::path(file.string() + ".tmp").c_str(), file.c_str(),
                     MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH))
        throw std::runtime_error("Cannot commit template bank");
    deepprint::writeNew(identityFile, (sharedExtraction ? sharedIdentity : identity) + "\n");
    std::cout << file.string() << std::endl;
}
int main(int argc, char **argv) {
    try {
        if (argc == 2 && std::string(argv[1]) == "images")
            images({0, 1103, 2203, 3301, 3307}, "manifest.csv");
        else if (argc == 2 && std::string(argv[1]) == "deploy-images")
            images({4409}, "manifest-4409.csv");
        else if (argc == 4 && std::string(argv[1]) == "id-images") {
            const int seed = std::stoi(argv[2]);
            if (seed <= 5000) throw std::runtime_error("Expected a new study seed");
            const bool stress = std::stoi(argv[3]) != 0;
            const auto name = "manifest-" + std::to_string(seed) + ".csv";
            CacheLock guard(work / name);
            if (fs::exists(work / name)) {
                std::ifstream committed(work / name);
                std::string line;
                size_t lines = std::getline(committed, line) ? 1 : 0;
                bool missingImage = false;
                while (std::getline(committed, line)) {
                    ++lines;
                    const auto hashSeparator = line.rfind(',');
                    const auto seedSeparator = line.rfind(',', hashSeparator - 1);
                    const auto pathSeparator = line.rfind(',', seedSeparator - 1);
                    if (pathSeparator == std::string::npos || seedSeparator == std::string::npos ||
                        hashSeparator == std::string::npos)
                        throw std::runtime_error("Invalid seed manifest row: " + name);
                    if (!missingImage)
                        missingImage = !fs::is_regular_file(line.substr(pathSeparator + 1, seedSeparator - pathSeparator - 1));
                }
                if (!committed.eof() || lines != 1 + 240 * (stress ? 8u : 6u))
                    throw std::runtime_error("Existing seed manifest differs from the requested image set: " + name);
                committed.close();
                if (missingImage)
                    images({seed}, name, stress);
            } else {
                images({seed}, name, stress);
            }
        }
        else if (argc == 4 && std::string(argv[1]) == "pgm") {
            auto image = fvc::readTiff(argv[2]);
            std::ofstream out(argv[3], std::ios::binary);
            out << "P5\n" << image.width << ' ' << image.height << "\n255\n";
            out.write(reinterpret_cast<const char *>(image.pixels.data()), image.pixels.size());
            if (!out)
                throw std::runtime_error("Image write failed");
        } else if (argc == 7 && std::string(argv[1]) == "shared-extraction")
            capture(argv[2], argv[3], argv[4], std::stoi(argv[5]), argv[6], true);
        else if (argc == 6)
            capture(argv[1], argv[2], argv[3], std::stoi(argv[4]), argv[5]);
        else
            throw std::runtime_error("capture images | capture DLL CACHE CONDITION SEED DATABASE");
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
