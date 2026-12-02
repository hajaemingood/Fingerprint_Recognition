#include "bank.h"
#include "kisa_library.h"
#include "onnx_model.h"
#include <chrono>
#include <cmath>
#include <cstring>
#include <iomanip>
#include <iostream>
using namespace study;
int score(KisaLibrary &dll, Item &a, Item &b) {
    if (a.bytes[0].empty() || b.bytes[1].empty())
        return -1;
    double s = 0;
    int e = 0;
    char m[256]{};
    if (dll.compare(a.bytes[0].data(), b.bytes[1].data(), &s, &e, m) != 1 || e)
        return -1;
    return int(std::lround(s * 1000));
}
struct Counts {
    Histogram forward, reverse;
    int asymmetric = 0;
};
void visit(KisaLibrary &dll, Bank &bank, size_t lo, size_t hi, std::array<Counts, 4> &stats,
           std::ostream &pairs) {
    for (size_t i = lo; i < hi; ++i)
        for (size_t j = i + 1; j < bank.size(); ++j) {
            auto &a = bank[i];
            auto &b = bank[j];
            bool same = a.finger == b.finger, derived = same && a.shot == b.shot;
            int s = score(dll, a, b), r = score(dll, b, a);
            size_t index = derived ? 3 : i < 80 ? (j < 80 ? 0 : 1) : 2;
            auto &h = stats[index];
            h.forward.add(same, s);
            h.reverse.add(same, r);
            h.asymmetric += s != r;
            pairs << i << ',' << j << ',' << same << ',' << derived << ',' << s << ',' << r << '\n';
        }
}
void addHistogram(Histogram &d, const Histogram &s) {
    d.genuine += s.genuine;
    d.impostor += s.impostor;
    d.fail += s.fail;
    for (int i = 0; i <= 1000; ++i) {
        d.own[i] += s.own[i];
        d.other[i] += s.other[i];
    }
}
int main(int argc, char **argv) {
    try {
        if (argc != 4)
            throw std::runtime_error("exhaustive TAG DLL DATABASE");
        std::string tag = argv[1], db = argv[3], id = deepprint::sha256(argv[2]);
        KisaLibrary dll(argv[2]);
        Bank bank;
        std::ostringstream samples;
        samples << "index,db,finger,shot,condition,seed\n";
        auto append = [&](const std::string &mode, int seed) {
            auto part = load(tag, db, mode, seed);
            auto path = root / "cache" / tag / (db + "_" + mode + "_" + std::to_string(seed) + ".bin");
            id += deepprint::sha256(path);
            for (size_t i = 0; i < part.size(); ++i)
                samples << bank.size() + i << ',' << db << ',' << part[i].finger << ',' << part[i].shot << ','
                        << mode << ',' << seed << '\n';
            bank.insert(bank.end(), std::make_move_iterator(part.begin()),
                        std::make_move_iterator(part.end()));
        };
        append("clean", 0);
        for (int seed : {3301, 3307})
            for (auto &mode : stochastic)
                append(mode, seed);
        for (auto &mode : pose)
            append(mode, 0);
        auto dir = root / "exhaustive" / tag / db;
        fs::create_directories(dir);
        auto identity = dir / "identity.txt";
        if (fs::exists(identity) && deepprint::readFile(identity) != id)
            throw std::runtime_error("Incompatible exhaustive cache");
        if (!fs::exists(identity))
            deepprint::writeNew(identity, id);
        if (!fs::exists(dir / "samples.csv"))
            deepprint::writeNew(dir / "samples.csv", samples.str());
        int n = bank.size();
        int64_t planned = int64_t(n) * (n - 1) / 2;
        const auto estimate = dir / "estimate.csv";
        if (!fs::exists(estimate)) {
            std::array<Counts, 4> sample{};
            std::ostringstream pilot, result;
            auto start = std::chrono::steady_clock::now();
            visit(dll, bank, 0, 1, sample, pilot);
            auto elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
            result << "images,unique_pairs,pilot_pairs,seconds_per_bidirectional_pair,estimated_seconds\n"
                   << n << ',' << planned << ',' << n - 1 << ',' << elapsed / (n - 1) << ','
                   << elapsed / (n - 1) * planned << '\n';
            deepprint::writeNew(estimate, result.str());
        }
        std::array<Counts, 4> total{};
        for (int lo = 0; lo < n; lo += 32) {
            auto name = dir / (std::to_string(lo) + ".hist");
            auto pairsFile = dir / ("pairs-" + std::to_string(lo) + ".csv");
            std::array<Counts, 4> shard{};
            if (fs::exists(name)) {
                auto bytes = deepprint::readFile(name);
                if (bytes.size() != sizeof shard)
                    throw std::runtime_error("Truncated exhaustive shard");
                std::memcpy(shard.data(), bytes.data(), sizeof shard);
            }
            if (!fs::exists(name) || !fs::exists(pairsFile)) {
                std::array<Counts, 4> observed{};
                std::ostringstream raw;
                raw << "i,j,genuine,same_shot,forward_1000,reverse_1000\n";
                visit(dll, bank, lo, std::min(n, lo + 32), observed, raw);
                if (fs::exists(name)) {
                    for (int k = 0; k < 4; ++k)
                        for (bool reverse : {false, true}) {
                            auto &a = reverse ? observed[k].reverse : observed[k].forward;
                            auto &b = reverse ? shard[k].reverse : shard[k].forward;
                            if (a.own != b.own || a.other != b.other || a.fail != b.fail ||
                                a.genuine != b.genuine || a.impostor != b.impostor ||
                                observed[k].asymmetric != shard[k].asymmetric)
                                throw std::runtime_error("Native replay differed from saved histogram");
                        }
                } else {
                    shard = observed;
                    deepprint::writeNew(
                        name, std::string(reinterpret_cast<const char *>(shard.data()), sizeof shard));
                }
                if (!fs::exists(pairsFile))
                    deepprint::writeNew(pairsFile, raw.str());
            }
            for (int k = 0; k < 4; ++k) {
                addHistogram(total[k].forward, shard[k].forward);
                addHistogram(total[k].reverse, shard[k].reverse);
                total[k].asymmetric += shard[k].asymmetric;
            }
        }
        auto summary = std::ofstream(dir / "summary.csv");
        summary << "db,subset,direction,genuine,impostor,fail,asymmetric,eer,threshold\n"
                << std::setprecision(12);
        Counts primary;
        auto row = [&](std::string name, const Counts &c) {
            for (int role : {0, 1}) {
                auto &h = role ? c.reverse : c.forward;
                summary << db << ',' << name << ',' << role << ',' << h.genuine << ',' << h.impostor << ','
                        << h.fail << ',' << c.asymmetric << ',';
                if (h.genuine && h.impostor) {
                    auto m = h.measure();
                    summary << m.eer << ',' << m.threshold;
                } else
                    summary << ',';
                summary << '\n';
            }
        };
        int64_t verified = 0;
        for (int k = 0; k < 4; ++k) {
            row(std::array<const char *, 4>{"clean-clean", "clean-aug", "aug-aug", "same-shot"}[k], total[k]);
            verified += total[k].forward.genuine + total[k].forward.impostor;
            if (k < 3) {
                addHistogram(primary.forward, total[k].forward);
                addHistogram(primary.reverse, total[k].reverse);
                primary.asymmetric += total[k].asymmetric;
            }
        }
        if (verified != planned)
            throw std::runtime_error("Wrong pair count");
        row("distinct-shot", primary);
        addHistogram(primary.forward, total[3].forward);
        addHistogram(primary.reverse, total[3].reverse);
        primary.asymmetric += total[3].asymmetric;
        row("including-derived", primary);
        std::cout << db << " completed " << verified << std::endl;
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
