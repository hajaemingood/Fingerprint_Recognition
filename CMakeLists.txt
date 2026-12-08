cmake_minimum_required(VERSION 3.16)
project(IndustryAlgorithm LANGUAGES CXX)
set_property(DIRECTORY PROPERTY VS_STARTUP_PROJECT fingerprint_compare)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(MSVC)
    add_compile_options($<$<COMPILE_LANGUAGE:CXX>:/utf-8> $<$<COMPILE_LANGUAGE:CXX>:/DNOMINMAX>)
endif()

option(FINGERPRINT_DEEPPRINT "Build the DeepPrint KISA DLL alongside the evaluation tools" OFF)
option(FINGERPRINT_FVC2004_ROI "Crop foreground in DeepPrint KISA iType 3 inputs" ON)
set(release_model "${CMAKE_SOURCE_DIR}/models/release/deepprint_ft_ordinary_gate.onnx")
set(FINGERPRINT_DEEPPRINT_MODEL "${release_model}" CACHE FILEPATH "Exported DeepPrint ONNX model")
get_filename_component(FINGERPRINT_DEEPPRINT_MODEL "${FINGERPRINT_DEEPPRINT_MODEL}" ABSOLUTE BASE_DIR "${CMAKE_SOURCE_DIR}")
set(release_center OFF)
set(release_filter bilateral)
set(release_sensor OFF)
if(FINGERPRINT_DEEPPRINT_MODEL STREQUAL release_model)
    set(release_center ON)
    set(release_filter coherence)
    set(release_sensor ON)
endif()
option(FINGERPRINT_ADAPTIVE_MEDIAN "Enable a conditional FVC2002 second median pass" OFF)
option(FINGERPRINT_MEDIAN_RIDGE_GUARD "Require preserved ridge coherence for the second median pass" OFF)
option(FINGERPRINT_DIRECTIONAL_DENOISING "Use local ridge-directed FVC2002 denoising for strong noise" OFF)
option(FINGERPRINT_MASK_SPATIAL_SUPPORT "Require local support for the FVC2002 foreground mask" OFF)
option(FINGERPRINT_FVC2004_IMPULSE_REPAIR "Repair isolated black and white outliers before FVC2004 preprocessing" OFF)
option(FINGERPRINT_FVC2004_STABLE_ROI "Expand the FVC2004 crop when foreground bounds disagree" OFF)
set(FINGERPRINT_ADAPTIVE_MEDIAN_CUTOFF "21.09145" CACHE STRING "FVC2002 median residual cutoff")
set(FINGERPRINT_RIDGE_COHERENCE_THRESHOLD "0.18" CACHE STRING "FVC2002 ridge coherence threshold")
set(FINGERPRINT_TEXTURE_WEIGHT "0.22" CACHE STRING "Texture branch weight for DeepPrint matching")
option(FINGERPRINT_EXPERIMENT_CENTER "Apply half-center to FVC2004" ${release_center})
set(FINGERPRINT_FVC2002_ALIGNMENT "none" CACHE STRING "FVC2002 trial alignment: none, center, center-roll")
if(NOT FINGERPRINT_FVC2002_ALIGNMENT MATCHES "^(none|center|center-roll)$")
    message(FATAL_ERROR "Unknown FVC2002 alignment")
endif()
option(FINGERPRINT_EXPERIMENT_GEOMETRY "Build map-head candidate with v2 minutia templates" OFF)
option(FINGERPRINT_SENSOR_FUSION "Use 50 percent texture for two FVC2000 templates" ${release_sensor})
set(release_adapter "")
if(FINGERPRINT_DEEPPRINT_MODEL STREQUAL release_model AND FINGERPRINT_SENSOR_FUSION)
    set(release_adapter "${CMAKE_SOURCE_DIR}/models/release/fvc-benchmark-adapters.h")
endif()
set(FINGERPRINT_SENSOR_ADAPTER "${release_adapter}" CACHE FILEPATH "Optional sensor comparison adapter coefficients")
if(FINGERPRINT_SENSOR_FUSION AND FINGERPRINT_EXPERIMENT_GEOMETRY)
    message(FATAL_ERROR "Sensor and spatial template formats require separate candidates")
endif()
set(FINGERPRINT_EXPERIMENT_FVC2002 "${release_filter}" CACHE STRING "FVC2002 preprocessing: bilateral, none, median, masked, coherence")
if(NOT FINGERPRINT_EXPERIMENT_FVC2002 MATCHES "^(bilateral|none|median|masked|coherence)$")
    message(FATAL_ERROR "Unknown FVC2002 preprocessing")
endif()
option(FINGERPRINT_BUILD_GUI "Build the Windows KISA evaluation application" ON)
option(FINGERPRINT_BUILD_RESEARCH "Build native DeepPrint research tools" OFF)
set(FINGERPRINT_TORCH_NATIVE_DIR "" CACHE PATH "TorchSharp 0.105.0 and LibTorch CPU 2.5.1 native DLL directory for C++ training")
set(FINGERPRINT_ONNXRUNTIME_ROOT "${CMAKE_SOURCE_DIR}/build/dependencies/onnxruntime" CACHE PATH "Extracted Windows x64 ONNX Runtime NuGet package")
set(FINGERPRINT_DEEPPRINT_REFERENCE_DIR "" CACHE PATH "Reference vectors from the DeepPrint exporter")
get_filename_component(FINGERPRINT_ONNXRUNTIME_ROOT "${FINGERPRINT_ONNXRUNTIME_ROOT}" ABSOLUTE BASE_DIR "${CMAKE_SOURCE_DIR}")
if(FINGERPRINT_DEEPPRINT_REFERENCE_DIR)
    get_filename_component(FINGERPRINT_DEEPPRINT_REFERENCE_DIR "${FINGERPRINT_DEEPPRINT_REFERENCE_DIR}" ABSOLUTE BASE_DIR "${CMAKE_SOURCE_DIR}")
endif()

if(FINGERPRINT_DEEPPRINT)
    if(FINGERPRINT_DEEPPRINT_MODEL STREQUAL release_model)
        execute_process(COMMAND powershell.exe -NoProfile -ExecutionPolicy Bypass -File
            "${CMAKE_SOURCE_DIR}/tools/deepprint/prepare-release-model.ps1" RESULT_VARIABLE prepare_status)
        if(NOT prepare_status EQUAL 0)
            message(FATAL_ERROR "Could not prepare the ft-ordinary-gate release model")
        endif()
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
            "${CMAKE_SOURCE_DIR}/tools/deepprint/prepare-release-model.ps1"
            "${CMAKE_SOURCE_DIR}/models/release/ft-ordinary-gate-projections.f32")
    endif()
    enable_language(RC)
    add_library(IndustryAlgorithm SHARED
        src/api/kisa_api.cpp
        src/feature/deepprint_extractor.cpp
        src/feature/deepprint_alignment.cpp
        src/feature/deepprint_preprocessing.cpp
        src/matching/fingerprint_matcher.cpp
        src/feature/template_manager.cpp
    )
    target_include_directories(IndustryAlgorithm PUBLIC
        "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>" PRIVATE src)
    set(FINGERPRINT_FUSION_SETTINGS "" CACHE FILEPATH "Optional sensor-specific texture weights and template-quality rules")
    if(FINGERPRINT_FUSION_SETTINGS)
        configure_file("${FINGERPRINT_FUSION_SETTINGS}" fvc_fusion_settings.h COPYONLY)
        target_include_directories(IndustryAlgorithm PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
        target_compile_definitions(IndustryAlgorithm PRIVATE FINGERPRINT_CONFIGURED_FUSION=1)
    endif()
    if(FINGERPRINT_SENSOR_ADAPTER)
        if(NOT FINGERPRINT_SENSOR_FUSION)
            message(FATAL_ERROR "Comparison adapters require sensor-tagged templates")
        endif()
        configure_file("${FINGERPRINT_SENSOR_ADAPTER}" fvc2002_adapter_weights.h COPYONLY)
        target_include_directories(IndustryAlgorithm PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
        target_compile_definitions(IndustryAlgorithm PRIVATE FINGERPRINT_SENSOR_ADAPTER=1)
    endif()
    target_compile_definitions(IndustryAlgorithm PRIVATE
        FINGERPRINT_EXPERIMENT_CENTER=$<BOOL:${FINGERPRINT_EXPERIMENT_CENTER}>
        FINGERPRINT_TRIAL_ALIGNMENT=$<NOT:$<STREQUAL:${FINGERPRINT_FVC2002_ALIGNMENT},none>>
        FINGERPRINT_TRIAL_ALIGNMENT_MODE="${FINGERPRINT_FVC2002_ALIGNMENT}"
        FINGERPRINT_EXPERIMENT_GEOMETRY=$<BOOL:${FINGERPRINT_EXPERIMENT_GEOMETRY}>
        FINGERPRINT_SENSOR_FUSION=$<BOOL:${FINGERPRINT_SENSOR_FUSION}>
        FINGERPRINT_MEDIAN=$<OR:$<STREQUAL:${FINGERPRINT_EXPERIMENT_FVC2002},median>,$<STREQUAL:${FINGERPRINT_EXPERIMENT_FVC2002},masked>,$<STREQUAL:${FINGERPRINT_EXPERIMENT_FVC2002},coherence>>
        FINGERPRINT_ADAPTIVE_MEDIAN=$<BOOL:${FINGERPRINT_ADAPTIVE_MEDIAN}>
        FINGERPRINT_MEDIAN_RIDGE_GUARD=$<BOOL:${FINGERPRINT_MEDIAN_RIDGE_GUARD}>
        FINGERPRINT_DIRECTIONAL_DENOISING=$<BOOL:${FINGERPRINT_DIRECTIONAL_DENOISING}>
        FINGERPRINT_MASK_SPATIAL_SUPPORT=$<BOOL:${FINGERPRINT_MASK_SPATIAL_SUPPORT}>
        FINGERPRINT_FVC2004_IMPULSE_REPAIR=$<BOOL:${FINGERPRINT_FVC2004_IMPULSE_REPAIR}>
        FINGERPRINT_FVC2004_STABLE_ROI=$<BOOL:${FINGERPRINT_FVC2004_STABLE_ROI}>
        FINGERPRINT_ADAPTIVE_MEDIAN_CUTOFF=${FINGERPRINT_ADAPTIVE_MEDIAN_CUTOFF}
        FINGERPRINT_RIDGE_COHERENCE_THRESHOLD=${FINGERPRINT_RIDGE_COHERENCE_THRESHOLD}
        FINGERPRINT_RIDGE_GATE=$<STREQUAL:${FINGERPRINT_EXPERIMENT_FVC2002},coherence>
        FINGERPRINT_MASK_BACKGROUND=$<STREQUAL:${FINGERPRINT_EXPERIMENT_FVC2002},masked>
        FINGERPRINT_NO_BILATERAL=$<STREQUAL:${FINGERPRINT_EXPERIMENT_FVC2002},none>
        FINGERPRINT_TEXTURE_WEIGHT=${FINGERPRINT_TEXTURE_WEIGHT}
        FINGERPRINT_FVC2004_ROI=$<BOOL:${FINGERPRINT_FVC2004_ROI}>)
    set_target_properties(IndustryAlgorithm PROPERTIES PREFIX "")
    if(MINGW)
        target_link_options(IndustryAlgorithm PRIVATE -static -static-libstdc++)
    endif()

    set(ort_include "${FINGERPRINT_ONNXRUNTIME_ROOT}/build/native/include")
    set(ort_runtime "${FINGERPRINT_ONNXRUNTIME_ROOT}/runtimes/win-x64/native")
    set(ort_dll "${ort_runtime}/onnxruntime.dll")
    if(NOT FINGERPRINT_ONNXRUNTIME_ROOT OR NOT EXISTS "${ort_include}/onnxruntime_cxx_api.h"
       OR NOT EXISTS "${ort_dll}" OR NOT CMAKE_SIZEOF_VOID_P EQUAL 8)
        message(FATAL_ERROR "DeepPrint requires a Windows x64 build and FINGERPRINT_ONNXRUNTIME_ROOT pointing to the extracted Microsoft.ML.OnnxRuntime NuGet package")
    endif()
    if(NOT EXISTS "${FINGERPRINT_DEEPPRINT_MODEL}")
        message(FATAL_ERROR "Set FINGERPRINT_DEEPPRINT_MODEL to the ONNX file generated by export_deepprint")
    endif()

    # Regenerate the RC source when the ONNX changes, including for Visual Studio builds.
    set(model_rc "${CMAKE_CURRENT_BINARY_DIR}/deepprint_model.rc")
    configure_file(src/feature/deepprint_model.rc.in "${model_rc}.in" @ONLY)
    if(MSVC)
        # MS rc.exe preserves quotes around a named-resource identifier; windres does not.
        # Keep the runtime's lookup name intact without changing algorithm sources.
        file(READ "${model_rc}.in" model_rc_content)
        string(REPLACE "DEEPPRINT_MODEL_RESOURCE_NAME RCDATA"
            "DEEPPRINT_EMBEDDING_MODEL RCDATA" model_rc_content "${model_rc_content}")
        file(WRITE "${model_rc}.in" "${model_rc_content}")
        set_source_files_properties("${model_rc}" PROPERTIES COMPILE_OPTIONS "/c65001")
    endif()
    add_custom_command(OUTPUT "${model_rc}"
        COMMAND "${CMAKE_COMMAND}" -E copy "${model_rc}.in" "${model_rc}"
        DEPENDS "${model_rc}.in" "${FINGERPRINT_DEEPPRINT_MODEL}"
        VERBATIM)
    target_sources(IndustryAlgorithm PRIVATE "${model_rc}")
    target_include_directories(IndustryAlgorithm SYSTEM PRIVATE "${ort_include}")
    set_property(TARGET IndustryAlgorithm APPEND PROPERTY LINK_DEPENDS "${ort_dll}")
    add_custom_command(TARGET IndustryAlgorithm POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different "${ort_dll}" "$<TARGET_FILE_DIR:IndustryAlgorithm>"
        VERBATIM
    )
    install(FILES "${ort_dll}" DESTINATION . COMPONENT KisaAlgorithm)
    install(TARGETS IndustryAlgorithm RUNTIME DESTINATION . COMPONENT KisaAlgorithm)
endif()

add_library(fingerprint_tiff STATIC tools/fvc/fvc_dataset.cpp tools/fvc/tiff_image.cpp)
target_include_directories(fingerprint_tiff PUBLIC tools/fvc PRIVATE include)
target_link_libraries(fingerprint_tiff PUBLIC ole32 windowscodecs uuid)

add_library(gaussian_noise STATIC tools/noise/gaussian_noise.cpp)
target_include_directories(gaussian_noise PUBLIC tools/noise)

add_library(fingerprint_augmentation STATIC tools/noise/image_transform.cpp)
target_include_directories(fingerprint_augmentation PUBLIC tools/noise)
target_link_libraries(fingerprint_augmentation PUBLIC fingerprint_tiff PRIVATE gaussian_noise)

add_library(verification_metrics STATIC tools/evaluation/verification_metrics.cpp)
target_include_directories(verification_metrics PUBLIC tools/evaluation)

if(FINGERPRINT_BUILD_GUI)
    add_executable(fingerprint_compare WIN32
        app/main.cpp app/comparison_window.cpp app/fingerprint_image.cpp)
    target_include_directories(fingerprint_compare PRIVATE include)
    target_compile_definitions(fingerprint_compare PRIVATE FINGERPRINT_DYNAMIC_BACKEND)
    target_link_libraries(fingerprint_compare PRIVATE ole32 windowscodecs uuid comdlg32 gdi32)
    if(FINGERPRINT_DEEPPRINT)
        add_dependencies(fingerprint_compare IndustryAlgorithm)
    endif()
    if(MSVC)
        target_compile_options(fingerprint_compare PRIVATE /utf-8)
    elseif(MINGW)
        target_link_options(fingerprint_compare PRIVATE -municode -static -static-libstdc++)
    endif()
    install(TARGETS fingerprint_compare RUNTIME DESTINATION .)
endif()

add_executable(augment_fvc tools/noise/main.cpp)
target_link_libraries(augment_fvc PRIVATE fingerprint_augmentation gaussian_noise)
add_executable(evaluate_noise tools/evaluation/noise_evaluation.cpp)
target_include_directories(evaluate_noise PRIVATE include)
target_link_libraries(evaluate_noise PRIVATE fingerprint_tiff verification_metrics)

add_executable(tune_weights tools/evaluation/weight_tuning.cpp
    src/matching/fingerprint_matcher.cpp src/feature/template_manager.cpp)
target_include_directories(tune_weights PRIVATE src)
target_link_libraries(tune_weights PRIVATE fingerprint_tiff verification_metrics)
if(MINGW)
    target_link_options(augment_fvc PRIVATE -municode -static)
    target_link_options(evaluate_noise PRIVATE -municode -static)
    target_link_options(tune_weights PRIVATE -municode -static)
endif()

include(CTest)
if(FINGERPRINT_BUILD_RESEARCH)
    add_library(deepprint_onnx STATIC tools/deepprint/onnx_model.cpp)
    target_compile_definitions(deepprint_onnx PRIVATE NOMINMAX)
    target_link_libraries(deepprint_onnx PUBLIC bcrypt)
    add_executable(export_deepprint tools/deepprint/export_model.cpp)
    target_link_libraries(export_deepprint PRIVATE deepprint_onnx)
    set(research_ort "${FINGERPRINT_ONNXRUNTIME_ROOT}/runtimes/win-x64/native")
    add_library(deepprint_studies STATIC tools/deepprint/research_data.cpp
        tools/deepprint/cache.cpp tools/deepprint/roi_study.cpp tools/deepprint/preprocessing_study.cpp
        src/feature/deepprint_preprocessing.cpp src/feature/deepprint_alignment.cpp src/feature/template_manager.cpp
        src/matching/fingerprint_matcher.cpp)
    target_include_directories(deepprint_studies PUBLIC include src tools/deepprint)
    target_include_directories(deepprint_studies SYSTEM PRIVATE "${FINGERPRINT_ONNXRUNTIME_ROOT}/build/native/include")
    target_link_libraries(deepprint_studies PUBLIC deepprint_onnx fingerprint_tiff verification_metrics)
    if(MINGW)
        target_link_libraries(deepprint_studies PRIVATE "${research_ort}/onnxruntime.dll")
    else()
        target_link_libraries(deepprint_studies PRIVATE "${research_ort}/onnxruntime.lib")
    endif()
    add_executable(deepprint_research tools/deepprint/research_main.cpp)
    target_link_libraries(deepprint_research PRIVATE deepprint_studies)
    foreach(tool capture compare exhaustive map_model map_study legacy held metric_check compatibility fold_choices timing id_features foreground mask_swap skeleton_match)
        add_executable(noisy_${tool} EXCLUDE_FROM_ALL tools/noisy_kisa/${tool}.cpp)
        target_include_directories(noisy_${tool} PRIVATE tools/evaluation)
        target_compile_definitions(noisy_${tool} PRIVATE NOMINMAX)
        target_link_libraries(noisy_${tool} PRIVATE deepprint_studies fingerprint_augmentation)
        if(MINGW)
            target_link_options(noisy_${tool} PRIVATE -static)
        endif()
    endforeach()
    add_custom_command(TARGET deepprint_research POST_BUILD COMMAND ${CMAKE_COMMAND} -E copy_if_different
        "${research_ort}/onnxruntime.dll" "$<TARGET_FILE_DIR:deepprint_research>" VERBATIM)
    if(BUILD_TESTING)
        add_executable(test_research tests/test_research.cpp)
        target_link_libraries(test_research PRIVATE deepprint_studies)
        if(MINGW)
            target_link_options(test_research PRIVATE -static)
        endif()
        add_custom_command(TARGET test_research POST_BUILD COMMAND ${CMAKE_COMMAND} -E copy_if_different
            "${research_ort}/onnxruntime.dll" "$<TARGET_FILE_DIR:test_research>" VERBATIM)
        add_test(NAME research_metrics_and_onnx COMMAND test_research)
    endif()
    if(MINGW)
        target_link_options(export_deepprint PRIVATE -municode -static)
        target_link_options(deepprint_research PRIVATE -municode -static)
    endif()
    if(FINGERPRINT_TORCH_NATIVE_DIR)
        get_filename_component(FINGERPRINT_TORCH_NATIVE_DIR "${FINGERPRINT_TORCH_NATIVE_DIR}" ABSOLUTE BASE_DIR "${CMAKE_SOURCE_DIR}")
        set(torch_bridge "${FINGERPRINT_TORCH_NATIVE_DIR}/LibTorchSharp.dll")
        if(NOT EXISTS "${torch_bridge}" OR NOT EXISTS "${FINGERPRINT_TORCH_NATIVE_DIR}/torch_cpu.dll")
            message(FATAL_ERROR "FINGERPRINT_TORCH_NATIVE_DIR must contain the native training DLLs")
        endif()
        add_executable(deepprint_train tools/deepprint/train_main.cpp tools/deepprint/training.cpp
            tools/deepprint/tail_study.cpp tools/deepprint/legacy_study.cpp)
        target_link_libraries(deepprint_train PRIVATE deepprint_studies)
        if(MINGW)
            target_link_libraries(deepprint_train PRIVATE "${torch_bridge}")
            target_link_options(deepprint_train PRIVATE -municode -static)
        else()
            # NuGet ships the C ABI DLL without an MSVC import library.
            file(READ "${CMAKE_CURRENT_SOURCE_DIR}/tools/deepprint/torch_tensor.h" torch_header)
            string(REGEX MATCHALL "THS(Tensor|NN|Torch)_[A-Za-z0-9_]+" torch_symbols "${torch_header}")
            list(REMOVE_DUPLICATES torch_symbols)
            set(torch_def "LIBRARY LibTorchSharp.dll\nEXPORTS\n")
            foreach(symbol IN LISTS torch_symbols)
                string(APPEND torch_def "${symbol}\n")
            endforeach()
            file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/torch_bridge.def" "${torch_def}")
            add_custom_command(OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/torch_bridge.lib"
                COMMAND "${CMAKE_AR}" /nologo /machine:x64 "/def:${CMAKE_CURRENT_BINARY_DIR}/torch_bridge.def"
                    "/out:${CMAKE_CURRENT_BINARY_DIR}/torch_bridge.lib" VERBATIM)
            target_sources(deepprint_train PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/torch_bridge.lib")
            target_link_libraries(deepprint_train PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/torch_bridge.lib")
        endif()
        set(training_dlls "${research_ort}/onnxruntime.dll" "${torch_bridge}")
        foreach(runtime asmjit c10 fbgemm libiomp5md libiompstubs5md torch torch_cpu torch_global_deps uv)
            list(APPEND training_dlls "${FINGERPRINT_TORCH_NATIVE_DIR}/${runtime}.dll")
        endforeach()
        add_custom_command(TARGET deepprint_train POST_BUILD COMMAND ${CMAKE_COMMAND} -E copy_if_different
            ${training_dlls} "$<TARGET_FILE_DIR:deepprint_train>" VERBATIM)
        foreach(trainer fold_train id_train)
            set(target noisy_${trainer})
            add_executable(${target} EXCLUDE_FROM_ALL tools/noisy_kisa/${trainer}.cpp tools/deepprint/training.cpp)
            target_compile_definitions(${target} PRIVATE NOMINMAX)
            target_link_libraries(${target} PRIVATE deepprint_studies)
            if(MINGW)
                target_link_options(${target} PRIVATE -static)
                target_link_libraries(${target} PRIVATE "${torch_bridge}")
            else()
                target_sources(${target} PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/torch_bridge.lib")
                target_link_libraries(${target} PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/torch_bridge.lib")
            endif()
            add_custom_command(TARGET ${target} POST_BUILD COMMAND ${CMAKE_COMMAND} -E copy_if_different
                ${training_dlls} "$<TARGET_FILE_DIR:${target}>" VERBATIM)
        endforeach()
    endif()
endif()
if(BUILD_TESTING)
    # Upstream's evaluation_workflow tests its alternative app/evaluation modules.
    # This branch retains the original five-file UI rather than those modules.
    add_executable(test_noise tests/test_noise.cpp)
    target_link_libraries(test_noise PRIVATE gaussian_noise fingerprint_augmentation verification_metrics)
    if(MINGW)
        target_link_options(test_noise PRIVATE -static)
    endif()
    add_test(NAME noise_and_metrics COMMAND test_noise)

    if(FINGERPRINT_DEEPPRINT AND FINGERPRINT_DEEPPRINT_REFERENCE_DIR)
        add_executable(test_deepprint tests/test_deepprint.cpp
            src/feature/deepprint_preprocessing.cpp src/feature/template_manager.cpp)
        target_include_directories(test_deepprint PRIVATE src)
        if(FINGERPRINT_SENSOR_ADAPTER)
            target_include_directories(test_deepprint PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
            target_compile_definitions(test_deepprint PRIVATE FINGERPRINT_SENSOR_ADAPTER=1)
        endif()
        target_link_libraries(test_deepprint PRIVATE IndustryAlgorithm fingerprint_tiff)
        target_compile_definitions(test_deepprint PRIVATE
            FINGERPRINT_RELEASE_REFERENCE=$<STREQUAL:${FINGERPRINT_DEEPPRINT_MODEL},${release_model}>
            FINGERPRINT_SENSOR_FUSION=$<BOOL:${FINGERPRINT_SENSOR_FUSION}>
            FINGERPRINT_TEXTURE_WEIGHT=${FINGERPRINT_TEXTURE_WEIGHT}
            FINGERPRINT_FVC2004_ROI=$<BOOL:${FINGERPRINT_FVC2004_ROI}>)
        if(MINGW)
            target_link_options(test_deepprint PRIVATE -municode -static)
        endif()
        if(EXISTS "${FINGERPRINT_DEEPPRINT_REFERENCE_DIR}/1.raw")
            add_test(NAME deepprint_reference COMMAND test_deepprint "${FINGERPRINT_DEEPPRINT_REFERENCE_DIR}")
        else()
            add_test(NAME deepprint_reference COMMAND test_deepprint "${FINGERPRINT_DEEPPRINT_REFERENCE_DIR}" "${CMAKE_SOURCE_DIR}/data/fvc")
        endif()
    endif()
endif()
