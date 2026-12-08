#include "sensor_matcher.h"
#include "fingerprint_matcher.h"
#include "fvc2002_adapter_weights.h"

namespace fingerprint {
namespace {
using AdapterMatrix = float[2][4096];

void adapt(Features &features, const AdapterMatrix &down, const AdapterMatrix &up) {
    constexpr int width = 256;
    constexpr int rank = 16;
    for (int branch = 0; branch < 2; ++branch) {
        auto *values = features.data() + branch * width;
        float projected[rank]{};
        for (int r = 0; r < rank; ++r)
            for (int i = 0; i < width; ++i)
                projected[r] += down[branch][r * width + i] * values[i];
        for (int i = 0; i < width; ++i)
            for (int r = 0; r < rank; ++r)
                values[i] += up[branch][i * rank + r] * projected[r];
    }
}

void adaptSensorPair(int sensor, Features &gallery, Features &probe) {
    const auto apply = [&](const AdapterMatrix &down, const AdapterMatrix &up) {
        adapt(gallery, down, up);
        adapt(probe, down, up);
    };
    if (sensor == 2)
        apply(fingerprint::sensorAdapter_down, fingerprint::sensorAdapter_up);
    if (sensor == 1)
        apply(fingerprint::fvc2000::sensorAdapter_down, fingerprint::fvc2000::sensorAdapter_up);
    if (sensor == 3)
        apply(fingerprint::fvc2004::sensorAdapter_down, fingerprint::fvc2004::sensorAdapter_up);
}
} // namespace

double compareSensorFeatures(Features& enrolled, int gallerySensor, Features& probe, int probeSensor) {
    const double weight = gallerySensor == 1 && probeSensor == 1 ? .5 : kTextureWeight;
    if (gallerySensor == probeSensor)
        adaptSensorPair(gallerySensor, enrolled, probe);
    return fuseBranchScores(compareBranches(enrolled, probe), weight);
}
} // namespace fingerprint
