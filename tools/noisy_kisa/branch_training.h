#pragma once
#include "training.h"
#include <functional>

using AuxiliaryLoss = std::function<studytorch::Tensor(const research::Tail&, int)>;

void trainMixedBranches(const std::filesystem::path& model, const std::filesystem::path& banks,
                        const std::filesystem::path& output, double textureRate, double minutiaRate,
                        const AuxiliaryLoss& auxiliary = {});
