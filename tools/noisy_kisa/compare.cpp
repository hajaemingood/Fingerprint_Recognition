#include "bank.h"
#include "kisa_library.h"
#include <chrono>
#include <cmath>
#include <iomanip>
#include <iostream>
using namespace study;
using Clock = std::chrono::steady_clock;
int call(KisaLibrary &k, Item &a, Item &b) {
    if (a.bytes[0].empty() || b.bytes[1].empty())
        return -1;
    double value = 0;
    int error = 0;
    char msg[256]{};
    int ok = k.compare(a.bytes[0].data(), b.bytes[1].data(), &value, &error, msg);
    return ok == 1 && !error ? int(std::lround(value * 1000)) : -1;
}
struct Summary {
    std::array<Histogram, 6> scores;
    double micros = 0;
    int asym = 0;
};
void run(const std::string &tag, const fs::path &dll, const std::string &db, const std::string &mode,
         int seed, const std::string &source) {
    auto a = load(source, db, mode, seed), clean = load(source, db, "clean", 0);
    auto ids = development(db);
    KisaLibrary kisa(dll);
    auto dir = root / "scores" / tag;
    fs::create_directories(dir);
    std::string name = db + "_" + mode + "_" + std::to_string(seed);
    std::ofstream out(dir / (name + ".csv"));
    out << "db,condition,seed,enroll_condition,attempt_condition,split,scorer,genuine,impostor,fail,eer,"
           "threshold,asymmetry,match_us,enroll_ms,attempt_ms,mean_bytes\n"
        << std::setprecision(12);
    std::ofstream pairs(dir / (name + ".pairs"));
    pairs << "i,j,enroll_role,attempt_role,forward,reverse,texture,minutiae\n" << std::setprecision(10);
    const std::array<double, 5> weights{0., .22, .5, .78, 1.};
    for (int scenario = 0; scenario < (mode == "clean" ? 1 : 3); ++scenario) {
        auto &gallery = scenario == 1 ? clean : a;
        auto &probe = scenario == 2 ? clean : a;
        std::array<Summary, 3> groups{};
        double em = 0, am = 0, bytes = 0;
        for (size_t i = 0; i < a.size(); ++i) {
            em += gallery[i].ms[0];
            am += probe[i].ms[1];
            bytes += gallery[i].bytes[0].size();
        }
        for (size_t i = 0; i < a.size(); ++i)
            for (size_t j = i + 1; j < a.size(); ++j) {
                auto start = Clock::now();
                int score = call(kisa, gallery[i], probe[j]);
                double us = std::chrono::duration<double, std::micro>(Clock::now() - start).count();
                int reverse = call(kisa, probe[j], gallery[i]);
                auto branch = fingerprint::compareBranches(gallery[i].embedding[0], probe[j].embedding[1]);
                pairs << i << ',' << j << ',' << (scenario == 1 ? "clean" : mode) << ','
                      << (scenario == 2 ? "clean" : mode) << ',' << score << ',' << reverse << ','
                      << branch.texture << ',' << branch.minutiae << '\n';
                bool same = a[i].finger == a[j].finger;
                bool dev = ids.at(a[i].finger), otherDev = ids.at(a[j].finger);
                for (int g : {0, 1, 2}) {
                    if (g && (dev != otherDev || (g == 1) != dev))
                        continue;
                    auto &r = groups[g];
                    r.micros += us;
                    r.asym += score != reverse;
                    r.scores[0].add(same, score);
                    for (size_t h = 0; h < weights.size(); ++h)
                        r.scores[h + 1].add(
                            same,
                            score < 0
                                ? -1
                                : int(std::lround(1000 * fingerprint::fuseBranchScores(branch, weights[h]))));
                }
            }
        for (int g : {0, 1, 2})
            for (size_t h = 0; h <= weights.size(); ++h) {
                auto &r = groups[g];
                auto &hist = r.scores[h];
                auto m = hist.measure();
                out << db << ',' << mode << ',' << seed << ',' << (scenario == 1 ? "clean" : mode) << ','
                    << (scenario == 2 ? "clean" : mode) << ','
                    << std::array<const char *, 3>{"all", "development", "confirmation"}[g] << ','
                    << (h ? std::to_string(weights[h - 1]) : "DLL") << ',' << hist.genuine << ','
                    << hist.impostor << ',' << hist.fail << ',' << m.eer << ',' << m.threshold << ','
                    << r.asym << ',' << r.micros / (hist.genuine + hist.impostor) << ',' << em / a.size()
                    << ',' << am / a.size() << ',' << bytes / a.size() << '\n';
            }
    }
    if (!out || !pairs)
        throw std::runtime_error("Scores write failed");
}
int main(int argc, char **argv) {
    try {
        if (argc != 6 && argc != 7)
            throw std::runtime_error("compare TAG DLL DATABASE MODE SEED [CACHE_TAG]");
        run(argv[1], argv[2], argv[3], argv[4], std::stoi(argv[5]), argc == 7 ? argv[6] : argv[1]);
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
