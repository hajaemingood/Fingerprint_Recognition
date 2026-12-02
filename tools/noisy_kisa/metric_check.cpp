#include "bank.h"
#include "verification_metrics.h"
#include <cmath>
#include <iostream>
#include <random>

int main() {
    // Compact score fans deliberately create ties, exact crossings and unreachable crossings.
    std::mt19937 rng(3017);
    for (int run = 0; run < 3000; ++run) {
        study::Histogram histogram;
        std::vector<VerificationScore> successes;
        for (int j = 0; j < 100; ++j) {
            const bool same = j < 29;
            int score = 100 * (rng() % 11);
            if (run == 0 || rng() % 7 == 0)
                score = -1;
            histogram.add(same, score);
            if (score >= 0)
                successes.push_back({score / 1000., same});
        }
        auto reference = equalErrorOperatingPoint(successes, {29, 71});
        auto actual = histogram.measure();
        if (!reference) {
            if (!std::isnan(actual.eer))
                return 1;
        } else if (actual.threshold != reference->threshold ||
                   std::abs(actual.eer - reference->averageError()) > 1e-14) {
            std::cerr << "Mismatch for trial " << run << '\n';
            return 1;
        }
    }
    std::cout << "3000 tied/failed score lists matched the grading implementation\n";
}
