#include "evaluation_session.h"
#include <windows.h>
#include <stdexcept>
#include <utility>

namespace demo {
EvaluationSession::~EvaluationSession() {
    requestStop();
    if (worker_.joinable()) worker_.join();
}
void EvaluationSession::requestStop() {
    if (running()) cancel_ = true;
}
void EvaluationSession::start(Plan plan) {
    if (running()) throw std::logic_error("An evaluation is already active");
    state_ = {};
    state_.results.resize(plan.pairs.size());
    cancel_ = false;
    finished_ = false;
    completed_ = 0;
    started_ = std::chrono::steady_clock::now();
    worker_ = std::thread([this, plan = std::move(plan)] { run(plan); });
}
void EvaluationSession::run(const Plan& plan) {
    EvaluationTiming timing;
    bool logWriteFailed = false;
    std::wstring error;
    try {
        timing = evaluate(plan, cancel_, [&](size_t row, const Result& result) {
            std::lock_guard<std::mutex> guard(mutex_);
            state_.results.at(row) = result;
            if (result.status != Status::Aborted && result.status != Status::Cancelled) ++completed_;
        }, [&](size_t row, int slot) {
            std::lock_guard<std::mutex> guard(mutex_);
            auto& result = state_.results.at(row);
            result.status = Status::Running;
            result.worker = slot;
        });
        // evaluate has returned; only read-only snapshots can overlap this log export.
        try { saveEvaluationLog(plan, state_.results, timing); }
        catch (...) {
            ++timing.logWriteErrors;
            logWriteFailed = true;
        }
    } catch (const std::exception& ex) {
        const auto size = MultiByteToWideChar(CP_UTF8, 0, ex.what(), -1, nullptr, 0);
        if (size > 0) {
            error.resize(size);
            MultiByteToWideChar(CP_UTF8, 0, ex.what(), -1, error.data(), size);
            error.pop_back();
        } else error = L"평가 실행 오류";
    } catch (...) {
        error = L"평가 실행 오류";
    }
    std::lock_guard<std::mutex> guard(mutex_);
    state_.timing = timing;
    state_.logWriteFailed = logWriteFailed;
    state_.error = std::move(error);
    state_.elapsedMilliseconds = timing.totalMilliseconds > 0 ? timing.totalMilliseconds :
        std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - started_).count();
    for (auto& result : state_.results) {
        if (result.status != Status::Pending && result.status != Status::Running) continue;
        if (cancel_) result.status = Status::Cancelled;
        else if (!state_.error.empty()) {
            result.status = Status::ImageError;
            result.detail = state_.error;
        }
    }
    finished_ = true;
}
EvaluationSnapshot EvaluationSession::snapshot() {
    // Join outside the lock; a final snapshot contains every published row.
    if (finished_ && running()) worker_.join();
    std::lock_guard<std::mutex> guard(mutex_);
    auto snapshot = state_;
    snapshot.completed = completed_;
    if (running() && !finished_)
        snapshot.elapsedMilliseconds = std::chrono::duration<double, std::milli>(
            std::chrono::steady_clock::now() - started_).count();
    return snapshot;
}
} // namespace demo
