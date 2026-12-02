#include "bank.h"
#include "cache.h"
#include "training.h"
#include <cstring>
#include <iomanip>
#include <iostream>
using namespace research;
namespace {
const fs::path model = "models/release/deepprint_texminu_512.onnx";
const auto dir = study::root / "training";
Inputs fromBank(const study::Bank &samples) {
    std::vector<float> values;
    for (auto &s : samples) {
        if (s.bytes[0].empty() || s.bytes[0] != s.bytes[1])
            throw std::runtime_error("Expected valid identical input role embeddings for offline training");
        values.insert(values.end(), s.embedding[0].begin(), s.embedding[0].end());
    }
    Inputs in{};
    in.embed = studytorch::tensor(values, {80, 512});
    return in;
}
FoldBanks trainingBanks(const std::string &arm, int fold, bool inner, std::ofstream &split) {
    FoldBanks banks;
    for (auto &db : study::databases) {
        auto &b = banks[db];
        auto raw = study::load("baseline", db, "clean", 0);
        unsigned v = (2 * fold + 2) % 8 + 1;
        for (size_t i = 0; i < raw.size(); ++i) {
            unsigned s = raw[i].shot;
            bool outside = fold < 4 && (s == 2 * fold + 1 || s == 2 * fold + 2);
            bool val = fold < 4 && inner && s == v;
            if (!outside && !val)
                b.train.push_back(i);
            b.fingers.push_back(raw[i].finger);
            split << fold << ',' << inner << ',' << arm << ',' << db << ',' << raw[i].finger << ',' << s
                  << ','
                  << (outside ? "outer"
                      : val   ? "validation"
                              : "train")
                  << ',' << (inner && s == v % 8 + 1) << '\n';
        }
        b.images["original"] = fromBank(raw);
        if (arm == "old") {
            for (auto &group : settings(40))
                for (auto &name : group) {
                    auto file = study::root / "legacy" / (db + "_" + name + ".f32");
                    if (!fs::exists(file.string() + ".id"))
                        throw std::runtime_error("Missing legacy cache: " + file.string());
                    auto bytes = deepprint::readFile(file);
                    std::vector<float> values(80 * 512);
                    if (bytes.size() != values.size() * sizeof(float))
                        throw std::runtime_error("Incorrect legacy bank size");
                    std::memcpy(values.data(), bytes.data(), bytes.size());
                    b.images[name].embed = studytorch::tensor(values, {80, 512});
                }
        } else if (arm == "independent") {
            for (auto &mode : study::stochastic)
                b.images[mode] = fromBank(study::load("baseline", db, mode, 1103));
        }
    }
    return banks;
}
double evaluate(const Tail *tail, const Config &config, int fold, bool inner, int seed,
                const std::string &arm, const std::string &featureSet, std::ofstream &score) {
    double primary = 0;
    bool package = featureSet.rfind("package", 0) == 0;
    for (auto &choice :
         csv(package ? "log/noisy-kisa/feature-choice.csv" : "log/noisy-kisa/fold-feature-choice.csv")) {
        if (!package && std::stoi(choice.at("fold")) != fold)
            continue;
        auto db = choice.at("db"), tag = featureSet != "baseline" ? choice.at("tag") : "baseline";
        double weight = featureSet != "baseline" ? std::stod(choice.at("texture_weight")) : .22;
        auto development = study::development(db);
        auto modes = study::stochastic;
        modes.insert(modes.begin(), "clean");
        modes.push_back("mixed");
        for (auto &mode : modes) {
            auto bank = study::load(tag, db, mode, mode == "clean" ? 0 : seed);
            Vectors features;
            if (tail)
                features = embeddings(*tail, fromBank(bank), allIndices(80), config, 80);
            else
                for (auto &image : bank)
                    features.push_back(image.embedding[0]);
            study::Histogram h;
            unsigned v = (2 * fold + 2) % 8 + 1, reg = v % 8 + 1;
            for (size_t a = 0; a < 80; ++a)
                for (size_t b = inner ? 0 : a + 1; b < 80; ++b) {
                    if (inner) {
                        if (bank[a].shot != reg || bank[b].shot != v)
                            continue;
                    } else if ((bank[a].shot - 1) / 2 != unsigned(fold) ||
                               (bank[b].shot - 1) / 2 != unsigned(fold))
                        continue;
                    if (featureSet == "package-confirmation" &&
                        (development.at(bank[a].finger) || development.at(bank[b].finger)))
                        continue;
                    auto branches = fingerprint::compareBranches(features[a], features[b]);
                    h.add(bank[a].finger == bank[b].finger,
                          int(std::lround(1000 * fingerprint::fuseBranchScores(branches, weight))));
                }
            auto m = h.measure();
            score << fold << ',' << (inner ? "validation" : "outer") << ',' << seed << ',' << arm << ',' << db
                  << ',' << mode << ',' << h.genuine << ',' << h.impostor << ',' << m.eer << ','
                  << m.threshold << ',' << featureSet << ',' << weight << '\n';
            if (mode != "clean")
                primary += m.eer / 18.;
        }
    }
    return primary;
}
} // namespace
int main(int argc, char **argv) {
    try {
        if (argc < 2)
            throw std::runtime_error("fold_train validation|outer|deploy [winning arm]");
        std::string stage = argv[1];
        bool inner = stage == "validation", deploy = stage == "deploy";
        bool package = stage == "package";
        if (!inner && !deploy && !package && stage != "outer")
            throw std::runtime_error("Unknown stage");
        if ((deploy || package) &&
            (argc != 3 || (std::string(argv[2]) != "original" && std::string(argv[2]) != "old" &&
                           std::string(argv[2]) != "independent")))
            throw std::runtime_error("Specify winning training method");
        fs::create_directories(dir);
        Weights weights(model);
        studytorch::THSTorch_set_num_threads(2);
        std::ofstream split(dir / (stage + "-split.csv")), score(dir / (stage + "-scores.csv")),
            audit(dir / (stage + "-batches.csv"));
        score
            << "fold,split,seed,arm,db,condition,genuine,impostor,eer,threshold,feature_set,texture_weight\n"
            << std::setprecision(12);
        split << "fold,inner,arm,db,finger,shot,role,validation_gallery\n";
        audit << "fold,arm,steps,triplets_per_db_batch,aug_anchor,aug_positive,aug_negative\n";
        for (int fold = deploy ? 4 : 0; fold < (deploy ? 5 : 4); ++fold) {
            auto arms = deploy    ? std::vector<std::string>{argv[2]}
                        : package ? std::vector<std::string>{"frozen", argv[2]}
                                  : std::vector<std::string>{"frozen", "original", "old", "independent"};
            for (auto &arm : arms) {
                Config c;
                c.arm = "residual-both";
                c.rank = 4;
                c.steps = 48;
                c.rate = .0003;
                c.weight = .22;
                c.negatives = "mixed";
                std::array<size_t, 3> changed{};
                c.augmentedRoles = &changed;
                if (arm == "old")
                    c.mode = "all";
                if (arm == "independent")
                    c.mode = "independent";
                auto banks = trainingBanks(arm, fold, inner, split);
                std::mt19937 rng(104);
                Tail tail(weights, c, rng);
                if (arm != "frozen")
                    fit(tail, c, banks, 1103, 8, {});
                if (arm == "independent" && !changed[0])
                    throw std::runtime_error("No noisy anchors");
                audit << fold << ',' << arm << ',' << (arm == "frozen" ? 0 : c.steps) << ",8," << changed[0]
                      << ',' << changed[1] << ',' << changed[2] << '\n';
                if (!deploy)
                    for (int seed : inner ? std::vector<int>{2203} : std::vector<int>{3301, 3307})
                        for (const auto &featureSet :
                             package ? std::vector<std::string>{"package", "package-confirmation"}
                                     : std::vector<std::string>{"baseline", "fixed"})
                            evaluate(arm == "frozen" ? nullptr : &tail, c, fold, inner, seed, arm, featureSet,
                                     score);
                if (!inner && arm != "frozen") {
                    auto path = dir / (std::to_string(fold) + "-" + arm + ".onnx");
                    if (!fs::exists(path))
                        weights.save(model, path, tail.merged(1));
                }
                score.flush();
                audit.flush();
                split.flush();
                std::cout << stage << ' ' << fold << ' ' << arm << std::endl;
            }
        }
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
