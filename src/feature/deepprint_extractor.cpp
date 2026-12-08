#include "feature_extractor.h"
#if FINGERPRINT_RIDGE_GATE
#include "ridge_coherence.h"
#endif
#include "median3.h"
#if FVC_DIST_QUALITY_GATE
#include "denoising_quality.h"
#endif
#if FINGERPRINT_FVC2004_IMPULSE_REPAIR
#include "impulse_repair.h"
#endif
#if FINGERPRINT_DIRECTIONAL_DENOISING
#include "directional_denoising.h"
#endif
#if FINGERPRINT_MASK_BACKGROUND
#include "bright_background.h"
#endif
#include "deepprint_preprocessing.h"
#include "deepprint_alignment.h"
#include "deepprint_resource.h"
#if FINGERPRINT_EXPERIMENT_GEOMETRY
#include "matching/minutiae_geometry.h"
#endif

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#define ORT_API_MANUAL_INIT
#include <onnxruntime_cxx_api.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <memory>
#include <stdexcept>
#include <string>
#include <type_traits>

namespace fingerprint {
namespace {

namespace fs = std::filesystem;

constexpr wchar_t kModuleAnchor[] = L"DeepPrint";
constexpr std::array<int64_t, 4> kInputShape{1, 1, kDeepPrintInputSize, kDeepPrintInputSize};

HMODULE recognitionModule(DWORD flags)
{
    HMODULE module = nullptr;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | flags, kModuleAnchor, &module)) {
        throw std::runtime_error("Unable to locate the fingerprint DLL");
    }
    return module;
}

fs::path recognitionDirectory(HMODULE module)
{
    std::wstring path(32768, L'\0');
    const auto size = GetModuleFileNameW(module, path.data(), static_cast<DWORD>(path.size()));
    if (size == 0 || size >= path.size()) {
        throw std::runtime_error("Unable to read the fingerprint DLL path");
    }
    path.resize(size);
    return fs::path(path).parent_path();
}

struct ReleaseLibrary {
    void operator()(HMODULE module) const { FreeLibrary(module); }
};
using Library = std::unique_ptr<std::remove_pointer_t<HMODULE>, ReleaseLibrary>;

Library loadRuntime(const fs::path& directory)
{
    Library library(LoadLibraryExW((directory / L"onnxruntime.dll").c_str(), nullptr,
                                   LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32));
    if (!library) {
        const auto error = GetLastError();
        throw std::runtime_error("Cannot load onnxruntime.dll beside IndustryAlgorithm.dll (Windows error "
                                 + std::to_string(error) + ")");
    }
    const auto symbol = GetProcAddress(library.get(), "OrtGetApiBase");
    if (!symbol) {
        throw std::runtime_error("onnxruntime.dll does not export OrtGetApiBase");
    }
    decltype(&OrtGetApiBase) getApiBase = nullptr;
    static_assert(sizeof(getApiBase) == sizeof(symbol));
    std::memcpy(&getApiBase, &symbol, sizeof(symbol));
    const OrtApi* api = getApiBase()->GetApi(ORT_API_VERSION);
    if (!api) {
        throw std::runtime_error("Incompatible ONNX Runtime API version");
    }
    Ort::InitApi(api);
    return library;
}

class DeepPrintRuntime {
public:
    explicit DeepPrintRuntime(HMODULE module)
        : library_(loadRuntime(recognitionDirectory(module))), environment_(ORT_LOGGING_LEVEL_WARNING, "DeepPrint"),
          memory_(Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault))
    {
        const auto resource = FindResource(module, TEXT(DEEPPRINT_MODEL_RESOURCE_NAME), RT_RCDATA);
        const auto handle = resource ? LoadResource(module, resource) : nullptr;
        const auto data = handle ? LockResource(handle) : nullptr;
        const auto size = resource ? SizeofResource(module, resource) : 0;
        if (!data || !size) {
            throw std::runtime_error("Cannot read the embedded DeepPrint model");
        }
        Ort::SessionOptions options;
        options.SetIntraOpNumThreads(4);
        session_ = Ort::Session(environment_, data, size, options);
    }

    void extract(std::vector<float>& image, Features& embedding, [[maybe_unused]] geometry::Map* coordinates,
                 [[maybe_unused]] int sensor)
    {
        auto input = Ort::Value::CreateTensor<float>(memory_, image.data(), image.size(),
                                                      kInputShape.data(), kInputShape.size());
        const char* inputNames[] = {"image"
#if FINGERPRINT_RIDGE_GATE
            ,"study_mask"
#endif
        };
        const char* outputNames[] = {"embedding"
#if FINGERPRINT_EXPERIMENT_GEOMETRY
            ,"study_map_3","/binarize/Pad_1_output_0","/binarize/Cast_3_output_0"
#endif
        };
#if FINGERPRINT_RIDGE_GATE
        auto gate = sensor == 2 ? ridgeCoherenceGate(image, FINGERPRINT_RIDGE_COHERENCE_THRESHOLD) : std::vector<float>(image.size(),1.f);
        Ort::Value inputs[] = {std::move(input), Ort::Value::CreateTensor<float>(memory_, gate.data(), gate.size(),
                                                                                kInputShape.data(), kInputShape.size())};
        auto output = session_.Run(Ort::RunOptions{nullptr}, inputNames, inputs, std::size(inputs), outputNames, std::size(outputNames));
#else
        auto output = session_.Run(Ort::RunOptions{nullptr}, inputNames, &input, 1, outputNames, std::size(outputNames));
#endif
#if FINGERPRINT_EXPERIMENT_GEOMETRY
        const std::array<size_t,3> expected{6*129*129,299*299,299*299};
        for(size_t i=0;i<expected.size();++i){
            const auto spatial=output[i+1].GetTensorTypeAndShapeInfo();
            if(spatial.GetElementType()!=ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT || spatial.GetElementCount()!=expected[i])
                throw std::runtime_error("Unexpected minutia/foreground map shape");
        }
        if (coordinates) {
            *coordinates=geometry::peaks(output[1].GetTensorData<float>(),output[2].GetTensorData<float>());
            for(auto& p:coordinates->points)p.type=geometry::ridgeType(p,output[3].GetTensorData<float>());
        }
#endif
        const auto info = output.front().GetTensorTypeAndShapeInfo();
        const auto shape = info.GetShape();
        if (info.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT
            || shape.size() != 2 || shape[0] != 1
            || shape[1] != static_cast<std::int64_t>(kFeatureCount)) {
            throw std::runtime_error("DeepPrint model must produce one 512-float embedding");
        }
        const auto* values = output.front().GetTensorData<float>();
        std::copy_n(values, kFeatureCount, embedding.begin());
        double squaredNorm = 0.0;
        for (const float value : embedding) {
            if (!std::isfinite(value) || std::abs(value) > 1.001f) {
                throw std::runtime_error("DeepPrint model produced an invalid embedding");
            }
            squaredNorm += static_cast<double>(value) * value;
        }
        if (squaredNorm == 0.0) {
            throw std::runtime_error("DeepPrint model produced a zero embedding");
        }
    }

private:
    Library library_;
    Ort::Env environment_;
    Ort::MemoryInfo memory_;
    Ort::Session session_{nullptr};
};

DeepPrintRuntime& runtime()
{
    // KISA exposes no teardown entry point. Keep the inference session and its
    // worker pool resident until process exit, outside Windows DLL detach.
    static DeepPrintRuntime* const instance = [] {
        auto session = std::make_unique<DeepPrintRuntime>(recognitionModule(GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT));
        recognitionModule(GET_MODULE_HANDLE_EX_FLAG_PIN);
        return session.release();
    }();
    return *instance;
}

} // namespace

bool extractFeatures(int iType, const unsigned char* image, Features& features, geometry::Map* coordinates)
{
    const auto format = imageFormat(iType);
    if (format.width == 0) {
        return false;
    }
    auto mode = deepPrintPreprocessingForType(iType, FINGERPRINT_FVC2004_ROI);
#if FINGERPRINT_NO_BILATERAL || FINGERPRINT_MEDIAN
    if (iType == 2) mode = DeepPrintPreprocessing::Standard;
#endif
#if FINGERPRINT_MEDIAN
    std::vector<unsigned char> filtered;
    if (iType == 2) {
        filtered = median3(image, format.width, format.height);
#if FINGERPRINT_ADAPTIVE_MEDIAN
        if (medianResidual(image, filtered) >= FINGERPRINT_ADAPTIVE_MEDIAN_CUTOFF
#if FVC_DIST_QUALITY_GATE
            && medianBlockCoherence(filtered, format.width, format.height) >= 0.45
#endif
        ) {
#if FINGERPRINT_DIRECTIONAL_DENOISING
            filtered = denoiseAlongRidges(image, filtered, format.width, format.height,
                                          FINGERPRINT_ADAPTIVE_MEDIAN_CUTOFF);
#else
            auto second = median3(filtered.data(), format.width, format.height);
#if FINGERPRINT_MEDIAN_RIDGE_GUARD
            if (preservesRidgeCoherence(preprocessDeepPrint(filtered.data(), format, mode),
                                        preprocessDeepPrint(second.data(), format, mode),
                                        FINGERPRINT_RIDGE_COHERENCE_THRESHOLD))
#endif
                filtered.swap(second);
#endif
        }
#endif
#if FINGERPRINT_MASK_BACKGROUND
        whitenBrightBackground(filtered, format.width, format.height);
#endif
        image = filtered.data();
    }
#endif
#if FINGERPRINT_FVC2004_IMPULSE_REPAIR
    std::vector<unsigned char> repaired;
    if (iType == 3) {
#if FVC_DIST_TIP_GUARD
        const auto preserve = minutiaNeighborhood(image, format.width, format.height);
        repaired = repairImpulse(image, format.width, format.height, preserve);
#else
        repaired = repairImpulse(image, format.width, format.height);
#endif
        image = repaired.data();
    }
#endif
    auto input = preprocessDeepPrint(image, format, mode);
#if FINGERPRINT_TRIAL_ALIGNMENT
    if (iType == 2) input = alignInput(input, FINGERPRINT_TRIAL_ALIGNMENT_MODE);
#endif
#if FINGERPRINT_EXPERIMENT_CENTER
    if (iType == 3) input = alignInput(input, "half-center");
#endif
    runtime().extract(input, features,coordinates,iType);
    return true;
}

} // namespace fingerprint
