#include "bank.h"
#include "kisa_library.h"
#include <cmath>
#include <iostream>
using namespace study;

int compare(KisaLibrary &dll, std::vector<unsigned char> &a, std::vector<unsigned char> &b) {
    double score = 0;
    int error = 0;
    char msg[256]{};
    return dll.compare(a.data(), b.data(), &score, &error, msg) == 1 && !error
               ? int(std::lround(score * 1000))
               : -1;
}

int main() {
    try {
        KisaLibrary old(root / "dll/baseline/IndustryAlgorithm.dll"), candidate(root / "dll/geometry/IndustryAlgorithm.dll");
        std::ofstream out("log/noisy-kisa/geometry-compatibility.csv");
        out << "db,template_max_bytes,observed_min,observed_max,v1_v2_pairs,deep_fallback_mismatches,old_dll_"
               "rejects_v2,bad_templates_rejected,zero_support_fallback,unknown_type,end_type,branch_type\n";
        for (auto &db : databases) {
            auto v1 = load("baseline", db, "clean", 0), v2 = load("geometry", db, "clean", 0);
            size_t smallest = fingerprint::kSpatialMax, largest = 0;
            int wrong = 0, compared = 0, types[3]{};
            for (size_t i = 0; i < v2.size(); ++i) {
                auto &b = v2[i].bytes[0];
                smallest = std::min(smallest, b.size());
                largest = std::max(largest, b.size());
                geometry::Map map;
                fingerprint::Features feature;
                if (!fingerprint::decodeSpatial(b.data(), b.size(), feature, &map))
                    throw std::runtime_error("Cannot decode v2");
                for (auto &p : map.points)
                    ++types[p.type];
                for (size_t j = i + 1; j < v1.size(); ++j) {
                    auto expected = compare(old, v1[i].bytes[0], v1[j].bytes[1]);
                    wrong += compare(candidate, v1[i].bytes[0], v2[j].bytes[1]) != expected;
                    wrong += compare(candidate, v2[i].bytes[0], v1[j].bytes[1]) != expected;
                    wrong += compare(candidate, v1[i].bytes[0], v1[j].bytes[1]) != expected;
                    compared += 3;
                }
            }
            auto v = v2[0].bytes[0], other = v2[1].bytes[1];
            int rejected = 0;
            for (int offset : {4, int(fingerprint::kTemplateSize), int(fingerprint::kTemplateSize + 2),
                               int(fingerprint::kTemplateSize + 3), int(fingerprint::kTemplateSize + 4),
                               int(fingerprint::kSpatialPrefix + 16)}) {
                auto bad = v;
                bad[offset] = 255;
                rejected += compare(candidate, bad, other) == -1;
            }
            auto oldReject = compare(old, v, other) == -1;
            auto empty = v;
            auto e = empty.data() + fingerprint::kTemplateSize;
            e[0] = fingerprint::kSpatialPrefix & 255;
            e[1] = fingerprint::kSpatialPrefix >> 8;
            e[2] = 0;
            empty.resize(fingerprint::kSpatialPrefix);
            auto fallback = compare(candidate, empty, other) == compare(old, v1[0].bytes[0], v1[1].bytes[1]);
            out << db << ',' << fingerprint::kSpatialMax << ',' << smallest << ',' << largest << ','
                << compared << ',' << wrong << ',' << oldReject << ',' << rejected << ',' << fallback << ','
                << types[0] << ',' << types[1] << ',' << types[2] << '\n';
            if (!oldReject || wrong || rejected != 6 || !fallback || largest > fingerprint::kSpatialMax)
                throw std::runtime_error("Template compatibility mismatch for " + db);
        }
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
