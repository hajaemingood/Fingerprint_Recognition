#pragma once
#include "feature/fingerprint_features.h"

namespace fingerprint {
// Applies the enrollment/probe sensor calibration to the decoded working copies.
double compareSensorFeatures(Features& enrolled, int gallerySensor, Features& probe, int probeSensor);
}
