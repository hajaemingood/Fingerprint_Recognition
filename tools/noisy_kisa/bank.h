#pragma once
#include "feature/template_manager.h"
#include "feature/sensor_template.h"
#include "feature/spatial_template.h"
#include "matching/fingerprint_matcher.h"
#include <array>
#include <filesystem>
#include <fstream>
#include <map>
#include <limits>
#include <sstream>
#include <vector>
#include <stdexcept>
namespace study {
namespace fs = std::filesystem;
inline const fs::path root = "experiments/noisy-kisa";
inline const std::vector<std::string> databases{"FVC2000_DB3_B", "FVC2002_DB2_B", "FVC2004_DB1_B"};
inline const std::vector<std::string> stochastic{"g5", "g20", "g40", "impulse", "speckle"};
inline const std::vector<std::string> pose{"rotate", "shift", "bright", "contrast", "flip"};
struct Item {
    unsigned finger{}, shot{};
    std::array<std::vector<unsigned char>, 2> bytes;
    std::array<fingerprint::Features, 2> embedding{};
    std::array<double, 2> ms{};
};
using Bank = std::vector<Item>;
inline Bank load(const std::string &tag, const std::string &db, const std::string &mode, int seed) {
    if (mode == "mixed") {
        Bank mixed(80);
        for (size_t n = 0; n < stochastic.size(); ++n) {
            auto bank = load(tag, db, stochastic[n], seed);
            for (size_t i = 0; i < bank.size(); ++i)
                if ((bank[i].finger - 101 + bank[i].shot - 1 + seed) % 5 == n)
                    mixed[i] = std::move(bank[i]);
        }
        return mixed;
    }
    const auto file = root / "cache" / tag / (db + "_" + mode + "_" + std::to_string(seed) + ".bin");
    if (!fs::exists(file.string() + ".id"))
        throw std::runtime_error("Missing completed cache: " + file.string());
    std::ifstream in(file, std::ios::binary);
    Bank bank(80);
    auto get = [&](auto &value) { in.read(reinterpret_cast<char *>(&value), sizeof value); };
    for (auto &x : bank) {
        get(x.finger);
        get(x.shot);
        for (int role : {0, 1}) {
            int size = 0;
            get(size);
            get(x.ms[role]);
            if (size < 0 || size > 1000000)
                throw std::runtime_error("Invalid template size");
            x.bytes[role].resize(size);
            in.read(reinterpret_cast<char *>(x.bytes[role].data()), size);
            if (size) {
                int sensor = 0;
                const auto* bytes = x.bytes[role].data();
                const bool tagged = size == fingerprint::kTemplateSize && bytes[4] == 3;
                const bool valid = tagged ? fingerprint::decodeSensorTemplate(bytes, x.embedding[role], sensor)
                                          : fingerprint::decodeSpatial(bytes, size, x.embedding[role]);
                if (!valid) throw std::runtime_error("Unsupported deep template");
            }
        }
        if (!in || x.shot < 1 || x.shot > 8 || x.finger < 101 || x.finger > 110)
            throw std::runtime_error("Invalid cache record: " + file.string());
    }
    if (in.peek() != EOF)
        throw std::runtime_error("Trailing cache record");
    return bank;
}
struct Metric {
    double eer, threshold;
};
struct Histogram {
    std::array<int64_t, 1001> own{}, other{};
    int64_t genuine = 0, impostor = 0, fail = 0;
    void add(bool same, int score) {
        ++(same ? genuine : impostor);
        if (score < 0) {
            ++fail;
            return;
        }
        if (score > 1000)
            throw std::runtime_error("Invalid score");
        ++(same ? own : other)[score];
    }
    Metric measure() const {
        if (!genuine || !impostor)
            throw std::runtime_error("Expected both pair classes");
        int64_t acceptedOwn = 0, acceptedOther = 0;
        Metric best{.5, 1.001};
        for (int t = 1000; t >= 0; --t) {
            if (!own[t] && !other[t])
                continue;
            acceptedOwn += own[t];
            acceptedOther += other[t];
            double f = double(acceptedOther) / impostor, n = double(genuine - acceptedOwn) / genuine;
            Metric current{(f + n) / 2, t / 1000.};
            if (f == n)
                return current;
            if (f > n)
                return current.eer < best.eer ? current : best;
            best = current;
        }
        return {std::numeric_limits<double>::quiet_NaN(), std::numeric_limits<double>::quiet_NaN()};
    }
};
inline std::map<unsigned, bool> development(const std::string &db) {
    std::ifstream in("log/weight-tuning-20261124-164133/dll-verification/split.csv");
    std::map<unsigned, bool> ids;
    std::string line;
    while (std::getline(in, line)) {
        std::istringstream row(line);
        std::string name, id, group;
        std::getline(row, name, ',');
        std::getline(row, id, ',');
        std::getline(row, group);
        if (name == db)
            ids[std::stoul(id)] = group.find("development") == 0;
    }
    if (ids.size() != 10)
        throw std::runtime_error("Missing split");
    return ids;
}
} // namespace study
