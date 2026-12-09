#pragma once
#include "fingerprint_image.h"
#include <chrono>
#include <mutex>
#include <thread>

namespace demo {
struct EvaluationSnapshot {
    std::vector<Result> results;
    EvaluationTiming timing;
    std::wstring error;
    bool logWriteFailed = false;
    double elapsedMilliseconds = 0;
    size_t completed = 0;
};

// The owner calls start, snapshot and the destructor on the GUI thread.
// Workers publish by original pair index, independent of completion order.
class EvaluationSession {
public:
    EvaluationSession() = default;
    EvaluationSession(const EvaluationSession&) = delete;
    EvaluationSession& operator=(const EvaluationSession&) = delete;
    ~EvaluationSession();

    void start(Plan plan);
    void requestStop();
    bool running() const { return worker_.joinable(); }
    bool stopRequested() const { return cancel_.load(); }
    bool finished() const { return finished_.load(); }
    size_t completed() const { return completed_.load(); }
    EvaluationSnapshot snapshot();

private:
    void run(const Plan& plan);
    std::thread worker_;
    std::mutex mutex_;
    std::atomic<bool> cancel_{false}, finished_{false};
    std::atomic<size_t> completed_{0};
    std::chrono::steady_clock::time_point started_;
    EvaluationSnapshot state_;
};
} // namespace demo
