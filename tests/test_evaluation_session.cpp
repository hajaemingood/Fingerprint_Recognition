#include "evaluation_session.h"
#include <windows.h>
#include <algorithm>
#include <iostream>
#include <stdexcept>

namespace {
using namespace demo;

void require(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

EvaluationSnapshot waitForCompletion(EvaluationSession& session) {
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::minutes(2);
    while (!session.finished()) {
        require(std::chrono::steady_clock::now() < deadline, "Session timeout");
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
    auto snapshot = session.snapshot();
    require(!session.running(), "Completed worker still needs to be joined");
    return snapshot;
}

struct TestDirectory {
    fs::path path = fs::temp_directory_path() / (L"FvcSessionTest-" + std::to_wstring(GetCurrentProcessId()) +
                                                  L"-" + std::to_wstring(GetTickCount64()));
    TestDirectory() { require(fs::create_directory(path), "Test directory already exists"); }
    ~TestDirectory() { std::error_code ignored; fs::remove_all(path, ignored); }
};

void runTest(const fs::path& dll, const fs::path& db) {
    TestDirectory directory;
    Plan plan;
    plan.settings.algorithm = fs::absolute(dll);
    plan.settings.database = fs::absolute(db);
    plan.settings.algorithmOutput = directory.path / L"templates";
    plan.settings.logFolder = directory.path / L"logs";
    plan.images = {{db / L"101_1.tif", 101, 1}, {db / L"101_2.tif", 101, 2}, {db / L"102_1.tif", 102, 1}};
    plan.pairs = {{0, 1, true}, {0, 2, false}};
    plan.fingers = 2;
    plan.registrations = 1;

    // The existing synchronous evaluator supplies the expected score for each original row.
    std::atomic<bool> cancel{false};
    std::vector<Result> reference(plan.pairs.size());
    plan.settings.parallelism = 1;
    evaluate(plan, cancel, [&](size_t index, const Result& result) { reference.at(index) = result; });
    for (const auto& row : reference) require(row.status == Status::Success, "Reference comparison failed");

    EvaluationSession session;
    session.start(plan);
    bool duplicateRejected = false;
    try { session.start(plan); }
    catch (const std::logic_error&) { duplicateRejected = true; }
    require(duplicateRejected, "Concurrent start was accepted");
    session.requestStop();
    auto stopped = waitForCompletion(session);
    require(session.stopRequested() && stopped.completed < plan.pairs.size(), "Stop did not interrupt evaluation");
    require(std::any_of(stopped.results.begin(), stopped.results.end(), [](const Result& row) {
        return row.status == Status::Cancelled;
    }), "Missing cancelled row");

    for (int workers : {1, 2}) {
        plan.settings.parallelism = workers;
        session.start(plan);
        auto run = waitForCompletion(session);
        require(run.error.empty() && !session.stopRequested() && !run.logWriteFailed, "Restart failed");
        require(run.completed == reference.size() && run.results.size() == reference.size(), "Incomplete run");
        for (size_t i = 0; i < reference.size(); ++i)
            require(run.results[i].status == reference[i].status && run.results[i].score == reference[i].score,
                    "Comparison status, score or pair order changed");
        std::cout << workers << " worker(s), scores " << run.results[0].score << ", " << run.results[1].score << '\n';
    }

    plan.settings.algorithm = directory.path / L"missing.dll";
    session.start(plan);
    auto failed = waitForCompletion(session);
    require(failed.timing.environmentErrorCount == 1 && failed.timing.abortedPairs == plan.pairs.size()
            && failed.completed == 0, "Missing DLL was accepted");
    for (const auto& row : failed.results)
        require(row.status == Status::Aborted && !row.detail.empty(), "Missing failure detail");
}
} // namespace

int wmain(int argc, wchar_t** argv) {
    if (argc != 3) return 2;
    if (FAILED(CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED))) return 1;
    int status = 0;
    try {
        if (std::wstring(argv[1]) == L"--fingerprint-worker") status = demo::runEvaluationWorker(argv[2]);
        else runTest(argv[1], std::filesystem::absolute(argv[2]));
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        status = 1;
    }
    CoUninitialize();
    return status;
}
