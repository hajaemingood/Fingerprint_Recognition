#pragma once

#include <string>
#include <vector>
#include <atomic>
#include <filesystem>
#include <functional>
#include <limits>
#include <cstdint>

struct FingerprintImage
{
    // Shared image-format ID; pixels are top-down, tightly packed 8-bit grayscale.
    int type = 0;
    std::vector<unsigned char> pixels;
};

// The caller initializes COM on the current thread.
// Success replaces image; failure leaves it unchanged and supplies an error.
bool loadFingerprintImage(const wchar_t *path, FingerprintImage &image, std::wstring &error);

// Demo data flow: DB images -> rule-generated pairs -> DLL scores -> graph data.
// The app treats DLL templates as opaque bytes. Algorithm code stays in src/.
namespace demo
{
namespace fs = std::filesystem;

// Resolve optional app fonts relative to the executable, independently of the working directory.
fs::path findFontAsset(const wchar_t *fileName);
enum class RegistrationRule
{
    First,
    Random,
    Impression,
    All
};
enum class ComparisonRule
{
    All,
    First,
    Random,
    Impression
};
struct Settings
{
    fs::path database;
    fs::path algorithmOutput, logFolder, reportFolder;
    fs::path algorithm; // Explicitly selected KISA DLL; templates remain opaque.
    RegistrationRule registration = RegistrationRule::Random;
    ComparisonRule genuine = ComparisonRule::Random;
    ComparisonRule impostor = ComparisonRule::Random;
    int registrationIndex = 1, genuineIndex = 2, impostorIndex = 1;
    int randomCount = 3;
    unsigned seed = 2026;
    int parallelism = 2;
    bool reuseFeatures = false;
};
struct ImageFile
{
    fs::path path;
    int finger = 0, impression = 0;
};
struct Pair
{
    size_t registration = 0, attempt = 0;
    bool genuine = false;
};
struct Plan
{
    Settings settings;
    std::vector<ImageFile> images;
    std::vector<Pair> pairs;
    size_t fingers = 0, registrations = 0;
    // Nonempty for an exact list imported from CSV; only these rows are evaluated.
    fs::path sourceFile;
    bool singlePair = false;
    bool errorSubset = false; // Intentional replay of earlier errors, not a representative DB sample.
};
enum class Status
{
    Pending,
    Success,
    EnrollmentError,
    AttemptError,
    CompareError,
    ImageError,
    Cancelled,
    Running,
    Timeout,
    Crash,
    OutputError,
    Aborted
};
struct Result
{
    Status status = Status::Pending;
    double score = 0, milliseconds = 0;
    double featureMilliseconds = std::numeric_limits<double>::quiet_NaN();
    double matchMilliseconds = std::numeric_limits<double>::quiet_NaN();
    bool featureCalled = false, cacheHit = false;
    int worker = 0;
    size_t completionOrder = 0;
    std::wstring detail;
};
enum class EvaluationIssue { None, FalseMatch, FalseNonMatch, ProcessingFailure };
EvaluationIssue evaluationIssue(const Pair &pair, const Result &result, double threshold);
const wchar_t *issueLabel(EvaluationIssue issue);
Plan subsetPlan(const Plan &source, const std::vector<size_t> &rows);
struct Statistics
{
    size_t genuine = 0, impostor = 0, genuineOk = 0, impostorOk = 0, completed = 0, failed = 0;
    double genuineMean = std::numeric_limits<double>::quiet_NaN();
    double impostorMean = std::numeric_limits<double>::quiet_NaN();
    double fmr = std::numeric_limits<double>::quiet_NaN(), fnmr = fmr;
    double eer = std::numeric_limits<double>::quiet_NaN();
    double eerWithoutFailures = eer, fmr100 = eer, fmr1000 = eer, zeroFmr = eer, zeroFnmr = eer;
    size_t genuineRejected = 0, impostorRejected = 0;
    size_t genuineAttempted = 0, impostorAttempted = 0;
    double matchMean = eer, genuineMatchMean = eer, impostorMatchMean = eer;
    std::vector<double> genuineScores, impostorScores;
    // threshold, FMR, FNMR; nonfinite values denote a missing comparison class.
    struct Point
    {
        double threshold = std::numeric_limits<double>::quiet_NaN();
        double fmr = threshold, fnmr = threshold;
    };
    Point eerPoint, eerWithoutFailuresPoint, fmr100Point, fmr1000Point, zeroFmrPoint, zeroFnmrPoint;
    bool provisional = true;
    std::vector<Point> curve;
};
std::wstring recognitionBackendLabel(const fs::path &algorithm);
void validateAlgorithm(const fs::path &algorithm);
Plan buildPlan(const Settings &settings);
Plan buildPairPlan(const Settings &settings, const fs::path &registration, const fs::path &attempt);
void savePlan(const Plan &plan, const fs::path &file);
Plan loadPlan(const fs::path &file, const Settings &fallback);
// Results keep their original row indices even when parallel jobs finish out of order.
// onResult is serialized, so clients do not need to make the callback itself reentrant.
struct EvaluationTiming
{
    double totalMilliseconds = 0, preparationMilliseconds = 0, matchingMilliseconds = 0;
    size_t registrationsProcessed = 0, registrationsRejected = 0, enrollmentCalls = 0;
    double enrollmentMilliseconds = 0;
    size_t enrollmentTemplates = 0, templateBytes = 0, maxTemplateBytes = 0;
    size_t attemptCalls = 0, compareCalls = 0, cacheHits = 0;
    double attemptMilliseconds = 0, compareMilliseconds = 0;
    size_t enrollmentWorkingSet = 0, matchingWorkingSet = 0;
    size_t timeoutCount = 0, crashCount = 0, invalidOutputCount = 0, environmentErrorCount = 0;
    size_t abortedPairs = 0;
    size_t enrollmentFailures = 0, enrollmentTimeouts = 0, enrollmentCrashes = 0;
    size_t enrollmentOutputErrors = 0, enrollmentImageErrors = 0, logWriteErrors = 0;
};
// The GUI launches this same executable in a hidden worker mode; DLL code stays out of the UI process.
int runEvaluationWorker(const fs::path &directory);
constexpr unsigned algorithmCallTimeoutSeconds = 120;
struct EvaluationMetric
{
    std::wstring group, title, value, note;
};
std::vector<EvaluationMetric> evaluationMetrics(const Statistics &statistics,
                                                const EvaluationTiming &timing);
enum class ReportEer { Both, AllComparisons, SuccessfulOnly };
struct ReportOptions
{
    bool experiment = true;
    bool recognition = true;
    bool failures = true;
    bool processing = true;
    bool resources = true;
    bool charts = true;
    bool comparisons = true;
    bool errorPairs = true;
    std::vector<size_t> replaySelection;
    fs::path replayFile;
    ReportEer eer = ReportEer::Both;
    std::uint64_t metricMask = ~std::uint64_t{0};
    bool includes(size_t index) const { return index < 64 && (metricMask & (std::uint64_t{1} << index)); }
};
void saveEvaluationLog(const Plan &plan, const std::vector<Result> &results, const EvaluationTiming &timing);
void saveEvaluationReport(const Plan &plan, const std::vector<Result> &results,
                          const EvaluationTiming &timing, double threshold,
                          double elapsedMilliseconds, bool interrupted, const fs::path &file,
                          const ReportOptions &options = {});
EvaluationTiming evaluate(const Plan &plan, std::atomic<bool> &cancel,
                          const std::function<void(size_t, const Result &)> &onResult,
                          const std::function<void(size_t, int)> &onStarted = {});
Statistics summarize(const Plan &plan, const std::vector<Result> &results, double threshold);
} // namespace demo
