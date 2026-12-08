#include "bank.h"
#include "branch_training.h"
#include "training.h"
#include <bitset>
#include <cstring>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <optional>
#include <set>

using namespace research;
using namespace studytorch;
const fs::path work = study::root / "id-study";
using Key = std::pair<int, std::string>;
using Dataset = std::map<std::string, std::map<Key, Tensor>>;
const std::array<std::string, 2> branches{"texture.6", "minutia_embedding._4_linear"};
constexpr int batch = 4;

Tensor project(const fs::path &path, const Weights &model) {
    auto bytes = deepprint::readFile(path);
    if (bytes.size() != 80 * 2560 * sizeof(float))
        throw std::runtime_error("Bad backbone cache " + path.string());
    std::vector<float> flat(80 * 2560);
    std::memcpy(flat.data(), bytes.data(), bytes.size());
    auto x = tensor(flat, {80, 2560});
    std::vector<Tensor> parts;
    for (int i = 0; i < 2; ++i) {
        auto k = branches[i];
        auto input = x.slice(1, i ? 1536 : 0, i ? 2560 : 1536);
        parts.push_back(norm(linear(input, model.tensors.at(k + ".weight"), model.tensors.at(k + ".bias"))));
    }
    return cat(parts, 1);
}
Dataset loadData(const Weights &model, int fold, int limit, int firstView = 0, bool maskValidation = false,
                 const fs::path &continuation = {}, bool gated = false) {
    Dataset data;
    int perEpoch = fold == 4 ? 20 : 15;
    int epochs = (limit + perEpoch - 1) / perEpoch;
    for (auto &db : study::databases) {
        auto &banks = data[db];
        auto fetch = [&](int seed, const std::string &mode) {
            auto directory = maskValidation && db == study::databases[1]
                ? study::root / "refinement/masked" : work / "features";
            if (!continuation.empty()) {
                if (gated && db == study::databases[1]) directory = continuation / "gate";
                else if (seed == 5119) directory = continuation / "ordinary";
            }
            banks[{seed, mode}] = project(directory / db / (std::to_string(seed) + "-" + mode + ".f32"), model);
        };
        fetch(0, "clean");
        for (int i = 0; i < epochs * 3; ++i)
            fetch(5119, "draw" + std::to_string(firstView + i));
        for (int seed : fold == 4 ? std::vector<int>{6121, 6127} : std::vector<int>{6803}) {
            for (auto &mode : study::stochastic)
                fetch(seed, mode);
            std::vector<Tensor> mixed;
            for (int i = 0; i < 80; ++i) {
                auto &mode = study::stochastic[(i / 8 + i % 8 + seed) % 5];
                mixed.push_back(select(banks.at({seed, mode}), {i}));
            }
            banks[{seed, "mixed"}] = cat(mixed, 0);
        }
    }
    return data;
}
bool retained(int i, int fold) { return fold == 4 || (i % 8) / 2 != fold; }
using Triple = std::array<I, 3>;
std::vector<Triple> schedule(int fold, std::mt19937 &rng) {
    std::vector<int> shots;
    for (int s = 0; s < 8; ++s)
        if (retained(s, fold))
            shots.push_back(s);
    auto shift = [&](int n) { return std::uniform_int_distribution<int>(1, n - 1)(rng); };
    int negativeIdOffset = shift(10);
    std::vector<Triple> result;
    for (int finger = 0; finger < 10; ++finger) {
        int positiveOffset = shift(shots.size()), negativeOffset = shift(shots.size());
        for (size_t j = 0; j < shots.size(); ++j)
            result.push_back(
                {8 * finger + shots[j], 8 * finger + shots[(j + positiveOffset) % shots.size()],
                 8 * ((finger + negativeIdOffset) % 10) + shots[(j + negativeOffset) % shots.size()]});
    }
    std::shuffle(result.begin(), result.end(), rng);
    return result;
}
Tensor weighted(const Tensor &y) {
    return cat({y.slice(1, 0, 256) * float(std::sqrt(.22)), y.slice(1, 256, 512) * float(std::sqrt(.78))}, 1);
}

Vectors vectors(const Tensor& t) {
    Vectors result(80);
    const auto flat = t.values();
    if (flat.size() != 80 * 512) throw std::runtime_error("Invalid mining features");
    std::memcpy(result.data(), flat.data(), flat.size() * sizeof(float));
    return result;
}
using Priorities = std::array<std::array<double,80>,80>;
void reassignNegatives(std::vector<Triple>& triples, const Priorities& priority) {
    // Swaps preserve the multiset of strong-noise images and all odd slots.
    for (int pass = 0; pass < 2; ++pass) {
        for (size_t i = 0; i < triples.size(); i += 2) {
            for (size_t j = i+2; j < triples.size(); j += 2) {
                auto& a = triples[i]; auto& b = triples[j];
                if (a[0]/8 == b[2]/8 || b[0]/8 == a[2]/8) continue;
                if (priority[a[0]][b[2]] + priority[b[0]][a[2]] > priority[a[0]][a[2]] + priority[b[0]][b[2]])
                    std::swap(a[2],b[2]);
            }
        }
    }
}
void mineNoiseConfusions(std::vector<Triple>& triples, const std::map<Key,Tensor>& banks, int view) {
    const auto clean = vectors(banks.at({0,"clean"}));
    const auto anchors = vectors(banks.at({5119,"draw" + std::to_string(view)}));
    const auto negatives = vectors(banks.at({5119,"draw" + std::to_string(view+2)}));
    auto score = [](const auto& a, const auto& b) {
        return fingerprint::fuseBranchScores(fingerprint::compareBranches(a,b), .22);
    };
    Priorities priority{};
    for (const auto& a : triples) {
        for (const auto& b : triples) {
            const auto i = a[0], j = b[2];
            const double noisy = score(anchors[i], negatives[j]);
            priority[i][j] = noisy + std::max(0., noisy-score(clean[i],clean[j]));
        }
    }
    reassignNegatives(triples,priority);
}

const std::array<int,3> gaussianSeeds{11801,11813,11827};
const std::array<int, 3> exposureSeeds{13001, 13003, 13007};
struct ExposureTraining {
    std::array<Tensor, 3> weak;
    std::array<Tensor, 3> strong;
    int strongTriplets;
};
struct GaussianTraining {
    std::array<Tensor,3> views;
    Priorities priorities{};
    bool mine;
};
void gaussianPriorities(GaussianTraining &trial, const Tensor &cleanBank, std::ostream &audit) {
    auto clean = vectors(cleanBank);
    auto a = vectors(trial.views[0]), p = vectors(trial.views[1]), n = vectors(trial.views[2]);
    auto score = [](const auto& x, const auto& y) {
        return int(std::lround(1000*fingerprint::fuseBranchScores(fingerprint::compareBranches(x,y),.22)));
    };
    study::Histogram first, second;
    for (int i=0;i<80;++i) for (int j=i+1;j<80;++j) {
        first.add(i/8==j/8,score(a[i],n[j]));
        second.add(i/8==j/8,score(p[i],a[j]));
    }
    const int t1=std::lround(first.measure().threshold*1000), t2=std::lround(second.measure().threshold*1000);
    audit << "anchor,negative,clean,first,second,t1,t2,repeated,priority\n";
    for (int i=0;i<80;++i) for (int j=0;j<80;++j) {
        if (i/8==j/8) continue;
        const int base=score(clean[i],clean[j]), s1=score(a[i],n[j]), s2=score(p[i],a[j]);
        const int lower=std::min(s1,s2);
        const bool repeated=s1>=t1 && s2>=t2 && lower>base;
        // Two secondary scores per swap sum to at most 4000. One repeated acceptance takes precedence.
        const int priority=10000*int(repeated)+lower+std::max(0,lower-base);
        trial.priorities[i][j]=priority;
        audit << i << ',' << j << ',' << base << ',' << s1 << ',' << s2 << ',' << t1 << ',' << t2
              << ',' << repeated << ',' << priority << '\n';
    }
}
void minePositiveDrops(std::vector<Triple>& triples, const std::map<Key,Tensor>& banks, int view) {
    const int other = 12 + (view - 12 + 3) % 12;
    auto draw = [&](int index) { return vectors(banks.at({5119, "draw" + std::to_string(index)})); };
    const auto clean = vectors(banks.at({0,"clean"}));
    const auto a = draw(view), p = draw(view+1), b = draw(other), q = draw(other+1);
    auto score = [](const auto& x, const auto& y) {
        return fingerprint::fuseBranchScores(fingerprint::compareBranches(x,y), .22);
    };
    auto priority = [&](int i, int j) {
        const double base = score(clean[i],clean[j]);
        return std::max(0., base - std::max(score(a[i],p[j]), score(b[i],q[j])));
    };
    // Permute positive-role observations within a finger. Odd slots stay uniform.
    for (int pass = 0; pass < 2; ++pass)
        for (size_t i = 0; i < triples.size(); i += 2)
            for (size_t j = i+2; j < triples.size(); j += 2) {
                auto &x = triples[i], &y = triples[j];
                if (x[0]/8 != y[0]/8 || x[0] == y[1] || y[0] == x[1]) continue;
                if (priority(x[0],y[1]) + priority(y[0],x[1]) >
                    priority(x[0],x[1]) + priority(y[0],y[1]))
                    std::swap(x[1],y[1]);
            }
}
Tensor newClassifier(const Tensor &base, int fold) {
    auto x = weighted(base).values();
    std::vector<float> means(10 * 512);
    for (int i = 0; i < 80; ++i)
        if (retained(i, fold))
            for (int j = 0; j < 512; ++j)
                means[(i / 8) * 512 + j] += x[i * 512 + j];
    auto h = norm(tensor(means, {10, 512})).snapshot();
    h.trainable();
    return h;
}
void evaluate(std::ostream &out, const Dataset &data, const Tail *tail, int fold, int step, double alpha,
              bool sensor = false, bool counts = false) {
    for (auto &[db, banks] : data)
        for (auto &[key, base] : banks) {
            if (key.first == 5119)
                continue;
            Inputs in{};
            in.embed = base;
            auto flat = (tail ? tail->predict(in, 1.) : base).values();
            Vectors features(80);
            std::memcpy(features.data(), flat.data(), flat.size() * sizeof(float));
            study::Histogram h;
            for (int a = 0; a < 80; ++a)
                for (int b = a + 1; b < 80; ++b) {
                    if (fold < 4 && (retained(a, fold) || retained(b, fold)))
                        continue;
                    auto branches = fingerprint::compareBranches(features[a], features[b]);
                    const double weight = sensor && db == study::databases[0] ? .50 : .22;
                    h.add(a / 8 == b / 8, std::lround(1000 * fingerprint::fuseBranchScores(branches, weight)));
                }
            auto metric = h.measure();
            out << fold << ',' << step << ',' << alpha << ',' << db << ',' << key.first << ',' << key.second
                << ',' << h.genuine << ',' << h.impostor << ',' << metric.eer << ',' << metric.threshold;
            if (counts) {
                int t = std::lround(metric.threshold*1000);
                out << ',' << std::accumulate(h.own.begin(),h.own.begin()+t,int64_t{})
                    << ',' << std::accumulate(h.other.begin()+t,h.other.end(),int64_t{});
            }
            out << '\n';
        }
}
void train(const Weights &w, const Dataset &data, const fs::path &checkpoint, int fold, int limit,
           double alpha, const fs::path &output, std::ostream &scores, std::ostream &batches,
           bool exportModel, int firstView = 0, bool hard = false, bool teacher = false, bool positive = false,
           const Dataset *commonReference = nullptr, const GaussianTraining *gaussian = nullptr,
           const ExposureTraining *exposure = nullptr) {
    Config c;
    c.arm = "residual-both";
    c.rank = 16;
    std::mt19937 initial(104);
    Tail tail(w, c, initial);
    auto parameters = tail.parameters();
    std::map<std::string, Tensor> heads;
    std::map<std::string, std::mt19937> streams;
    const auto &reference = commonReference ? *commonReference : data;
    for (size_t index = 0; index < study::databases.size(); ++index) {
        auto db = study::databases[index];
        streams[db].seed(5123 + index);
        if (alpha > 0) {
            heads[db] = newClassifier(reference.at(db).at({0, "clean"}), fold);
            parameters.push_back(heads.at(db));
        }
    }
    AdamW optimizer(parameters, .001);
    std::map<std::string, std::vector<Triple>> schedules;
    int perEpoch = fold == 4 ? 20 : 15;
    for (int step = 0; step < limit; ++step) {
        int epoch = step / perEpoch, offset = (step % perEpoch) * batch;
        optimizer.clear();
        for (auto &db : study::databases) {
            const bool strong = gaussian && db == study::databases[1];
            const bool exposureDb = exposure && db == study::databases[1];
            const bool useExtraStrong = exposureDb &&
                (step + 1) * exposure->strongTriplets / 20 > step * exposure->strongTriplets / 20;
            if (!offset) {
                schedules[db] = schedule(fold, streams[db]);
                if (hard) mineNoiseConfusions(schedules.at(db), reference.at(db),
                                              firstView + 3*epoch);
                if (positive && db == study::databases[1]) minePositiveDrops(schedules.at(db), data.at(db), firstView + 3*epoch);
                if (strong && gaussian->mine) reassignNegatives(schedules.at(db),gaussian->priorities);
            }
            std::vector<Tensor> parts;
            std::vector<Tensor> targets;
            std::vector<float> labels(batch * 3 * 10);
            for (int role = 0; role < 3; ++role) {
                std::vector<I> indices;
                int view = firstView + 3 * epoch + role;
                for (int k = 0; k < batch; ++k) {
                    auto i = schedules.at(db).at(offset + k)[role];
                    indices.push_back(i);
                    labels[(role * batch + k) * 10 + i / 8] = 1.f;
                    int auditView = strong && k % 2 == 0 ? gaussianSeeds[role] : view;
                    if (exposureDb && k == 0) auditView = 0;
                    if (exposureDb && k == 1) auditView = exposureSeeds[role];
                    if (useExtraStrong && k == 3) auditView = -exposureSeeds[role];
                    if (batches.good())
                        batches << fold << ',' << step + 1 << ',' << db << ',' << k << ',' << role << ','
                                << i / 8 + 101 << ',' << i % 8 + 1 << ',' << auditView << '\n';
                }
                const auto &mixed = data.at(db).at({5119, "draw" + std::to_string(view)});
                if (exposureDb) {
                    const auto &clean = data.at(db).at({0, "clean"});
                    parts.push_back(select(clean, {indices[0]}));
                    parts.push_back(select(exposure->weak[role], {indices[1]}));
                    parts.push_back(select(mixed, {indices[2]}));
                    parts.push_back(select(useExtraStrong ? exposure->strong[role] : mixed, {indices[3]}));
                } else if (strong) {
                    for (int k=0;k<batch;++k)
                        parts.push_back(select(k%2==0 ? gaussian->views[role] : mixed,{indices[k]}));
                } else parts.push_back(select(mixed,indices));
                if (teacher) targets.push_back(select(data.at(db).at({0,"clean"}), indices));
            }
            Inputs in{};
            in.embed = cat(parts, 0);
            auto y = tail.predict(in, 1.);
            auto anchor = y.slice(0, 0, batch);
            auto positive = y.slice(0, batch, 2 * batch);
            auto negative = y.slice(0, 2 * batch, 3 * batch);
            auto triplet = mean(
                relu(number(.12f) + similarity(anchor, negative, .22) - similarity(anchor, positive, .22)));
            auto drift = anchor - in.embed.slice(0, 0, batch);
            auto loss = triplet + mean(sum1(drift * drift)) * .05f;
            if (teacher) {
                auto delta = weighted(y - cat(targets, 0));
                loss = loss + mean(sum1(delta * delta)) * .2f;
            }
            if (alpha > 0) {
                auto logits = mm(weighted(y), transpose(norm(heads.at(db)))) * 16.f;
                auto correct = sum1(logits * tensor(labels, {3 * batch, 10}));
                auto crossEntropy = mean(Tensor(THSTensor_logsumexp(logits.h(), 1, false)) - correct);
                loss = loss + crossEntropy * float(alpha);
            }
            loss = loss * (1.f / 3);
            if (!std::isfinite(loss.values().at(0)))
                throw std::runtime_error("Nonfinite training loss");
            THSTensor_backward(loss.h());
            check();
        }
        optimizer.step();
        if (step + 1 == limit || (fold == 4 && (step + 1 == 20 || step + 1 == 40)))
            evaluate(scores, data, &tail, fold, step + 1, alpha);
    }
    if (exportModel && !fs::exists(output))
        w.save(checkpoint, output, tail.merged(1.));
}
void tuneCleanFvc2002(const fs::path& model, const fs::path& banks, const fs::path& report,
                      const fs::path& exports = {}) {
    THSTorch_set_num_threads(2);
    const Weights weights(model);
    struct Cell {
        std::string database, condition;
        int seed;
        Tensor features;
    };
    const auto& target = study::databases[1];
    std::vector<Cell> cells;
    auto addCell = [&](const std::string& db, int seed, const std::string& condition) {
        cells.push_back({db, condition, seed,
                         project(banks / db / (std::to_string(seed) + "-" + condition + ".f32"), weights)});
    };
    addCell(target, 0, "clean");
    for (int seed : {13513, 13523})
        for (const auto& condition : {"g40", "mixed"})
            addCell(target, seed, condition);
    addCell(study::databases[0], 0, "clean");
    addCell(study::databases[2], 0, "clean");

    const auto& clean = cells.front().features;
    const auto reference = vectors(clean);
    std::ofstream out(report);
    out << std::setprecision(12)
        << "fold,held_ids,database,condition,seed,arm,genuine,impostor,eer_pct,threshold,baseline_threshold,fixed_fn,fixed_fp\n";
    for (int fold = 0; fold < 2; ++fold) {
        std::vector<I> anchors;
        std::string heldIds;
        for (int id = 0; id < 10; ++id) {
            if (id % 2 == fold) {
                if (!heldIds.empty()) heldIds += '|';
                heldIds += std::to_string(101 + id);
            } else {
                for (int shot = 0; shot < 8; ++shot) anchors.push_back(8 * id + shot);
            }
        }
        std::map<I, std::vector<I>> positives, negatives;
        for (auto anchor : anchors) {
            for (auto other : anchors) {
                if (anchor != other)
                    (anchor / 8 == other / 8 ? positives : negatives)[anchor].push_back(other);
            }
        }
        for (const auto& arm : {"frozen", "uniform", "hard"}) {
            Config config;
            config.arm = "residual-both";
            config.rank = 16;
            std::mt19937 initial(104), order(5123 + fold), sample(8123 + fold);
            Tail tail(weights, config, initial);
            const std::string name = arm;
            if (name == "hard") {
                for (auto anchor : anchors) {
                    const auto pairScore = [&](I other) {
                        return fingerprint::compareFeatures(reference[anchor], reference[other]);
                    };
                    std::stable_sort(positives[anchor].begin(), positives[anchor].end(),
                        [&](I a, I b) { return pairScore(a) < pairScore(b); });
                    std::stable_sort(negatives[anchor].begin(), negatives[anchor].end(),
                        [&](I a, I b) { return pairScore(a) > pairScore(b); });
                }
            }
            if (name != "frozen") {
                AdamW optimizer(tail.parameters(), .001);
                auto shuffled = anchors;
                for (int step = 0; step < 20; ++step) {
                    const auto offset = step * batch % shuffled.size();
                    if (offset == 0) std::shuffle(shuffled.begin(), shuffled.end(), order);
                    std::vector<I> a, p, n;
                    const auto choose = [&](const std::vector<I>& list) {
                        const auto count = name == "hard" ? std::size_t{3} : list.size();
                        return list[std::uniform_int_distribution<std::size_t>(0, count - 1)(sample)];
                    };
                    for (int k = 0; k < batch; ++k) {
                        const auto anchor = shuffled[offset + k];
                        a.push_back(anchor);
                        p.push_back(choose(positives.at(anchor)));
                        n.push_back(choose(negatives.at(anchor)));
                    }
                    Inputs input{};
                    input.embed = cat({select(clean, a), select(clean, p), select(clean, n)}, 0);
                    optimizer.clear();
                    const auto y = tail.predict(input, 1.);
                    const auto anchor = y.slice(0, 0, batch);
                    const auto positive = y.slice(0, batch, 2 * batch);
                    const auto negative = y.slice(0, 2 * batch, 3 * batch);
                    const auto triplet = mean(relu(number(.12f) + similarity(anchor, negative, .22)
                                                  - similarity(anchor, positive, .22)));
                    const auto drift = y - input.embed;
                    const auto loss = triplet + mean(sum1(drift * drift)) * .05f;
                    if (!std::isfinite(loss.values().at(0))) throw std::runtime_error("Nonfinite loss");
                    THSTensor_backward(loss.h());
                    check();
                    optimizer.step();
                }
            }
            if (name == "hard" && !exports.empty()) {
                fs::create_directories(exports);
                weights.save(model, exports / ("hard-fold-" + std::to_string(fold) + ".onnx"),
                             tail.merged(1.));
            }
            for (const auto& cell : cells) {
                Inputs input{};
                input.embed = cell.features;
                const auto original = vectors(cell.features);
                const auto candidate = name == "frozen" ? original : vectors(tail.predict(input, 1.));
                const auto weight = cell.database == study::databases[0] ? .5 : .22;
                study::Histogram baseline, scores;
                for (int i = 0; i < 80; ++i) {
                    if (cell.database == target && i / 8 % 2 != fold) continue;
                    for (int j = 0; j < i; ++j) {
                        if (cell.database == target && j / 8 % 2 != fold) continue;
                        const auto score = [&](const auto& embeddings) {
                            return std::lround(1000 * fingerprint::fuseBranchScores(
                                fingerprint::compareBranches(embeddings[i], embeddings[j]), weight));
                        };
                        baseline.add(i / 8 == j / 8, score(original));
                        scores.add(i / 8 == j / 8, score(candidate));
                    }
                }
                const auto base = baseline.measure(), result = scores.measure();
                const auto threshold = std::lround(1000 * base.threshold);
                out << fold << ',' << heldIds << ',' << cell.database << ',' << cell.condition << ','
                    << cell.seed << ',' << arm << ',' << scores.genuine << ',' << scores.impostor << ','
                    << 100 * result.eer << ',' << result.threshold << ',' << base.threshold << ','
                    << std::accumulate(scores.own.begin(), scores.own.begin() + threshold, int64_t{}) << ','
                    << std::accumulate(scores.other.begin() + threshold, scores.other.end(), int64_t{}) << '\n';
            }
        }
    }
    out.close();
    if (!out) throw std::runtime_error("Cannot save FVC2002 clean tuning results");
}

Tensor templateBank(const fs::path& file) {
    auto bytes = deepprint::readFile(file);
    if (bytes.size() != 80 * 512 * sizeof(float)) throw std::runtime_error("Bad template bank");
    std::vector<float> data(80 * 512);
    std::memcpy(data.data(), bytes.data(), bytes.size());
    return tensor(data, {80,512});
}

void trainSensorAdapter(const fs::path& model, const fs::path& banks, const fs::path& output,
                        bool continuation = false, int heldFold = -1, int heldTrialSteps = 0,
                        bool compareStrongMining = false, unsigned heldIds = 0,
                        bool useTemplates = false, bool rotatePositive = false,
                        double learningRate = .001, bool mixedOnly = false,
                        const std::vector<double>& schedule = {},
                        std::optional<double> minutiaRate = std::nullopt,
                        const AuxiliaryLoss& auxiliary = {}) {
    THSTorch_set_num_threads(2);
    const Weights weights(model);
    const auto get = [&](const char* name) {
        return useTemplates ? templateBank(banks/name) : project(banks/name,weights);
    };
    const auto clean = get("0-clean.f32");
    const auto strong = get("13513-g40.f32");
    const auto mixed = get("13513-mixed.f32");
    const auto rotated = rotatePositive ? templateBank(banks/"rotation.f32") : clean;
    const auto reference = vectors(clean);
    auto trainingImages = allIndices(80);
    if (heldFold >= 0 || heldIds != 0) {
        trainingImages.erase(std::remove_if(trainingImages.begin(), trainingImages.end(),
            [heldFold, heldIds](I i) {
                return heldIds ? (heldIds & (1u << (i / 8))) != 0 : (i / 8) % 2 == heldFold;
            }), trainingImages.end());
    }
    std::array<std::vector<I>, 80> positives, negatives, strongNegatives;
    const auto strongReference = compareStrongMining ? vectors(strong) : decltype(vectors(strong)){};
    for (I i : trainingImages) {
        for (I j : trainingImages) {
            if (i != j) (i / 8 == j / 8 ? positives : negatives)[i].push_back(j);
        }
        const auto score = [&](I j) { return fingerprint::compareFeatures(reference[i], reference[j]); };
        std::stable_sort(positives[i].begin(), positives[i].end(), [&](I a, I b) { return score(a) < score(b); });
        std::stable_sort(negatives[i].begin(), negatives[i].end(), [&](I a, I b) { return score(a) > score(b); });
        if (compareStrongMining) {
            strongNegatives[i] = negatives[i];
            const auto strongScore = [&](I j) {
                return fingerprint::fuseBranchScores(
                    fingerprint::compareBranches(strongReference[i], strongReference[j]), .22);
            };
            std::stable_sort(strongNegatives[i].begin(), strongNegatives[i].end(),
                             [&](I a, I b) { return strongScore(a) > strongScore(b); });
        }
    }
    auto arms = continuation
        ? std::vector<std::string>{"continued", "held-control", "reverse-control"}
        : std::vector<std::string>{"clean", "mixed"};
    if (heldFold >= 0 || heldIds != 0) arms = {"continued"};
    if (mixedOnly) arms = {continuation ? "continued" : "mixed"};
    if (compareStrongMining)
        arms = heldIds ? std::vector<std::string>{"continued", "exposure"}
                       : std::vector<std::string>{"exposure", "mined"};
    for (const auto& arm : arms) {
        Config config;
        config.arm = "residual-both";
        config.rank = 16;
        std::mt19937 initial(104), rng(5123);
        Tail tail(weights, config, initial);
        const auto branchParameters = [&](const std::string& branch) {
            return std::vector<Tensor>{tail.updates().at(branch + ".down"), tail.updates().at(branch + ".up")};
        };
        AdamW optimizer(minutiaRate ? branchParameters(branches[0]) : tail.parameters(), learningRate);
        std::optional<AdamW> minutiaOptimizer;
        if (minutiaRate) minutiaOptimizer.emplace(branchParameters(branches[1]), *minutiaRate);
        std::ofstream batchLog;
        if (mixedOnly) {
            batchLog.exceptions(std::ios::badbit | std::ios::failbit);
            batchLog.open(output / "batches.csv");
            batchLog << "step,slot,anchor_index,positive_index,negative_index,noisy\n";
        }
        auto anchors = trainingImages;
        std::shuffle(anchors.begin(), anchors.end(), rng);
        const int steps = !schedule.empty() ? static_cast<int>(schedule.size()) :
            (heldFold >= 0 || heldIds != 0 ? heldTrialSteps : (continuation ? 60 : 20));
        std::ofstream trace;
        if (!schedule.empty()) {
            trace.exceptions(std::ios::badbit | std::ios::failbit);
            trace.open(output / "steps.csv");
            trace << "step,learning_rate,loss_before_update";
            if (minutiaRate) trace << ",minutia_learning_rate";
            trace << '\n' << std::setprecision(17);
        }
        for (int step = 0; step < steps; ++step) {
            if (step == 20 && continuation && arm != "continued") {
                const auto dev = study::development(study::databases[1]);
                anchors.erase(std::remove_if(anchors.begin(), anchors.end(),
                    [&](I i) { return dev.at(101+i/8) != (arm == "held-control"); }), anchors.end());
            }
            const size_t offset = (step*batch) % anchors.size();
            if (step >= 20 && offset == 0) std::shuffle(anchors.begin(), anchors.end(), rng);
            std::vector<Tensor> a, p, n;
            const auto choose = [&](const auto& list) {
                return list[std::uniform_int_distribution<int>(0, 2)(rng)];
            };
            for (int k = 0; k < batch; ++k) {
                const auto i = anchors[offset + k];
                const bool noisy = arm != "clean" && k == 0;
                a.push_back(select(noisy ? strong : clean, {i}));
                const auto pick = [&](const auto& sorted) {
                    if (step < 20 || arm == "continued" || compareStrongMining) return choose(sorted);
                    std::vector<I> eligible;
                    for (auto other : sorted) {
                        if (std::find(anchors.begin(), anchors.end(), other) != anchors.end())
                            eligible.push_back(other);
                        if (eligible.size() == 3) break;
                    }
                    return choose(eligible);
                };
                const auto& positiveBank = noisy ? mixed : (rotatePositive && k == 1 ? rotated : clean);
                const auto positiveIndex = pick(positives[i]);
                p.push_back(select(positiveBank, {positiveIndex}));
                const auto& negativeOrder = noisy && arm == "mined" ? strongNegatives[i] : negatives[i];
                const auto& negativeBank = noisy ? (arm == "exposure" || arm == "mined" ? strong : mixed) : clean;
                const auto negativeIndex = pick(negativeOrder);
                n.push_back(select(negativeBank, {negativeIndex}));
                if (mixedOnly)
                    batchLog << step + 1 << ',' << k << ',' << i << ',' << positiveIndex << ','
                             << negativeIndex << ',' << noisy << '\n';
            }
            Inputs input{};
            input.embed = cat({cat(a, 0), cat(p, 0), cat(n, 0)}, 0);
            optimizer.clear();
            if (minutiaOptimizer) minutiaOptimizer->clear();
            const auto y = tail.predict(input, 1.);
            const auto anchor = y.slice(0, 0, batch);
            const auto positive = y.slice(0, batch, 2 * batch);
            const auto negative = y.slice(0, 2 * batch, 3 * batch);
            const auto triplet = mean(relu(number(.12f) + similarity(anchor, negative, .22)
                                          - similarity(anchor, positive, .22)));
            const auto drift = y - input.embed;
            auto loss = triplet + mean(sum1(drift * drift)) * .05f;
            if (auxiliary) loss = loss + auxiliary(tail, step);
            if (!std::isfinite(loss.values().at(0))) throw std::runtime_error("Nonfinite adapter loss");
            THSTensor_backward(loss.h());
            check();
            if (!schedule.empty()) {
                optimizer.setLearningRate(schedule[step]);
                trace << step + 1 << ',' << schedule[step] << ',' << loss.values().at(0);
                if (minutiaRate) trace << ',' << *minutiaRate;
                trace << '\n';
            }
            optimizer.step();
            if (minutiaOptimizer) minutiaOptimizer->step();
        }
        std::ofstream header(output / (std::string(arm) + ".h"));
        header << "#pragma once\nnamespace fingerprint {\n"
               << std::showpoint << std::setprecision(std::numeric_limits<float>::max_digits10);
        for (const auto& direction : {"down", "up"}) {
            header << "inline constexpr float sensorAdapter_" << direction << "[2][4096] = {\n";
            for (const auto& branch : branches) {
                header << '{';
                for (const auto value : tail.updates().at(branch + "." + direction).values())
                    header << value << "f,";
                header << "},\n";
            }
            header << "};\n";
        }
        header << "}\n";
        header.close();
        if (!header) throw std::runtime_error("Cannot save adapter matrices");
    }
}

void compareTextureWidths(const fs::path& checkpoint, const fs::path& bank, const fs::path& output) {
    THSTorch_set_num_threads(2);
    const Weights model(checkpoint);
    const auto bytes = deepprint::readFile(bank);
    std::vector<float> flat(80 * 2560);
    if (bytes.size() != flat.size() * sizeof(float)) throw std::runtime_error("Invalid backbone bank");
    std::memcpy(flat.data(), bytes.data(), bytes.size());
    const auto x = tensor(flat, {80,2560}).slice(1,0,1536);
    const auto ids = study::development(study::databases[1]);
    std::vector<I> trainIds;
    for (int id=101;id<=110;++id) if (ids.at(id)) trainIds.push_back(id-101);
    std::vector<I> trainingImages;
    for (auto id : trainIds)
        for (int shot = 0; shot < 8; ++shot) trainingImages.push_back(id*8 + shot);
    const auto trainX = select(x, trainingImages);
    const auto rmsScale = [](const Tensor& activations) {
        const auto rms = std::sqrt(mean(activations * activations).values().at(0));
        if (!std::isfinite(rms) || rms <= 0) throw std::runtime_error("Degenerate texture activations");
        return 1.f / rms;
    };
    std::ofstream out(output);
    out << "width,i,j,texture\n" << std::setprecision(12);
    for (const int width : {256,512}) {
        auto w = model.tensors.at(branches[0]+".weight").snapshot();
        auto b = model.tensors.at(branches[0]+".bias").snapshot();
        const auto scale = rmsScale(linear(trainX, w, b));
        w = (w * scale).snapshot();
        b = (b * scale).snapshot();
        if (width == 512) {
            std::mt19937 initial(104);
            std::normal_distribution<float> distribution(0.f, .01f);
            std::vector<float> extension(256*1536);
            for (auto& value:extension) value=distribution(initial);
            const auto extra = tensor(extension,{256,1536});
            const auto extraScale = rmsScale(linear(trainX, extra));
            w=cat({w,extra * extraScale},0).snapshot();
            b=cat({b,tensor(std::vector<float>(256),{256})},0).snapshot();
        }
        w.trainable();
        b.trainable();
        AdamW optimizer({w,b},.0001);
        std::mt19937 rng(5123);
        for (int step=0;step<20;++step) {
            std::vector<I> a,p,n;
            for (size_t id=0;id<trainIds.size();++id) {
                const int shot=rng()%8, otherShot=(shot+1+rng()%7)%8;
                const auto negativeId=trainIds[(id+1+rng()%(trainIds.size()-1))%trainIds.size()];
                a.push_back(trainIds[id]*8+shot);
                p.push_back(trainIds[id]*8+otherShot);
                n.push_back(negativeId*8+rng()%8);
            }
            optimizer.clear();
            const auto embeddings=norm(linear(x,w,b));
            const auto anchor=select(embeddings,a);
            const auto loss=mean(relu(number(.20f)+sum1(anchor*select(embeddings,n))
                                                  -sum1(anchor*select(embeddings,p))));
            THSTensor_backward(loss.h());
            check();
            optimizer.step();
        }
        const auto y=norm(linear(x,w,b));
        const auto scores=mm(y,transpose(y)).values();
        for(int i=0;i<80;++i) for(int j=i+1;j<80;++j)
            out<<width<<','<<i<<','<<j<<','<<(1+scores[80*i+j])*.5<<'\n';
    }
    out.close();
    if (!out) throw std::runtime_error("Cannot save texture scores");
}

void trainMixedBranches(const fs::path& model, const fs::path& banks, const fs::path& output,
                        double textureRate, double minutiaRate, const AuxiliaryLoss& auxiliary) {
    trainSensorAdapter(model, banks, output, false, -1, 0, false, 0, false, false,
                       textureRate, true, std::vector<double>(20, textureRate), minutiaRate, auxiliary);
}

#ifndef FVC_SENSOR_TRAINING_LIBRARY
int main(int argc, char **argv) {
    try {
        const auto directory = study::root / "refinement";
        const std::string command = argc > 1 ? argv[1] : "";
        if (argc == 7 && command == "mixed-adapter-branches") {
            const auto parseRate = [](const std::string& arg) {
                size_t end = 0;
                const double value = std::stod(arg, &end);
                if (end != arg.size() || !std::isfinite(value) || value <= 0)
                    throw std::runtime_error("Expected a positive finite learning rate");
                return value;
            };
            const double textureRate = parseRate(argv[5]);
            trainMixedBranches(argv[2], argv[3], argv[4], textureRate, parseRate(argv[6]));
            return 0;
        }
        if (argc == 6 && (command == "mixed-adapter-schedule" || command == "mixed-adapter-prefix" ||
                          command == "continued-adapter-schedule")) {
            std::ifstream input(argv[5]);
            const bool continuation = command == "continued-adapter-schedule";
            const size_t expected = continuation ? 60 : 20;
            std::vector<double> rates;
            while (input >> std::ws && input.peek() != std::char_traits<char>::eof()) {
                double rate = 0.;
                if (!(input >> rate) || !std::isfinite(rate) || rate <= 0)
                    throw std::runtime_error("Expected finite positive learning rates");
                rates.push_back(rate);
                if (rates.size() > expected) throw std::runtime_error("Too many learning rates");
            }
            if (rates.empty() || (command != "mixed-adapter-prefix" && rates.size() != expected))
                throw std::runtime_error("Schedule does not match the selected training recipe");
            trainSensorAdapter(argv[2],argv[3],argv[4],continuation,-1,0,false,0,false,false,rates.front(),true,rates);
            return 0;
        }
        if (argc == 6 && std::string(argv[1]) == "mixed-adapter-lr") {
            const std::string input = argv[5];
            size_t parsed = 0;
            const double rate = std::stod(input, &parsed);
            if (parsed != input.size() || !std::isfinite(rate) || rate <= 0)
                throw std::runtime_error("Expected a positive finite learning rate");
            trainSensorAdapter(argv[2], argv[3], argv[4], false, -1, 0, false, 0, false, false, rate, true);
            return 0;
        }
        if (argc == 8 && std::string(argv[1]) == "development-templates") {
            const unsigned train = std::stoul(argv[5]);
            const int steps = std::stoi(argv[6]);
            const auto rotation = std::string(argv[7]);
            if (!train || (train & ~682u) || (steps != 20 && steps != 60) ||
                (rotation != "ordinary" && rotation != "rotation"))
                throw std::runtime_error("Invalid development training partition or recipe");
            if (std::bitset<10>(train).count() < 2) throw std::runtime_error("Need two training fingers");
            trainSensorAdapter(argv[2],argv[3],argv[4],true,-1,steps,false,1023u ^ train,true,rotation=="rotation");
            return 0;
        }
        if (argc == 6 && std::string(argv[1]) == "holdout-strong-exposure") {
            const auto ids = std::string(argv[5]);
            if (ids.size() != 5 || ids.find_first_not_of("0123456789") != std::string::npos ||
                std::set<char>(ids.begin(), ids.end()).size() != 5)
                throw std::runtime_error("Expected five distinct held ID offsets from 0 to 9");
            unsigned heldIds = 0;
            for (char id : ids) heldIds |= 1u << (id - '0');
            trainSensorAdapter(argv[2], argv[3], argv[4], true, -1, 60, true, heldIds);
            return 0;
        }
        if (argc == 7 && (std::string(argv[1]) == "holdout-sensor-adapter" ||
                          std::string(argv[1]) == "holdout-strong-mining")) {
            const int fold = std::stoi(argv[5]), steps = std::stoi(argv[6]);
            if ((fold != 0 && fold != 1) || (steps != 20 && steps != 60))
                throw std::runtime_error("Expected held fold 0 or 1 and 20 or 60 training steps");
            trainSensorAdapter(argv[2], argv[3], argv[4], true, fold, steps,
                               std::string(argv[1]) == "holdout-strong-mining");
            return 0;
        }
        if (argc == 5 && std::string(argv[1]) == "texture-width") {
            compareTextureWidths(argv[2],argv[3],argv[4]);
            return 0;
        }
        if (argc == 5 && (std::string(argv[1]) == "train-sensor-adapter" ||
                          std::string(argv[1]) == "continue-sensor-adapter")) {
            trainSensorAdapter(argv[2], argv[3], argv[4], std::string(argv[1]) == "continue-sensor-adapter");
            return 0;
        }
        if ((argc == 5 || argc == 6) && std::string(argv[1]) == "tune-clean-fvc2002") {
            tuneCleanFvc2002(argv[2], argv[3], argv[4], argc == 6 ? fs::path(argv[5]) : fs::path{});
            return 0;
        }
        if (argc == 7 && std::string(argv[1]) == "gaussian-exposure") {
            const fs::path model = argv[2], banks = argv[3], exposures = argv[4], out = argv[6];
            const int strongTriplets = std::stoi(argv[5]);
            if (strongTriplets != 0 && strongTriplets != 8 && strongTriplets != 20)
                throw std::runtime_error("Expected 0, 8 or 20 strong-noise triplets");
            THSTorch_set_num_threads(2);
            Weights weights(model);
            const auto data = loadData(weights, 4, 20, 24, false, banks, true);
            ExposureTraining exposure{};
            exposure.strongTriplets = strongTriplets;
            for (int role = 0; role < 3; ++role) {
                const auto seed = std::to_string(exposureSeeds[role]);
                exposure.weak[role] = project(exposures / (seed + "-train-g5.f32"), weights);
                exposure.strong[role] = project(exposures / (seed + "-train-g40.f32"), weights);
            }
            std::ofstream batches(out / "batches.csv"), trace(out / "training.csv");
            batches << "fold,step,db,batch_i,role,finger,shot,view\n";
            trace << "fold,steps,alpha,db,seed,mode,genuine,impostor,eer,threshold\n" << std::setprecision(14);
            train(weights, data, model, 4, 20, .2, out / "model.onnx", trace, batches,
                  true, 24, false, false, false, nullptr, nullptr, &exposure);
            trace.close();
            batches.close();
            if (!trace || !batches) throw std::runtime_error("Cannot write exposure training results");
            return 0;
        }
        if (argc==7 && std::string(argv[1])=="gaussian-negative") {
            // MODEL CONTINUATION_BANKS GAUSSIAN_BANKS exposure|mined OUTPUT_DIR
            const fs::path model=argv[2], banks=argv[3], strongBanks=argv[4], out=argv[6];
            const std::string arm=argv[5];
            if (arm!="exposure" && arm!="mined") throw std::runtime_error("Unknown Gaussian mining arm");
            THSTorch_set_num_threads(2);
            Weights w(model);
            auto ordinary=loadData(w,4,20,24,false,banks,false), gated=loadData(w,4,20,24,false,banks,true);
            GaussianTraining trial{};
            trial.mine=arm=="mined";
            for (int role=0;role<3;++role)
                trial.views[role]=project(strongBanks/(std::to_string(gaussianSeeds[role])+"-train-g40.f32"),w);
            std::ofstream batches(out/"batches.csv"), trace(out/"training.csv"), audit(out/"priorities.csv");
            batches << "fold,step,db,batch_i,role,finger,shot,view\n";
            trace << "fold,steps,alpha,db,seed,mode,genuine,impostor,eer,threshold\n" << std::setprecision(14);
            gaussianPriorities(trial,gated.at(study::databases[1]).at({0,"clean"}),audit);
            train(w,gated,model,4,20,.2,out/"model.onnx",trace,batches,true,24,true,false,false,&ordinary,&trial);
            trace.close(); batches.close(); audit.close();
            if (!trace || !batches || !audit) throw std::runtime_error("Cannot write Gaussian training results");
            return 0;
        }
        if (argc == 7 && std::string(argv[1]) == "continue-gate") {
            // MODEL BANK_DIRECTORY ordinary|gate OUTPUT_DIRECTORY STEPS
            const fs::path checkpoint = argv[2], banks = argv[3], output = argv[5];
            const std::string arm = argv[4];
            const int steps = std::stoi(argv[6]);
            if ((arm != "ordinary" && arm != "gate") || steps != 20)
                throw std::runtime_error("Expected registered continuation arm and 20 steps");
            THSTorch_set_num_threads(2);
            Weights weights(checkpoint);
            auto ordinary = loadData(weights,4,steps,24,false,banks,false);
            auto gated = loadData(weights,4,steps,24,false,banks,true);
            std::ofstream batches(output/"batches.csv"), trace(output/"training.csv");
            batches << "fold,step,db,batch_i,role,finger,shot,view\n";
            trace << "fold,steps,alpha,db,seed,mode,genuine,impostor,eer,threshold\n" << std::setprecision(14);
            train(weights,arm=="gate" ? gated : ordinary,checkpoint,4,steps,.2,output/"model.onnx",
                  trace,batches,true,24,true,false,false,&ordinary);
            batches.close();
            trace.close();
            if (!batches || !trace) throw std::runtime_error("Failed to write continuation training audit");
            return 0;
        }
        if (argc == 5 && std::string(argv[1]) == "score-continuation") {
            THSTorch_set_num_threads(2);
            Weights weights(argv[2]);
            const auto data = loadData(weights,4,0,24,false,argv[3],true);
            std::ofstream scores(argv[4]);
            scores << "fold,steps,alpha,db,seed,mode,genuine,impostor,eer,threshold,fn,fp\n" << std::setprecision(14);
            evaluate(scores,data,nullptr,4,0,0.,true,true);
            scores.close();
            if (!scores) throw std::runtime_error("Failed to write continuation scores");
            return 0;
        }
        if (argc == 7 && std::string(argv[1]) == "refine") {
            // refine LABEL MODE STEPS EXPORT MASK_VALIDATION
            fs::create_directories(directory);
            std::string label = argv[2];
            const int mode = std::stoi(argv[3]), steps = std::stoi(argv[4]);
            const bool masked = std::stoi(argv[6]) != 0;
            if (mode < 0 || (mode > 3 && mode != 5) || steps < 0 || steps > 80 || (steps && masked) ||
                (mode == 5 && steps != 80))
                throw std::runtime_error("Invalid refinement configuration");
            const fs::path model = "models/release/deepprint_id_b.onnx";
            THSTorch_set_num_threads(2);
            Weights weights(model);
            const auto data = loadData(weights, 4, steps, 12, masked);
            std::ofstream scores(directory/(label+".csv.tmp")), batches(directory/(label+"-batches.csv.tmp"));
            scores << "fold,steps,alpha,db,seed,mode,genuine,impostor,eer,threshold\n" << std::setprecision(14);
            batches << "fold,step,db,batch_i,role,finger,shot,view\n";
            evaluate(scores,data,nullptr,4,0,0.);
            if (steps) train(weights,data,model,4,steps,.2,directory/(label+".onnx"),scores,batches,
                             std::stoi(argv[5]) != 0,12,(mode&1)!=0,(mode&2)!=0,mode==5);
            scores.close(); batches.close();
            if (!scores || !batches) throw std::runtime_error("Writing refinement results failed");
            fs::rename(directory/(label+"-batches.csv.tmp"),directory/(label+"-batches.csv"));
            fs::rename(directory/(label+".csv.tmp"),directory/(label+".csv"));
            return 0;
        }
        if (argc == 5 && std::string(argv[1]) == "sensor-score") {
            THSTorch_set_num_threads(2);
            Weights weights(argv[2]);
            const auto data = loadData(weights,4,0);
            std::ofstream scores(argv[3]);
            scores << "fold,steps,alpha,db,seed,mode,genuine,impostor,eer,threshold,fn,fp\n" << std::setprecision(14);
            evaluate(scores,data,nullptr,4,80,.2,std::stoi(argv[4])!=0,true);
            scores.close();
            if (!scores) throw std::runtime_error("Writing sensor scores failed");
            return 0;
        }
        if (argc == 4 && std::string(argv[1]) == "refine-masked-score") {
            THSTorch_set_num_threads(2);
            Weights weights(argv[2]);
            auto data = loadData(weights,4,0,12,true);
            std::ofstream scores(directory/(std::string(argv[3])+".csv"));
            scores << "fold,steps,alpha,db,seed,mode,genuine,impostor,eer,threshold\n" << std::setprecision(14);
            evaluate(scores,data,nullptr,4,0,0.);
            scores.close();
            if (!scores) throw std::runtime_error("Writing masked scores failed");
            return 0;
        }
        const bool verifyGate = argc == 6 && std::string(argv[1]) == "verify-continuation";
        if (verifyGate || (argc == 2 && std::string(argv[1]) == "verify")) {
            THSTorch_set_num_threads(2);
            Weights w(verifyGate ? fs::path(argv[2]) : study::root / "training" / "4-independent.onnx");
            std::ofstream check(verifyGate ? argv[5] : "log/id-specialization/backbone-parity.csv");
            check << (verifyGate ? "mode,seed," : "")
                  << "db,role_templates,largest_component_error,pairs,quantized_pair_differences\n"
                  << std::setprecision(12);
            std::vector<std::pair<std::string,int>> cells;
            for (const auto &db : study::databases) cells.emplace_back(db,0);
            if (verifyGate) for (int seed : {6121,6127}) cells.emplace_back(study::databases[1],seed);
            for (const auto &[db, seed] : cells) {
                const std::string mode = seed ? "g40" : "clean";
                const auto directory = verifyGate && db == study::databases[1]
                    ? fs::path(argv[3])/"gate" : work/"features";
                auto x = vectors(project(directory/db/(std::to_string(seed)+"-"+mode+".f32"),w));
                auto native = study::load(verifyGate ? argv[4] : "trained",db,mode,seed);
                const double weight = verifyGate && db == study::databases[0] ? .50 : .22;
                double maxError = 0.;
                int changed = 0;
                for (int i = 0; i < 80; ++i) {
                    for (int role = 0; role < 2; ++role)
                        for (int k = 0; k < 512; ++k)
                            maxError =
                                std::max(maxError, std::abs(double(x[i][k]) - native[i].embedding[role][k]));
                    for (int j = i + 1; j < 80; ++j) {
                        auto q = [weight](const auto &a, const auto &b) {
                            return std::lround(1000 * fingerprint::fuseBranchScores(
                                                          fingerprint::compareBranches(a, b), weight));
                        };
                        changed += q(x[i], x[j]) != q(native[i].embedding[0], native[j].embedding[1]);
                    }
                }
                if (verifyGate) check << mode << ',' << seed << ',';
                check << db << ",160," << maxError << ",3160," << changed << '\n';
                if (maxError > .0001 || changed > 4)
                    throw std::runtime_error("Backbone/native mismatch on " + db);
            }
            check.close();
            if (!check) throw std::runtime_error("Could not save backbone parity");
            return 0;
        }
        if (argc != 6)
            throw std::runtime_error("id_train LABEL FOLD STEPS ALPHA EXPORT");
        std::string label = argv[1];
        int fold = std::stoi(argv[2]), limit = std::stoi(argv[3]);
        double alpha = std::stod(argv[4]);
        if (fold < 0 || fold > 4 || limit < 1 || limit > 80 || alpha < 0)
            throw std::runtime_error("Invalid configuration");
        auto checkpoint = study::root / "training" / (std::to_string(fold) + "-independent.onnx");
        THSTorch_set_num_threads(2);
        Weights w(checkpoint);
        auto data = loadData(w, fold, limit);
        std::ofstream out(work / (label + ".csv.tmp")), batches(work / (label + "-batches.csv.tmp"));
        out << "fold,steps,alpha,db,seed,mode,genuine,impostor,eer,threshold\n" << std::setprecision(14);
        batches << "fold,step,db,batch_i,role,finger,shot,view\n";
        evaluate(out, data, nullptr, fold, 0, 0.);
        train(w, data, checkpoint, fold, limit, alpha, work / (label + ".onnx"), out, batches,
              std::stoi(argv[5]) != 0);
        out.close();
        batches.close();
        if (!out || !batches)
            throw std::runtime_error("Writing training results failed");
        fs::rename(work / (label + "-batches.csv.tmp"), work / (label + "-batches.csv"));
        fs::rename(work / (label + ".csv.tmp"), work / (label + ".csv"));
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
#endif
