#pragma once
#include "fingerprint_image.h"
#include <array>
#include <variant>

namespace demo::report {
struct TableRow {
    std::wstring title, value;
    bool numeric = false, warning = false;
};
struct Table {
    bool metrics;
    std::vector<TableRow> rows;
};
struct Recognition {};
struct ChartGallery {};
struct ErrorList {
    std::wstring title;
    std::vector<size_t> indices;
};
struct Comparisons {
    bool showWorker, showDetail;
};
using Block = std::variant<std::wstring, Table, Recognition, ChartGallery, ErrorList, Comparisons>;
struct Section {
    std::wstring title;
    std::vector<Block> blocks;
};
struct ErrorRow {
    std::wstring registration, attempt, score, margin, relation, label, detail;
};
struct ComparisonRow {
    std::wstring registration, attempt, relation, score, status, latency;
    const Result& result;
    bool warning;
};

// Borrows immutable evaluation inputs for the duration of a synchronous export.
struct ReportData {
    const Plan& plan;
    const std::vector<Result>& results;
    const ReportOptions& options;
    double threshold;
    Statistics stats;
    std::vector<EvaluationMetric> metrics;
    std::vector<Section> sections;
    bool recognitionVisible;
    ReportData(const Plan&, const std::vector<Result>&, const EvaluationTiming&,
               double threshold, double elapsedMilliseconds, bool interrupted, const ReportOptions&);
    bool metricAllowed(size_t index) const;
    ComparisonRow comparison(size_t index) const;
    ErrorRow error(size_t index) const;
};

struct Chart {
    std::wstring svg;
    std::string picture;
};
inline constexpr std::array<const wchar_t*, 3> graphTitles{
    L"점수 분포", L"FMR(t) / FNMR(t)", L"DET · FMR / FNMR (로그축)"};
const wchar_t* chartCaption(int chart);
std::array<Chart, 3> renderCharts(const ReportData&, bool metafiles);
std::string evaluationGraphsPdf(const Statistics&, const ReportOptions&);
std::wstring fmt(double value, int digits = 3);
std::wstring pct(double value);
std::wstring escape(const std::wstring& text);
std::wstring reportTerm(std::wstring text);

class ReportWriter {
public:
    virtual ~ReportWriter() = default;
    virtual std::string write(const ReportData& data) const = 0;
};
class HtmlReportWriter final : public ReportWriter {
public:
    std::string write(const ReportData& data) const override;
};
class RtfReportWriter final : public ReportWriter {
public:
    std::string write(const ReportData& data) const override;
};
} // namespace demo::report
