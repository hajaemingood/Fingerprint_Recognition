#include "report_data.h"
#include <algorithm>
#include <cmath>
#include <sstream>

namespace demo::report {
namespace {
std::string rtfText(const std::wstring& value)
{
    std::ostringstream out;
    for (wchar_t c : value)
    {
        if (c == L'\\' || c == L'{' || c == L'}') out << '\\' << static_cast<char>(c);
        else if (c == L'\n') out << "\\line ";
        else if (c == L'\r' || c == L'\t') out << ' ';
        else if (c >= 32 && c < 127) out << static_cast<char>(c);
        else out << "\\u" << static_cast<short>(c) << '?';
    }
    return out.str();
}

class RtfDocument {
public:
    std::ostringstream rtf;
    bool hasMissing = false;
    void observe(const std::wstring& value) {
        hasMissing |= value.find(L"—") != std::wstring::npos;
    }
    void line(const std::wstring& value, bool heading = false) {
        observe(value);
        rtf << "\\pard\\ql\\cf1\\sa180" << (heading ? "\\sb780\\keepn\\f1\\b0\\fs24 " : "\\f0\\b0\\fs20 ")
            << rtfText(value) << "\\f0\\b0\\fs20\\par\n";
    }
    void cells(const std::vector<std::wstring>& cells, const std::vector<int>& widths,
               bool header = false, int numericColumn = -1) {
        rtf << "\\trowd\\trgaph100\\trleft0\\trkeep" << (header ? "\\trhdr" : "");
        int edge = 0;
        for (size_t column = 0; column < widths.size(); ++column)
        {
            edge += widths[column];
            rtf << "\\clvertalc" << (header ? "\\clcbpat2" : "")
                << (column ? "\\clbrdrl\\brdrs\\brdrw4\\brdrcf3" : "")
                << "\\clbrdrb\\brdrs\\brdrw4\\brdrcf3\\cellx" << edge;
        }
        rtf << '\n';
        for (size_t i = 0; i < cells.size(); ++i)
        {
            const bool numeric = static_cast<int>(i) == numericColumn ||
                (cells.size() == 9 && (i == 0 || i == 4 || i == 6 || i == 7));
            rtf << "\\pard\\intbl\\cf1" << (numeric ? "\\qr" : "\\ql")
                << (header || numeric ? "\\f1\\b0" : "\\f0\\b0") << (cells.size() == 9 ? "\\fs18 " : "\\fs20 ")
                << rtfText(cells[i]) << "\\b0\\cell ";
        }
        rtf << "\\row\\pard\\ql\\fs20\\b0\\sa100\n";
    }
    void recognition(const ReportData& data, std::string recognitionPicture) {
        const auto& stats = data.stats;
        const auto& metrics = data.metrics;
        const double threshold = data.threshold;
        const std::string oldSize = "\\picwgoal5400\\pichgoal4050";
        const auto sizeAt = recognitionPicture.find(oldSize);
        if (sizeAt != std::string::npos)
            recognitionPicture.replace(sizeAt, oldSize.size(), "\\picwgoal6300\\pichgoal4725");
        std::ostringstream layout;
        layout << "\\trowd\\trgaph140\\trleft0\\clvertalc\\cellx7000\\clvertalc\\cellx10000\n"
               << "\\pard\\intbl " << recognitionPicture << "\\cell\n\\pard\\intbl\\cf1 ";
        for (size_t i = 0; i < 6; ++i)
        {
            if (!data.metricAllowed(i)) continue;
            observe(metrics[i].value);
            if ((i == 2 || i == 3) && !stats.impostor) observe(pct(NAN));
            layout << "\\fs18\\b0 " << i + 1 << " . " << rtfText(reportTerm(metrics[i].title))
                   << "\\line\\fs21 " << rtfText(metrics[i].value)
                   << "\\b0\\fs20\\par\\pard\\intbl\\sa140 ";
        }
        if (data.metricAllowed(23)) layout << "\\fs19 " << rtfText(L"FMR (t = "+fmt(threshold)+L"에서) " + pct(stats.fmr)) << "\\par\\pard\\intbl ";
        if (data.metricAllowed(24)) layout << "\\fs19 " << rtfText(L"FNMR (t = "+fmt(threshold)+L"에서) " + pct(stats.fnmr)) << "\\par\\pard\\intbl ";
        layout << "\\cell\\row\\pard\\par\n";
        if (data.metricAllowed(23)) observe(pct(stats.fmr));
        if (data.metricAllowed(24)) observe(pct(stats.fnmr));
        if (data.metricAllowed(23) || data.metricAllowed(24)) observe(fmt(threshold));
        rtf << layout.str();
    }
    void table(const Table& table) {
        if (table.metrics) cells({L"지표", L"측정값"}, {6500, 3500}, true);
        for (const auto& row : table.rows) {
            observe(row.title);
            observe(row.value);
            if (table.metrics) cells({row.title, row.value}, {6500, 3500}, false, 1);
            else cells({row.title, row.value}, {3000, 7000});
        }
    }
    void errors(const ReportData& data, const ErrorList& list) {
        line(list.title + L" · " + std::to_wstring(list.indices.size()) + L"쌍", true);
        cells({L"등록",L"비교",L"점수",L"점수 − t",L"오류 내용"},{1800,1800,1000,1200,4200},true);
        for (size_t index : list.indices) {
            auto row = data.error(index);
            std::vector<std::wstring> values{row.registration, row.attempt, row.score, row.margin,
                                             row.relation + L" · " + row.label + L"\n" + row.detail};
            for (const auto& value : values) observe(value);
            cells(values, {1800,1800,1000,1200,4200}, false, 2);
        }
    }
    void comparisons(const ReportData& data) {
        cells({L"#", L"등록", L"비교", L"관계", L"점수", L"상태", L"ms", L"작업", L"상세"},
                  {400, 1000, 1000, 900, 800, 1800, 900, 600, 2600}, true);
        for (size_t i = 0; i < data.results.size(); ++i) {
            const auto row = data.comparison(i);
            std::vector<std::wstring> values{
                std::to_wstring(i + 1), row.registration, row.attempt, row.relation, row.score, row.status,
                row.latency, row.result.worker ? std::to_wstring(row.result.worker) : L"—", row.result.detail};
            // An unassigned worker is displayed differently in the two layouts. It is not a missing measurement.
            for (size_t j = 0; j < values.size(); ++j) if (j != 7) observe(values[j]);
            cells(values, {400,1000,1000,900,800,1800,900,600,2600}, false, 4);
        }
    }
    void gallery(const ReportData& data, const std::array<Chart, 3>& charts) {
        line(L"점수 분포는 두 집단의 분리 정도를, DET 곡선은 두 오류율의 관계를 나타낸다.");
        for (int chart = 0; chart < 3; ++chart) {
            if (chart == 1 && data.recognitionVisible) continue;
            line(graphTitles[chart], true);
            rtf << charts[chart].picture << "\\par\n";
            line(chartCaption(chart));
            observe(charts[chart].svg);
            if (chart == 0) { observe(fmt(data.stats.genuineMean)); observe(fmt(data.stats.impostorMean)); }
        }
        line(L"그래프 PDF: evaluation-graphs.pdf · 3페이지");
    }
};
} // namespace

std::string RtfReportWriter::write(const ReportData& data) const {
    RtfDocument doc;
    auto& rtf = doc.rtf;
    const auto charts = renderCharts(data, true);
    rtf << "{\\rtf1\\ansi\\uc1\\deff0{\\fonttbl{\\f0 NanumSquare Neo Regular;}{\\f1 NanumSquare Neo ExtraBold;}}"
           "{\\colortbl;\\red30\\green58\\blue95;\\red230\\green237\\blue245;"
           "\\red226\\green232\\blue240;\\red100\\green116\\blue139;}"
           "\\paperw11906\\paperh16838\\margl900\\margr900\\margt900\\margb900\\f0\\fs20\n";
    doc.line(L"지문 인식 평가 보고서", true);
    doc.line(L"지문 인식 평가 보고서", true);
    rtf << "\\pard\\ql\\cf1\\b\\fs24 " << rtfText(L"목차") << "\\b0\\fs20\\par\n";
    for (size_t i = 0; i < data.sections.size(); ++i)
        rtf << "\\pard\\ql " << i + 1 << ". " << rtfText(data.sections[i].title) << "\\par\n";
    size_t number = 0;
    for (const auto& section : data.sections) {
        doc.line(std::to_wstring(++number) + L". " + section.title, true);
        for (const auto& block : section.blocks) {
            if (auto text = std::get_if<std::wstring>(&block)) doc.line(*text);
            else if (auto table = std::get_if<Table>(&block)) doc.table(*table);
            else if (auto list = std::get_if<ErrorList>(&block)) doc.errors(data, *list);
            else if (std::holds_alternative<Comparisons>(block)) doc.comparisons(data);
            else if (std::holds_alternative<Recognition>(block)) doc.recognition(data, charts[1].picture);
            else doc.gallery(data, charts);
        }
    }
    if (doc.hasMissing) doc.line(L"측정값이 없는 항목은 —로 표시하였다.");
    rtf << '}';
    return rtf.str();
}
} // namespace demo::report
