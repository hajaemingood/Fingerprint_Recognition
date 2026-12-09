cmake_minimum_required(VERSION 3.16)
project(IndustryAlgorithm LANGUAGES CXX)
set_property(DIRECTORY PROPERTY VS_STARTUP_PROJECT fingerprint_compare)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(MSVC)
    add_compile_options($<$<COMPILE_LANGUAGE:CXX>:/utf-8> $<$<COMPILE_LANGUAGE:CXX>:/DNOMINMAX>)
endif()

option(FINGERPRINT_BUILD_RESEARCH "Build native DeepPrint research tools" OFF)
if(FINGERPRINT_BUILD_RESEARCH)
    set(build_algorithm_by_default OFF) # Allows bootstrapping the ONNX exporter.
else()
    set(build_algorithm_by_default ON)
endif()
option(FINGERPRINT_DEEPPRINT "Build the DeepPrint KISA DLL alongside the evaluation tools" ${build_algorithm_by_default})
set(release_model "${CMAKE_SOURCE_DIR}/models/release/deepprint_ft_ordinary_gate.onnx")
set(FINGERPRINT_DEEPPRINT_MODEL "${release_model}" CACHE FILEPATH "Exported DeepPrint ONNX model")
get_filename_component(FINGERPRINT_DEEPPRINT_MODEL "${FINGERPRINT_DEEPPRINT_MODEL}" ABSOLUTE BASE_DIR "${CMAKE_SOURCE_DIR}")
option(FINGERPRINT_BUILD_GUI "Build the Windows KISA evaluation application" ON)
if(FINGERPRINT_BUILD_RESEARCH)
    include(cmake/ResearchOptions.cmake)
    set(kisa_api_source tools/deepprint/trial_kisa_api.cpp)
else()
    # The deployed 10-ID configuration. Trial cache entries do not alter a release.
    set(kisa_api_source src/api/kisa_api.cpp src/matching/sensor_matcher.cpp)
    set(FINGERPRINT_DEEPPRINT_MODEL "${release_model}")
    set(FINGERPRINT_FVC2004_ROI ON)
    set(FINGERPRINT_SENSOR_FUSION ON)
    set(FINGERPRINT_TEXTURE_WEIGHT 0.22)
    set(FINGERPRINT_SENSOR_ADAPTER "${CMAKE_SOURCE_DIR}/models/release/fvc-benchmark-adapters-lr150.h")
    set(FINGERPRINT_FUSION_SETTINGS "")
    set(kisa_definitions
        FINGERPRINT_FVC2004_ROI=1 FINGERPRINT_EXPERIMENT_CENTER=1
        FINGERPRINT_MEDIAN=1 FINGERPRINT_ADAPTIVE_MEDIAN=1 FINGERPRINT_DIRECTIONAL_DENOISING=1
        FINGERPRINT_ADAPTIVE_MEDIAN_CUTOFF=21.09145 FINGERPRINT_RIDGE_GATE=1
        FINGERPRINT_RIDGE_COHERENCE_THRESHOLD=0.18 FINGERPRINT_SENSOR_FUSION=1
        FINGERPRINT_TEXTURE_WEIGHT=${FINGERPRINT_TEXTURE_WEIGHT})
endif()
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
        ${kisa_api_source}
        src/feature/deepprint_extractor.cpp
        src/feature/deepprint_alignment.cpp
        src/feature/deepprint_preprocessing.cpp
        src/matching/fingerprint_matcher.cpp
        src/feature/template_manager.cpp
    )
    target_include_directories(IndustryAlgorithm PUBLIC
        "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>" PRIVATE src)
    if(FINGERPRINT_BUILD_RESEARCH)
        set(FINGERPRINT_FUSION_SETTINGS "" CACHE FILEPATH "Optional sensor-specific texture weights and template-quality rules")
    endif()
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
    target_compile_definitions(IndustryAlgorithm PRIVATE ${kisa_definitions})
    set_target_properties(IndustryAlgorithm PROPERTIES PREFIX "")
    if(MINGW)
        target_link_options(IndustryAlgorithm PRIVATE -static -static-libstdc++ -Wl,--no-insert-timestamp)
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
    add_library(evaluation_session STATIC app/evaluation_session.cpp app/fingerprint_image.cpp)
    target_include_directories(evaluation_session PUBLIC app PRIVATE include)
    target_compile_definitions(evaluation_session PRIVATE FINGERPRINT_DYNAMIC_BACKEND)
    target_link_libraries(evaluation_session PUBLIC ole32 windowscodecs uuid gdi32)
    add_executable(fingerprint_compare WIN32
        app/main.cpp app/comparison_window.cpp
        app/evaluation_report.cpp app/html_report_writer.cpp app/rtf_report_writer.cpp app/report_charts.cpp)
    target_include_directories(fingerprint_compare PRIVATE include)
    target_compile_definitions(fingerprint_compare PRIVATE FINGERPRINT_DYNAMIC_BACKEND)
    target_link_libraries(fingerprint_compare PRIVATE evaluation_session comdlg32)
    if(FINGERPRINT_DEEPPRINT)
        add_dependencies(fingerprint_compare IndustryAlgorithm)
    endif()
    if(MSVC)
        target_compile_options(evaluation_session PRIVATE /utf-8)
        target_compile_options(fingerprint_compare PRIVATE /utf-8)
    elseif(MINGW)
        target_link_options(fingerprint_compare PRIVATE -municode -static -static-libstdc++)
    endif()
    install(TARGETS fingerprint_compare RUNTIME DESTINATION .)
    install(FILES app/fvc2026-submission.html DESTINATION .)
    install(DIRECTORY app/fonts DESTINATION .)
endif()

add_executable(augment_fvc tools/noise/main.cpp)
target_link_libraries(augment_fvc PRIVATE fingerprint_augmentation gaussian_noise)
add_executable(evaluate_noise tools/evaluation/noise_evaluation.cpp)
target_include_directories(evaluate_noise PRIVATE include)
target_link_libraries(evaluate_noise PRIVATE fingerprint_tiff verification_metrics)
add_executable(verify_fvc tools/evaluation/full_fvc.cpp)
target_include_directories(verify_fvc PRIVATE include)
target_link_libraries(verify_fvc PRIVATE fingerprint_tiff verification_metrics gaussian_noise bcrypt)
install(TARGETS verify_fvc RUNTIME DESTINATION . COMPONENT Evaluation)

if(MINGW)
    target_link_options(augment_fvc PRIVATE -municode -static)
    target_link_options(evaluate_noise PRIVATE -municode -static)
    target_link_options(verify_fvc PRIVATE -municode -static)
endif()

include(CTest)
if(FINGERPRINT_BUILD_RESEARCH)
    include(cmake/ResearchTargets.cmake)
endif()
if(BUILD_TESTING)
    if(FINGERPRINT_BUILD_GUI AND FINGERPRINT_DEEPPRINT AND EXISTS "${CMAKE_SOURCE_DIR}/data/fvc/FVC2004_DB1_B/101_1.tif")
        add_executable(test_evaluation_session tests/test_evaluation_session.cpp)
        target_link_libraries(test_evaluation_session PRIVATE evaluation_session)
        if(MINGW)
            target_link_options(test_evaluation_session PRIVATE -municode -static)
        endif()
        add_test(NAME gui_evaluation_session COMMAND test_evaluation_session
            "$<TARGET_FILE:IndustryAlgorithm>" "${CMAKE_SOURCE_DIR}/data/fvc/FVC2004_DB1_B")
    endif()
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
            FINGERPRINT_RELEASE_ENVELOPE=$<NOT:$<BOOL:${FINGERPRINT_BUILD_RESEARCH}>>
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
