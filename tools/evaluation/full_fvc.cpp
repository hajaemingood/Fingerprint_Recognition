// Verify the frozen, full-population deployment from the repository root.
#include "fvc_dataset.h"
#include "kisa_library.h"
#include "official_noise.h"
#include "tiff_image.h"
#include "verification_metrics.h"
#include "../common/sha256.h"
#include <array>
#include <cmath>
#include <fstream>
#include <future>
#include <iomanip>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <utility>

namespace fs = std::filesystem;
namespace {
using Bytes = std::vector<unsigned char>;
constexpr int count = 80;
constexpr std::array<int, 5> seeds{10501, 10513, 10529, 10531, 10559};
constexpr const char *releaseHash = "979ea897c96dfde6bfd03dad1d1189c7dc4bdb2d08b04f179d337d56164467e5";
constexpr const char *previousReleaseHash = "9294c8d4e4217ed4a611a549878337010e4e34a997cf6770d004641abf41274e";
constexpr const char *releaseRuntime = "4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0";

struct Reference {
    std::string db, mode;
    int seed;
    double fixed, eer, threshold;
    int fa, fr;
    std::string inputs, templates, scores;
};

std::vector<Reference> loadReference(bool previousRelease) {
    std::ifstream in(previousRelease ? "tests/fixtures/full-fvc/reference.csv"
                                     : "tests/fixtures/full-fvc/reference-lr150.csv");
    std::string line;
    std::getline(in, line);
    if (line != "db,mode,seed,fixed,eer_pct,eer_threshold,fa,fr,inputs_sha256,templates_sha256,scores_sha256")
        throw std::runtime_error("Cannot read the official reference CSV from the repository root");
    std::set<std::tuple<std::string, std::string, int>> expected;
    for (const auto *db : {"FVC2000_DB3_B", "FVC2002_DB2_B", "FVC2004_DB1_B"}) {
        expected.emplace(db, "clean", 0);
        for (int seed : seeds) {
            for (auto mode : fvc::officialNoise)
                expected.emplace(db, mode, seed);
            expected.emplace(db, "mixed", seed);
        }
    }
    std::vector<Reference> result;
    while (std::getline(in, line)) {
        std::replace(line.begin(), line.end(), ',', ' ');
        std::istringstream row(line);
        Reference r;
        if (!(row >> r.db >> r.mode >> r.seed >> r.fixed >> r.eer >> r.threshold >> r.fa >> r.fr >>
              r.inputs >> r.templates >> r.scores) ||
            !expected.erase({r.db, r.mode, r.seed}))
            throw std::runtime_error("Invalid reference cell: " + line);
        result.push_back(r);
    }
    if (!expected.empty())
        throw std::runtime_error("Incomplete full-10 reference");
    return result;
}

// A missing historical TIFF is reproduced with the original generator, including the
// WIC encoding. Its file digest is checked against the manifest digest for this cell.
std::string inputImage(const fvc::Sample &sample, const Reference &r, const fs::path &scratch,
                       fvc::GrayImage &image) {
    auto original = fs::path("data/fvc") / sample.relativePath;
    if (!r.seed) {
        image = fvc::readTiff(original);
        return checksum::file(original);
    }
    auto file = fs::path("experiments/noisy-kisa/images") / (r.mode + "-" + std::to_string(r.seed)) /
                sample.relativePath;
    if (fs::exists(file)) {
        image = fvc::readTiff(file);
        return checksum::file(file);
    }
    auto mode = r.mode;
    if (mode == "mixed")
        mode = fvc::officialNoise[(sample.finger - 101 + sample.impression - 1 + r.seed) %
                                  fvc::officialNoise.size()];
    image = fvc::readTiff(original);
    const auto pixelSeed = fvc::noiseSeed(r.seed, sample.relativePath.generic_string() + "/" + mode, 0);
    fvc::applyOfficialNoise(image.pixels, mode, pixelSeed);
    fvc::writeTiff(scratch, image);
    return checksum::file(scratch);
}

Bytes extract(decltype(&KISA_Enroll) function, fvc::GrayImage &image) {
    Bytes data(1'000'000);
    int size = 0, error = 0;
    char message[256]{};
    if (function(image.type, image.pixels.data(), data.data(), &size, &error, message) != 1 || error ||
        size <= 0 || static_cast<size_t>(size) > data.size())
        throw std::runtime_error(std::string("Extraction failed: ") + message);
    return Bytes(data.begin(), data.begin() + size);
}

Bytes historical(const std::vector<fs::path> &caches, const std::string &key) {
    for (const auto &cache : caches) {
        const auto path = cache / (key + ".bin");
        if (!fs::exists(path))
            continue;
        const auto length = fs::file_size(path);
        if (!length || length > 1'000'000)
            throw std::runtime_error("Invalid cached template size");
        Bytes result(static_cast<size_t>(length));
        if (!std::ifstream(path, std::ios::binary)
                 .read(reinterpret_cast<char *>(result.data()), result.size()))
            throw std::runtime_error("Cannot read " + path.u8string());
        return result;
    }
    return {};
}

struct Capture {
    Bytes value, old;
    std::string inputHash;
    bool fresh{};
    bool reused{};
    bool checkedBoth{};
};

std::string digest(const Bytes &data) {
    checksum::Sha256 h;
    h.update(data.data(), static_cast<ULONG>(data.size()));
    return h.finish();
}

int compare(const KisaLibrary &dll, Bytes &a, Bytes &b) {
    double score = 0;
    char message[256]{};
    int error = 0;
    if (dll.compare(a.data(), b.data(), &score, &error, message) != 1 || error || !std::isfinite(score) ||
        score < 0 || score > 1)
        throw std::runtime_error(std::string("Comparison failed: ") + message);
    const auto integer = std::lround(1000 * score);
    if (std::abs(1000 * score - integer) > 1e-8)
        throw std::runtime_error("Unexpected KISA score precision");
    return static_cast<int>(integer);
}

struct CellResult {
    double eer;
    int fa, fr;
};

CellResult verify(const KisaLibrary &dll, const Reference &r, const std::vector<fvc::Sample> &samples,
                  const fs::path &out, const std::vector<fs::path> &caches, bool sharedExtractor,
                  std::map<std::string, Bytes>& seedTemplates, std::ostream &csv) {
    std::array<Capture, count> frames;
    constexpr int workers = 4;
    std::array<std::future<void>, workers> jobs;
    for (int worker = 0; worker < workers; ++worker) {
        jobs[worker] = std::async(std::launch::async, [&, worker] {
            for (int i = worker; i < count; i += workers) {
                auto &frame = frames[i];
                fvc::GrayImage image;
                frame.inputHash =
                    inputImage(samples[i], r, out / ("input-" + std::to_string(worker) + ".tif"), image);
                const bool checkRoles = r.mode == "clean" || i == 0;
                const auto &previous = std::as_const(seedTemplates);
                const auto match = previous.find(frame.inputHash);
                if (!checkRoles && match != previous.end()) {
                    frame.value = match->second;
                    frame.reused = true;
                    continue;
                }
                frame.old = historical(caches, frame.inputHash);
                frame.fresh = frame.old.empty() || checkRoles;
                if (frame.fresh) {
                    // Both exports of the SHA-pinned release call the same extract() function.
                    // Other binaries must demonstrate byte equality for every distinct capture.
                    frame.checkedBoth = !sharedExtractor || checkRoles;
                    frame.value = extract(frame.checkedBoth || i % 2 == 0 ? dll.enroll : dll.attempt, image);
                    if ((frame.checkedBoth && frame.value != extract(dll.attempt, image)) ||
                        (!frame.old.empty() && frame.old != frame.value))
                        throw std::runtime_error("Enrollment/probe template mismatch: " +
                                                 samples[i].relativePath.string());
                } else {
                    frame.value = std::move(frame.old);
                }
            }
        });
    }
    for (auto &job : jobs)
        job.get();
    checksum::Sha256 inputs, templates;
    int fresh = 0, reused = 0, checkedBoth = 0;
    for (const auto &f : frames) {
        inputs.update(f.inputHash.data(), 64);
        const auto key = digest(f.value);
        templates.update(key.data(), 64);
        fresh += f.fresh;
        reused += f.reused;
        checkedBoth += f.checkedBoth;
    }
    // Authenticate every byte before passing a cached template to the raw pointer ABI.
    if (inputs.finish() != r.inputs || templates.finish() != r.templates)
        throw std::runtime_error("Input or template digest differs from the deployment record");
    std::vector<VerificationScore> scores;
    scores.reserve(3160);
    checksum::Sha256 orderedScores;
    int fa = 0, fr = 0, compatibility = 0;
    for (int i = 0; i < count; ++i)
        for (int j = i + 1; j < count; ++j) {
            auto &a = frames[i];
            auto &b = frames[j];
            const int integer = compare(dll, a.value, b.value);
            if (r.mode == "clean" && !a.old.empty() && !b.old.empty()) {
                if (compare(dll, a.old, b.value) != integer || compare(dll, a.value, b.old) != integer)
                    throw std::runtime_error("Mixed-generation template comparison differs");
                compatibility += 2;
            }
            const unsigned char bytes[]{static_cast<unsigned char>(integer),
                                        static_cast<unsigned char>(integer >> 8)};
            orderedScores.update(bytes, 2);
            const bool genuine = samples[i].finger == samples[j].finger;
            const double value = integer / 1000.;
            scores.push_back({value, genuine});
            fa += !genuine && value >= r.fixed;
            fr += genuine && value < r.fixed;
        }
    const auto operating = equalErrorOperatingPoint(scores, {280, 2880});
    if (orderedScores.finish() != r.scores || !operating ||
        std::abs(operating->averageError() * 100 - r.eer) > 1e-9 || operating->threshold != r.threshold ||
        fa != r.fa || fr != r.fr)
        throw std::runtime_error("Full pair scores or operating points differ from the deployment record");
    const double eer = 100 * operating->averageError();
    csv << r.db << ',' << r.mode << ',' << r.seed << ",all-10," << r.fixed << ',' << eer << ','
        << operating->threshold << ",280,2880," << fa << ',' << fr << ',' << 100. * fa / 2880 << ','
        << 100. * fr / 280 << ",0,0,0," << fresh << ',' << count - fresh - reused << ',' << reused << ','
        << checkedBoth << ',' << compatibility << '\n';
    if (r.seed && r.mode != "mixed") {
        for (auto& f : frames)
            seedTemplates.try_emplace(f.inputHash, std::move(f.value));
    }
    return {eer, fa, fr};
}

int run(const fs::path &binary, const fs::path &out, const std::vector<fs::path> &caches) {
    auto dllHash = checksum::file(binary);
    auto runtimeHash = checksum::file(binary.parent_path() / "onnxruntime.dll");
    if (runtimeHash != releaseRuntime)
        throw std::runtime_error("ONNX Runtime differs from the official release");
    const bool previousRelease = dllHash == previousReleaseHash;
    const bool sharedExtractor = previousRelease || dllHash == releaseHash;
    if (!caches.empty() && !sharedExtractor)
        throw std::runtime_error("Cached mode requires the frozen DLL");
    std::map<std::string, std::vector<fvc::Sample>> databases;
    for (const auto &sample : fvc::scanDataset("data/fvc"))
        databases[sample.database].push_back(sample);
    const auto reference = loadReference(previousRelease);
    if (databases.size() != 3)
        throw std::runtime_error("Expected three full databases");
    for (const auto &db : databases) {
        if (db.second.size() != count)
            throw std::runtime_error("Expected 80 captures in " + db.first);
        for (int i = 0; i < count; ++i)
            if (db.second[i].finger != 101 + i / 8 || db.second[i].impression != 1 + i % 8)
                throw std::runtime_error("Unexpected capture order");
    }
    for (const auto &path : caches)
        if (!fs::is_directory(path))
            throw std::runtime_error("Missing cache " + path.string());
    if (!out.parent_path().empty())
        fs::create_directories(out.parent_path());
    if (!fs::create_directory(out))
        throw std::runtime_error("Choose a new output directory: " + out.string());
    KisaLibrary dll(binary);
    std::ofstream csv(out / "cells.partial.csv");
    csv.exceptions(std::ios::badbit | std::ios::failbit);
    csv << "db,mode,seed,split,fixed_threshold,eer_pct,eer_threshold,genuine,impostor,fa,fr,far_pct,frr_pct,"
           "extract_failures,compare_failures,score_differences,fresh_captures,cached_captures,"
           "same_seed_reused_captures,dual_api_checks,compatibility_checks\n"
        << std::setprecision(16);
    std::map<std::string, double> clean, noise;
    std::map<std::string, int> fa, fr;
    std::pair<std::string,int> active;
    std::map<std::string,Bytes> seedTemplates;
    for (const auto &r : reference) {
        const auto group = std::make_pair(r.db, r.seed);
        if (group != active) {
            seedTemplates.clear();
            active = group;
        }
        std::cout << r.db << ' ' << r.mode << ' ' << r.seed << std::endl;
        const auto cell = verify(dll, r, databases.at(r.db), out, caches, sharedExtractor, seedTemplates, csv);
        if (r.mode == "clean")
            clean[r.db] = cell.eer;
        else
            noise[r.db] += cell.eer / 30; // Six conditions, exactly five seeds per condition.
        fa[r.db] += cell.fa;
        fr[r.db] += cell.fr;
        csv.flush();
    }
    for (int i = 0; i < 4; ++i)
        fs::remove(out / ("input-" + std::to_string(i) + ".tif"));
    csv.close();
    std::ofstream summary(out / "summary.csv");
    summary.exceptions(std::ios::badbit | std::ios::failbit);
    summary << "db,clean_eer_pct,noise_eer_pct,fa,fr\n" << std::setprecision(16);
    double macroClean = 0, macroNoise = 0;
    int allFa = 0, allFr = 0;
    for (const auto &[db, value] : clean) {
        summary << db << ',' << value << ',' << noise[db] << ',' << fa[db] << ',' << fr[db] << '\n';
        macroClean += value / 3;
        macroNoise += noise[db] / 3;
        allFa += fa[db];
        allFr += fr[db];
    }
    summary << "macro," << macroClean << ',' << macroNoise << ',' << allFa << ',' << allFr << '\n';
    summary.close();
    std::ofstream assets(out / "package.csv");
    assets.exceptions(std::ios::badbit | std::ios::failbit);
    assets << "role,sha256\ndll," << dllHash << "\nruntime," << runtimeHash << '\n';
    assets.close();
    fs::rename(out / "cells.partial.csv", out / "cells.csv");
    std::cout << "Verified 93 cells, 293880 scores. Clean " << macroClean << "%, bilateral noise "
              << macroNoise << "%\n";
    return 0;
}
} // namespace

int wmain(int argc, wchar_t **argv) {
    try {
        if (argc < 3)
            throw std::runtime_error("Usage: verify_fvc DLL NEW_OUTPUT_DIR [VERIFIED_TEMPLATE_DIR ...]");
        std::vector<fs::path> caches(argv + 3, argv + argc);
        return run(argv[1], argv[2], caches);
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
