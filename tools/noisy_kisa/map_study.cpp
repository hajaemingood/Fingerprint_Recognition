#include "bank.h"
#include "matching/minutiae_geometry.h"
#include "research_data.h"
#include "feature/deepprint_alignment.h"
#include <chrono>
#include <iomanip>
#include <iostream>
#include <numeric>
using namespace study;
struct ImageData {
    geometry::Map map;
    fingerprint::Features v;
    fingerprint::AlignmentInfo shift;
    double ms;
};
const std::string maskName = "/binarize/Pad_1_output_0", binaryName = "/binarize/Cast_3_output_0";
void savePgm(const fs::path &file, const std::vector<float> &v) {
    std::ofstream out(file, std::ios::binary);
    out << "P5\n299 299\n255\n";
    for (float p : v)
        out.put(char(std::clamp(std::lround(p * 255), 0L, 255L)));
}
int main(int argc, char **argv) {
    try {
        const std::string db = argc > 1 ? argv[1] : databases[1];
        auto ids = development(db);
        auto dir = root / "geometry" / db;
        fs::create_directories(dir);
        research::Inference session(root / "map.onnx", 2);
        std::ofstream meta(dir / "images.csv"), out(dir / "scores.csv"), pairs(dir / "pairs.csv"),
            repeat(dir / "repeatability.csv");
        out << std::setprecision(12);
        pairs << std::setprecision(12);
        repeat << "mode,finger,shot,clean_peaks,noisy_peaks,repeatable,unmatched_near_mask_boundary,"
                  "embedding_max_delta_native\n";
        meta << "mode,finger,shot,peaks,mean_peak,raw_mae,input_mae,mask_change,binary_change,blocks,dx,dy,"
                "center_drift,clamped,fallback,extract_ms\n";
        out << "db,condition,split,weight,genuine,impostor,fail,eer,threshold,coverage,mean_match_us\n";
        pairs << "mode,i,j,genuine,clean,deep,geo,valid\n";
        const auto samples = fvc::scanDataset("data/fvc");
        std::map<std::string, std::vector<ImageData>> banks;
        std::map<std::string, std::vector<float>> originals;
        std::vector<fvc::GrayImage> rawBank;
        std::vector<std::string> modes{"clean", "g5", "g20", "g40", "impulse", "speckle", "mixed"};
        for (auto &mode : modes) {
            auto &bank = banks[mode];
            for (auto &sm : samples)
                if (sm.database == db) {
                    size_t i = bank.size();
                    if (mode == "mixed") {
                        bank.push_back(
                            banks.at(stochastic[(sm.finger - 101 + sm.impression - 1 + 2203) % 5]).at(i));
                        continue;
                    }
                    auto path =
                        (mode == "clean" ? fs::path("data/fvc") : root / "images" / (mode + "-2203")) /
                        sm.relativePath;
                    auto raw = fvc::readTiff(path);
                    auto start = std::chrono::steady_clock::now();
                    auto in = research::imageInput(raw, research::deployed(raw.type));
                    auto values = session.run(in, {"embedding", "study_map_3", maskName, binaryName});
                    ImageData data{};
                    data.map = geometry::peaks(values.at("study_map_3"), values.at(maskName));
                    std::copy_n(values.at("embedding").begin(), 512, data.v.begin());
                    data.ms =
                        std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start)
                            .count();
                    fingerprint::alignInput(in, "half-center", &data.shift);
                    auto key = std::to_string(i);
                    if (mode == "clean") {
                        rawBank.push_back(raw);
                        originals[key + "i"] = in;
                        originals[key + "m"] = values.at(maskName);
                        originals[key + "b"] = values.at(binaryName);
                    }
                    double rawDelta = 0, inputDelta = 0, maskDelta = 0, binDelta = 0, q = 0;
                    for (size_t j = 0; j < raw.pixels.size(); ++j)
                        rawDelta += std::abs(int(raw.pixels[j]) - int(rawBank[i].pixels[j]));
                    auto &mi = originals.at(key + "i");
                    auto &mm = originals.at(key + "m");
                    auto &mb = originals.at(key + "b");
                    for (size_t j = 0; j < in.size(); ++j) {
                        inputDelta += std::abs(in[j] - mi[j]);
                        maskDelta += (values.at(maskName)[j] > .5) != (mm[j] > .5);
                        binDelta += values.at(binaryName)[j] != mb[j];
                    }
                    auto base = mode == "clean" ? data.shift : banks.at("clean")[i].shift;
                    const auto &cleanMap = mode == "clean" ? data.map : banks.at("clean")[i].map;
                    std::array<bool, 36> used{};
                    int matched = 0, boundary = 0;
                    for (const auto &p : data.map.points) {
                        double nearest = 16;
                        int best = -1;
                        for (size_t j = 0; j < cleanMap.points.size(); ++j) {
                            const auto &ref = cleanMap.points[j];
                            double dx = p.x - ref.x, dy = p.y - ref.y, d = dx * dx + dy * dy;
                            if (!used[j] && d < nearest &&
                                std::abs(std::remainder(p.angle - ref.angle, 2 * geometry::pi)) <
                                    geometry::pi / 4) {
                                nearest = d;
                                best = int(j);
                            }
                        }
                        if (best >= 0) {
                            used[best] = true;
                            ++matched;
                        } else if (!data.map.inside(p.x - 4, p.y) || !data.map.inside(p.x + 4, p.y) ||
                                   !data.map.inside(p.x, p.y - 4) || !data.map.inside(p.x, p.y + 4))
                            ++boundary;
                    }
                    repeat << mode << ',' << sm.finger << ',' << sm.impression << ','
                           << cleanMap.points.size() << ',' << data.map.points.size() << ',' << matched << ','
                           << boundary << ',';
                    if (mode == "clean") {
                        static const auto native = load("baseline", db, "clean", 0);
                        double delta = 0;
                        for (size_t k = 0; k < 512; ++k)
                            delta = std::max(delta, std::abs(double(data.v[k]) - native[i].embedding[0][k]));
                        repeat << delta;
                    }
                    repeat << '\n';
                    for (auto &p : data.map.points)
                        q += p.quality;
                    meta << mode << ',' << sm.finger << ',' << sm.impression << ',' << data.map.points.size()
                         << ',' << q / std::max<size_t>(1, data.map.points.size()) << ','
                         << rawDelta / raw.pixels.size() << ',' << inputDelta / in.size() << ','
                         << maskDelta / in.size() << ',' << binDelta / in.size() << ',' << data.shift.blocks
                         << ',' << data.shift.dx << ',' << data.shift.dy << ','
                         << std::hypot(data.shift.dx - base.dx, data.shift.dy - base.dy) << ','
                         << (std::abs(data.shift.dx) == 18 || std::abs(data.shift.dy) == 18) << ','
                         << (data.shift.blocks < 16) << ',' << data.ms << '\n';
                    if (db == databases[1] && ids.at(sm.finger)) {
                        auto prefix = dir / (mode + "-" + sm.relativePath.stem().string());
                        savePgm(prefix.string() + "-input.pgm", in);
                        savePgm(prefix.string() + "-mask.pgm", values.at(maskName));
                        savePgm(prefix.string() + "-binary.pgm", values.at(binaryName));
                    }
                    bank.push_back(std::move(data));
                }
            meta.flush();
            const std::array<double, 5> weights{0, .05, .15, .30, 1};
            for (bool dev : {true, false}) {
                std::array<Histogram, 5> h{};
                int valid = 0;
                double micros = 0;
                for (size_t i = 0; i < bank.size(); ++i)
                    for (size_t j = i + 1; j < bank.size(); ++j) {
                        auto fi = 101 + i / 8, fj = 101 + j / 8;
                        if (ids.at(fi) != dev || ids.at(fj) != dev)
                            continue;
                        auto start = std::chrono::steady_clock::now();
                        auto geo = geometry::match(bank[i].map, bank[j].map);
                        micros += std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now() -
                                                                            start)
                                      .count();
                        auto deep = fingerprint::compareFeatures(bank[i].v, bank[j].v);
                        auto clean = fingerprint::compareFeatures(banks["clean"][i].v, banks["clean"][j].v);
                        valid += geo.valid;
                        pairs << mode << ',' << i << ',' << j << ',' << (fi == fj) << ',' << clean << ','
                              << deep << ',' << geo.score << ',' << geo.valid << '\n';
                        for (size_t k = 0; k < weights.size(); ++k) {
                            int score = geo.valid ? int(std::lround(1000 * ((1 - weights[k]) * deep +
                                                                            weights[k] * geo.score)))
                                        : k == weights.size() - 1 ? -1
                                                                  : int(std::lround(1000 * deep));
                            h[k].add(fi == fj, score);
                        }
                    }
                for (size_t k = 0; k < h.size(); ++k) {
                    auto m = h[k].measure();
                    auto n = h[k].genuine + h[k].impostor;
                    out << db << ',' << mode << ',' << (dev ? "development" : "confirmation") << ','
                        << weights[k] << ',' << h[k].genuine << ',' << h[k].impostor << ',' << h[k].fail
                        << ',' << m.eer << ',' << m.threshold << ',' << double(valid) / n << ',' << micros / n
                        << '\n';
                }
            }
            out.flush();
            pairs.flush();
            std::cout << db << ' ' << mode << std::endl;
        }
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
