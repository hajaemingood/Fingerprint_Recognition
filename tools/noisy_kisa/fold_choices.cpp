#include "bank.h"
#include <cmath>
#include <iomanip>
#include <iostream>
#include <tuple>
using namespace study;

struct Cell {
    double clean{}, noisy{};
};
int main() {
    try {
        std::ofstream choices("log/noisy-kisa/fold-feature-choice.csv"),
            grid("log/noisy-kisa/fold-feature-grid.csv");
        choices << "fold,db,tag,texture_weight\n";
        grid << "fold,filter,center,texture_weight,clean_macro_loss_pp,clean_max_loss_pp,gain_pp,eligible\n"
             << std::setprecision(12);
        const std::array<double, 5> weights{0, .22, .5, .78, 1};
        for (unsigned fold = 0; fold < 4; ++fold) {
            unsigned validation = (2 * fold + 2) % 8 + 1, gallery = validation % 8 + 1;
            std::map<std::tuple<std::string, std::string, double>, Cell> cells;
            for (auto &db : databases) {
                std::vector<std::string> tags{"baseline"};
                if (db == databases[1])
                    tags.insert(tags.end(), {"none", "median"});
                if (db == databases[2])
                    tags.push_back("center");
                auto modes = stochastic;
                modes.push_back("mixed");
                modes.push_back("clean");
                for (auto &tag : tags)
                    for (auto &mode : modes) {
                        auto bank = load(tag, db, mode, mode == "clean" ? 0 : 2203);
                        std::array<Histogram, 5> hist;
                        for (auto &a : bank)
                            if (a.shot == gallery)
                                for (auto &b : bank)
                                    if (b.shot == validation) {
                                        auto scores =
                                            fingerprint::compareBranches(a.embedding[0], b.embedding[1]);
                                        bool ok = !a.bytes[0].empty() && !b.bytes[1].empty();
                                        for (size_t k = 0; k < weights.size(); ++k)
                                            hist[k].add(
                                                a.finger == b.finger,
                                                ok ? int(std::lround(1000 * fingerprint::fuseBranchScores(
                                                                                scores, weights[k])))
                                                   : -1);
                                    }
                        for (size_t k = 0; k < weights.size(); ++k) {
                            if (hist[k].genuine != 10 || hist[k].impostor != 90)
                                throw std::runtime_error("Bad inner split");
                            auto eer = 100 * hist[k].measure().eer;
                            auto &cell = cells[{db, tag, weights[k]}];
                            if (mode == "clean")
                                cell.clean = eer;
                            else
                                cell.noisy += eer / 6;
                        }
                    }
            }
            auto meanCost = [&](const std::array<std::string, 3> &tags, double w) {
                double sum = 0;
                for (size_t d = 0; d < 3; ++d)
                    sum += cells.at({databases[d], tags[d], w}).noisy / 3;
                return sum;
            };
            std::array<std::string, 3> original{"baseline", "baseline", "baseline"}, winner = original;
            double winnerWeight = .22, base = meanCost(original, .22);
            auto best = std::make_tuple(base, 0, 0.);
            for (const std::string f : {"baseline", "none", "median"})
                for (const std::string c : {"baseline", "center"})
                    for (double w : weights) {
                        std::array<std::string, 3> tags{"baseline", f, c};
                        double noisy = meanCost(tags, w), average = 0, worst = -100;
                        for (size_t d = 0; d < 3; ++d) {
                            double delta = cells.at({databases[d], tags[d], w}).clean -
                                           cells.at({databases[d], "baseline", .22}).clean;
                            average += delta / 3;
                            worst = std::max(worst, delta);
                        }
                        bool eligible = base - noisy >= .10 && average <= .20 && worst <= .50;
                        auto key = std::make_tuple(noisy, int(f != "baseline") + int(c != "baseline"),
                                                   std::abs(w - .22));
                        if (eligible && key < best) {
                            best = key;
                            winner = tags;
                            winnerWeight = w;
                        }
                        grid << fold << ',' << f << ',' << c << ',' << w << ',' << average << ',' << worst
                             << ',' << base - noisy << ',' << eligible << '\n';
                    }
            for (size_t d = 0; d < 3; ++d)
                choices << fold << ',' << databases[d] << ',' << winner[d] << ',' << winnerWeight << '\n';
        }
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
