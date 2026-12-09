cmake_minimum_required(VERSION 3.16)
get_filename_component(root "${CMAKE_CURRENT_LIST_DIR}/.." ABSOLUTE)
if(NOT DEFINED OUTPUT)
    set(OUTPUT "${root}/build/course-submission")
endif()
get_filename_component(OUTPUT "${OUTPUT}" ABSOLUTE)
file(RELATIVE_PATH relative_output "${root}" "${OUTPUT}")
if(NOT IS_ABSOLUTE "${relative_output}" AND NOT relative_output MATCHES "^\\.\\./"
        AND NOT relative_output MATCHES "^build/[^/]+$")
    message(FATAL_ERROR "Export outside the repository or to a new direct child of build/")
endif()
if(EXISTS "${OUTPUT}")
    message(FATAL_ERROR "Choose a new source package directory with -DOUTPUT=...")
endif()

# Only the C++ application, published algorithm, evaluator and their actual inputs.
function(copy_item relative)
    get_filename_component(parent "${relative}" DIRECTORY)
    file(COPY "${root}/${relative}" DESTINATION "${OUTPUT}/${parent}")
endfunction()
foreach(item CMakeLists.txt CMakePresets.json .vscode/tasks.json .vscode/launch.json
        app/main.cpp app/comparison_window.cpp app/comparison_window.h
        app/fingerprint_image.cpp app/fingerprint_image.h app/fvc2026_logo.inc
        app/evaluation_session.cpp app/evaluation_session.h app/report_data.h
        app/evaluation_report.cpp app/html_report_writer.cpp app/rtf_report_writer.cpp app/report_charts.cpp
        app/fvc2026-submission.html app/fonts
        include/deepprint_resource.h include/image_format.h include/kisa_api.h
        src/api/kisa_api.cpp src/api/reflection_offset.h
        src/matching/fingerprint_matcher.cpp src/matching/fingerprint_matcher.h
        src/matching/sensor_matcher.cpp src/matching/sensor_matcher.h src/matching/minutiae_geometry.h
        src/feature/fvc2004_template.h src/feature/sensor_template.h
        src/feature/template_manager.cpp src/feature/template_manager.h
        src/feature/feature_extractor.h src/feature/fingerprint_features.h
        src/feature/deepprint_alignment.cpp src/feature/deepprint_alignment.h
        src/feature/deepprint_extractor.cpp src/feature/deepprint_model.rc.in
        src/feature/deepprint_preprocessing.cpp src/feature/deepprint_preprocessing.h
        src/feature/median3.h src/feature/ridge_coherence.h src/feature/directional_denoising.h
        src/feature/impulse_repair.h src/feature/skeleton_minutiae.h
        tools/build-release.ps1 tools/deepprint/prepare-release-model.ps1
        tools/common/sha256.h tools/fvc/fvc_dataset.cpp tools/fvc/fvc_dataset.h
        tools/fvc/tiff_image.cpp tools/fvc/tiff_image.h
        tools/noise/main.cpp tools/noise/gaussian_noise.cpp tools/noise/gaussian_noise.h
        tools/noise/image_transform.cpp tools/noise/image_transform.h tools/noise/official_noise.h
        tools/evaluation/full_fvc.cpp
        tools/evaluation/kisa_library.h tools/evaluation/noise_evaluation.cpp
        tools/evaluation/verification_metrics.h tools/evaluation/verification_metrics.cpp
        tests/test_deepprint.cpp tests/test_noise.cpp tests/test_evaluation_session.cpp tests/fixtures/full-fvc
        tests/fixtures/deepprint/1.input.f32 tests/fixtures/deepprint/2.bilateral12.input.f32
        tests/fixtures/deepprint/3.roi20.input.f32 tests/fixtures/deepprint/ft-ordinary-gate
        data/fvc models/release/deepprint_ft_ordinary_gate.onnx
        models/release/ft-ordinary-gate-projections.f32 models/release/fvc-benchmark-adapters-lr150.h
        build/dependencies/onnxruntime/build/native/include
        build/dependencies/onnxruntime/runtimes/win-x64/native/onnxruntime.dll)
    copy_item("${item}")
endforeach()
file(GLOB notices "${root}/build/dependencies/onnxruntime/*LICENSE*" "${root}/build/dependencies/onnxruntime/*Notice*")
foreach(notice IN LISTS notices)
    file(COPY "${notice}" DESTINATION "${OUTPUT}/build/dependencies/onnxruntime")
endforeach()
configure_file("${root}/docs/course.md" "${OUTPUT}/README.md" COPYONLY)
message(STATUS "C++ course source package: ${OUTPUT}")
