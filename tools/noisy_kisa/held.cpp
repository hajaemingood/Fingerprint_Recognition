#include "bank.h"
#include "kisa_library.h"
#include "tiff_image.h"
#include "onnx_model.h"
#include <chrono>
#include <cmath>
#include <iomanip>
#include <iostream>
using namespace study;
using Clock = std::chrono::steady_clock;
int main(int argc, char **argv) {
    try {
        if (argc != 5)
            throw std::runtime_error("noisy_held DLL FOLD ARM FEATURE_SET");
        const fs::path path = argv[1];
        const unsigned fold = std::stoul(argv[2]);
        if (fold > 3)
            throw std::runtime_error("Expected fold 0 through 3");
        auto dir = root / "training" / "native";
        fs::create_directories(dir);
        auto file = dir / (std::to_string(fold) + "-" + argv[3] + "-" + argv[4] + ".csv");
        auto temp = file;
        temp += ".tmp";
        std::ofstream out(temp);
        const auto hash = deepprint::sha256(path);
        out << "fold,arm,feature_set,dll_sha256,db,seed,condition,genuine,impostor,failed_comparisons,failed_"
               "enrollments,failed_attempts,eer,threshold,asymmetric,enroll_ms,attempt_ms,match_us,template_"
               "bytes\n"
            << std::setprecision(12);
        KisaLibrary k(path);
        std::vector<unsigned char> buffer(1000000);
        std::map<std::string, Bank> cleanByDatabase;
        for (auto &db : databases)
            for (int seed : {3301, 3307}) {
                std::map<std::string, Bank> banks;
                auto modes = stochastic;
                modes.insert(modes.begin(), "clean");
                modes.push_back("mixed");
                for (auto &mode : modes) {
                    auto &bank = banks[mode];
                    int errors[2]{};
                    double duration[2]{}, bytes = 0;
                    for (unsigned id = 101; id <= 110; ++id)
                        for (unsigned shot = 2 * fold + 1; shot <= 2 * fold + 2; ++shot) {
                            auto selected = stochastic[(id - 101 + shot - 1 + seed) % 5];
                            if (mode == "mixed") {
                                bank.push_back(banks.at(selected).at(bank.size()));
                            } else if (mode == "clean" && seed == 3307) {
                                bank.push_back(cleanByDatabase.at(db).at(bank.size()));
                            } else {
                                const auto base = mode == "clean"
                                                      ? fs::path("data/fvc")
                                                      : root / "images" / (mode + "-" + std::to_string(seed));
                                auto image = fvc::readTiff(
                                    base / db / (std::to_string(id) + "_" + std::to_string(shot) + ".tif"));
                                Item item;
                                item.finger = id;
                                item.shot = shot;
                                for (int role : {0, 1}) {
                                    auto pixels = image.pixels;
                                    int size = 0, error = 0;
                                    char msg[256]{};
                                    auto start = Clock::now();
                                    auto ok = (role ? k.attempt : k.enroll)(
                                        image.type, pixels.data(), buffer.data(), &size, &error, msg);
                                    item.ms[role] =
                                        std::chrono::duration<double, std::milli>(Clock::now() - start)
                                            .count();
                                    if (ok == 1 && !error && size > 0 && size <= int(buffer.size()))
                                        item.bytes[role].assign(buffer.begin(), buffer.begin() + size);
                                }
                                bank.push_back(std::move(item));
                            }
                            auto &it = bank.back();
                            for (int role : {0, 1}) {
                                duration[role] += it.ms[role];
                                errors[role] += it.bytes[role].empty();
                            }
                            bytes += it.bytes[0].size();
                        }
                    if (mode == "clean" && seed == 3301)
                        cleanByDatabase[db] = bank;
                    Histogram scores;
                    int asym = 0;
                    double micros = 0;
                    auto call = [&](Item &a, Item &b) {
                        if (a.bytes[0].empty() || b.bytes[1].empty())
                            return -1;
                        double s = 0;
                        int e = 0;
                        char m[256]{};
                        return k.compare(a.bytes[0].data(), b.bytes[1].data(), &s, &e, m) == 1 && !e
                                   ? int(std::lround(1000 * s))
                                   : -1;
                    };
                    for (size_t i = 0; i < bank.size(); ++i)
                        for (size_t j = i + 1; j < bank.size(); ++j) {
                            auto start = Clock::now();
                            auto s = call(bank[i], bank[j]);
                            micros += std::chrono::duration<double, std::micro>(Clock::now() - start).count();
                            scores.add(bank[i].finger == bank[j].finger, s);
                            asym += s != call(bank[j], bank[i]);
                        }
                    if (scores.genuine != 10 || scores.impostor != 180)
                        throw std::runtime_error("Invalid held pair list");
                    auto m = scores.measure();
                    out << fold << ',' << argv[3] << ',' << argv[4] << ',' << hash << ',' << db << ',' << seed
                        << ',' << mode << ',' << scores.genuine << ',' << scores.impostor << ','
                        << scores.fail << ',' << errors[0] << ',' << errors[1] << ',' << m.eer << ','
                        << m.threshold << ',' << asym << ',' << duration[0] / 20 << ',' << duration[1] / 20
                        << ',' << micros / 190 << ',' << bytes / 20 << '\n';
                    out.flush();
                }
            }
        out.close();
        if (!out)
            throw std::runtime_error("Held results write failed");
        fs::rename(temp, file);
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
