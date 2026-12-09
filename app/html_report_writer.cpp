#include "report_data.h"
#include <windows.h>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <sstream>

namespace demo::report {
std::wstring escape(const std::wstring& value)
{
    std::wstring out;
    for (wchar_t c : value)
    {
        switch (c)
        {
        case L'&':
            out += L"&amp;";
            break;
        case L'<':
            out += L"&lt;";
            break;
        case L'>':
            out += L"&gt;";
            break;
        case L'\"':
            out += L"&quot;";
            break;
        case L'\'':
            out += L"&#39;";
            break;
        default:
            out += c;
        }
    }
    return out;
}
namespace {
std::string utf8(const std::wstring& wide)
{
    const int size = static_cast<int>(wide.size());
    const int bytes = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, wide.data(), size,
                                          nullptr, 0, nullptr, nullptr);
    if (!bytes)
        throw std::runtime_error("보고서 인코딩에 실패했습니다.");
    std::string result(bytes, '\0');
    WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, wide.data(), size, result.data(), bytes,
                        nullptr, nullptr);
    return result;
}

void embedFonts(std::wstring& htmlDocument) {
    // Webfonts are embedded as data URLs so the HTML remains a portable single file.
    auto readFontAsset=[](const wchar_t *name)
    {
        const auto file=findFontAsset(name);
        if(file.empty())return std::vector<unsigned char>{};
        std::ifstream input(file,std::ios::binary|std::ios::ate);
        if(!input)return std::vector<unsigned char>{};
        const auto size=static_cast<std::streamoff>(input.tellg());
        if(size<=0 || size>4*1024*1024)return std::vector<unsigned char>{};
        std::vector<unsigned char> bytes(static_cast<size_t>(size));input.seekg(0);
        input.read(reinterpret_cast<char *>(bytes.data()),static_cast<std::streamsize>(bytes.size()));
        if(!input)return std::vector<unsigned char>{};
        return bytes;
    };
    auto base64=[](const std::vector<unsigned char> &bytes)
    {
        constexpr wchar_t alphabet[]=L"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
        std::wstring encoded;encoded.reserve((bytes.size()+2)/3*4);
        for(size_t i=0;i<bytes.size();i+=3)
        {
            const unsigned a=bytes[i],b=i+1<bytes.size()?bytes[i+1]:0,c=i+2<bytes.size()?bytes[i+2]:0;
            encoded+=alphabet[a>>2];encoded+=alphabet[((a&3)<<4)|(b>>4)];
            encoded+=i+1<bytes.size()?alphabet[((b&15)<<2)|(c>>6)]:L'=';
            encoded+=i+2<bytes.size()?alphabet[c&63]:L'=';
        }
        return encoded;
    };
    std::wstring fontFaces;
    const wchar_t *files[]{L"NanumSquareNeo-bRg.woff2",L"NanumSquareNeo-dEb.woff2"};
    const int weights[]{400,800};
    for(size_t i=0;i<2;++i)
    {
        const auto bytes=readFontAsset(files[i]);if(bytes.empty())continue;
        fontFaces+=L"@font-face{font-family:'FingerprintReport';font-style:normal;font-weight:"+
            std::to_wstring(weights[i])+L";font-display:block;src:url(data:font/woff2;base64,"+base64(bytes)+L") format('woff2');}\n";
    }
    if(!fontFaces.empty())
    {
        const auto notice=readFontAsset(L"LICENSE-NAVER.txt");
        if(!notice.empty())
        {
            const int count=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,
                reinterpret_cast<const char *>(notice.data()),static_cast<int>(notice.size()),nullptr,0);
            if(count>0)
            {
                std::wstring text(static_cast<size_t>(count),L'\0');
                MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,reinterpret_cast<const char *>(notice.data()),
                    static_cast<int>(notice.size()),text.data(),count);
                const auto end=htmlDocument.find(L"</main>");
                if(end!=std::wstring::npos)htmlDocument.insert(end,L"<template id='font-license'><pre>"+escape(text)+L"</pre></template>");
            }
        }
    }
    const std::wstring faceToken=L"/*REPORT_FONT_FACES*/";
    const auto faceAt=htmlDocument.find(faceToken);
    if(faceAt!=std::wstring::npos)htmlDocument.replace(faceAt,faceToken.size(),fontFaces);
}

void recognition(std::wostream& html, const ReportData& data) {
    const auto& stats = data.stats;
    const auto& metrics = data.metrics;
    const auto threshold = data.threshold;
    html << L"<div class=recognition><div class=recognition-figure><h3>판정 기준에 따른 오류율</h3><!--RECOGNITION_CHART-->"
            L"<p class=figure-caption>가로: 판정 임계값 t · 세로: 오류율<br>주황: FMR · 초록: FNMR · 번호: 오른쪽 지표의 측정 위치</p></div><div class=metric-list>";
    for (size_t i = 0; i < 6; ++i)
    {
        if (!data.metricAllowed(i)) continue;
        const double targetFmr=i==2?.01:i==3?.001:NAN;
        const double resolution=stats.impostor?1./stats.impostor:NAN;
        const bool limited=std::isfinite(targetFmr) && (!std::isfinite(resolution) || resolution>targetFmr);
        html << (limited?L"<div class='metric-row sample-limited'>":L"<div class=metric-row>")
             << L"<div class=metric-line><span>" << i+1 << L" · " << escape(reportTerm(metrics[i].title))
             << L"</span><strong>" << escape(metrics[i].value) << L"</strong></div>";
        if (limited)
            html << L"<small class=sample-note>표본 한계: 1건 해상도 " << escape(pct(resolution))
                 << L" · 목표 FMR " << escape(pct(targetFmr)) << L"의 충족을 충분히 확인할 수 없음</small>";
        html << L"</div>";
    }
    if (data.metricAllowed(23)) html << L"<div class=metric-row><div class=metric-line><span>FMR (t = " << fmt(threshold) << L"에서)</span><strong>" << escape(pct(stats.fmr)) << L"</strong></div></div>";
    if (data.metricAllowed(24)) html << L"<div class=metric-row><div class=metric-line><span>FNMR (t = " << fmt(threshold) << L"에서)</span><strong>" << escape(pct(stats.fnmr)) << L"</strong></div></div>";
    html << L"</div></div>";
}
void table(std::wostream& html, const Table& t) {
    html << (t.metrics ? L"<table class='metrics'>" : L"<table class='info'>");
    if (t.metrics) html << L"<thead><tr><th>지표</th><th>측정값</th></tr></thead><tbody>";
    for (const auto& row : t.rows) {
        if (t.metrics)
            html << (row.warning ? L"<tr class=warning-row><td>" : L"<tr><td>") << escape(row.title)
                 << L"</td><td>" << escape(row.value) << L"</td></tr>";
        else
            html << (row.numeric ? L"<tr class=numeric><th>" : L"<tr><th>") << escape(row.title)
                 << L"</th><td class=path>" << escape(row.value) << L"</td></tr>";
    }
    html << (t.metrics ? L"</tbody></table>" : L"</table>");
}
void errors(std::wostream& html, const ReportData& data, const ErrorList& list) {
    html << L"<h3>" << escape(list.title) << L" · " << list.indices.size()
         << L"쌍</h3><div class=scroll><table class='pairs error-pairs'><thead><tr>"
            L"<th>등록 파일</th><th>비교 파일</th><th>점수</th><th>점수 − t</th><th>오류 내용</th></tr></thead><tbody>";
    for (size_t index : list.indices) {
        const auto row = data.error(index);
        html << L"<tr class=warning-row><td>" << escape(row.registration) << L"</td><td>" << escape(row.attempt)
             << L"</td><td>" << row.score << L"</td><td>" << row.margin
             << L"</td><td><span class=status-badge>" << escape(row.label) << L"</span><small>" << row.relation
             << L" · " << escape(row.detail) << L"</small></td></tr>";
    }
    html << L"</tbody></table></div>";
}
void comparisons(std::wostream& html, const ReportData& data, const Comparisons& columns) {
    const auto& plan = data.plan;
    html << L"<p class=muted>원래 실행 목록 순서입니다. 처리 실패와 "
            L"미완료 행도 보존합니다.</p><details><summary>전체 "
         << plan.pairs.size()
         << L"쌍 보기</summary><div class=scroll><table class=pairs><thead><tr><th>#</th><th>등록 "
            L"파일</th><th>비교 파일</th><th>실제 관계</th><th>점수</th><th>판정 / 처리 "
            L"상태</th><th>지연(ms)</th>";
    if(columns.showWorker)html << L"<th class=numeric>작업</th>";
    if(columns.showDetail)html << L"<th>상세</th>";
    html << L"</tr></thead><tbody>";
    for (size_t i = 0; i < plan.pairs.size(); ++i) {
        const auto row = data.comparison(i);
        html << (row.warning ? L"<tr class=warning-row><td>" : L"<tr><td>") << i + 1 << L"</td><td>"
             << escape(row.registration) << L"</td><td>" << escape(row.attempt) << L"</td><td>"
             << row.relation << L"</td><td>" << row.score << L"</td><td><span class=status-badge>" << escape(row.status)
             << L"</span></td><td>" << row.latency << L"</td>";
        if (columns.showWorker) html << L"<td class=numeric>" << row.result.worker << L"</td>";
        if (columns.showDetail) html << L"<td class=detail>" << escape(row.result.detail) << L"</td>";
        html << L"</tr>";
    }
    html << L"</tbody></table></div></details>";
}
void gallery(std::wostream& html, const ReportData& data, const std::array<Chart, 3>& charts) {
    html << L"<p class=analysis-intro>다음 그래프는 동일 손가락과 다른 손가락의 점수 분리 및 두 오류율 사이의 관계를 나타낸다.</p><div class=charts>";
    for (int chart = 0; chart < 3; ++chart) {
        if (chart == 1 && data.recognitionVisible) continue;
        html << L"<section class=panel><h3>" << (chart == 0 ? L"점수 분포 · 집단 간 분리" : graphTitles[chart])
             << L"</h3>" << charts[chart].svg;
        const auto caption = chartCaption(chart);
        html << L"<p class=figure-caption>" << caption;
        if (chart == 0)
            html << L"<br>동일 비교 평균 <b>" << fmt(data.stats.genuineMean)
                 << L"</b> · 다른 손가락 비교 평균 <b>" << fmt(data.stats.impostorMean) << L"</b>";
        html << L"</p></section>";
    }
    html << L"</div><p class=muted>그래프 PDF: evaluation-graphs.pdf · 3페이지</p>";
}
} // namespace

std::string HtmlReportWriter::write(const ReportData& data) const {
    const auto charts = renderCharts(data, false);
    std::wostringstream html;
    html.imbue(std::locale::classic());
    html
        << LR"REPORT(<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>지문 인식 평가 보고서</title><style>
/*REPORT_FONT_FACES*/
*{box-sizing:border-box}
body{margin:0;background:#e9eef5;color:#243247;font:400 14px/1.6 'FingerprintReport','NanumSquare Neo Regular','Noto Sans KR','Segoe UI','Malgun Gothic',sans-serif}
main{max-width:1180px;margin:32px auto;padding:40px;background:white;border:1px solid #ccd7e5;border-radius:8px;box-shadow:0 8px 30px #1e3a5f12}
header{border-bottom:3px solid #2563eb;padding-bottom:20px}h1{font-size:30px;margin:10px 0;letter-spacing:-.5px}
h2{scroll-margin-top:28px;font-size:21px;margin:76px 0 28px;padding-bottom:8px;border-bottom:2px solid #d4deea;color:#1e3a5f}
h3{margin:28px 0 14px;font-size:16px;font-weight:800}.muted,small{color:#64748b;font-size:12px}
.badge{display:inline-block;background:#edf2f8;color:#1e3a5f;padding:4px 12px;border-radius:20px}
.notice,.analysis-intro{padding:14px 18px;background:#edf2f8;border-left:3px solid #9cb5d2;border-radius:4px;margin:18px 0}
table{width:100%;margin:18px 0 24px;border-collapse:collapse;border:0;border-top:2px solid #73849a;border-bottom:2px solid #73849a;background:white;font-variant-numeric:tabular-nums}
td,th{padding:11px 14px;border-bottom:1px solid #d8e1ec;text-align:left;vertical-align:top}
td+td,th+th,th+td{border-left:1px solid #c5d0df}.metrics td:first-child,.metrics th:first-child{overflow-wrap:anywhere}thead th{background:white;color:#1e3a5f;font-weight:800;border-bottom:1px solid #73849a}
tbody tr{background:white}.info th{width:36%;background:white;font-weight:800;color:#1e3a5f}
.info td{font-weight:400;white-space:pre-line;text-align:left}.info .numeric td{font-weight:800;text-align:right;font-variant-numeric:tabular-nums}
.metrics th:nth-child(1),.metrics td:nth-child(1){width:68%}.metrics th:nth-child(2),.metrics td:nth-child(2){width:32%;text-align:right;white-space:nowrap;color:#1e3a5f}.metrics td:nth-child(2){font-weight:800}
.pairs th,.pairs td{font-size:12px;padding:9px 10px}.pairs th:nth-child(1),.pairs td:nth-child(1),.pairs th:nth-child(5),.pairs td:nth-child(5),.pairs th:nth-child(7),.pairs td:nth-child(7){text-align:right;white-space:nowrap}.pairs td:nth-child(2),.pairs td:nth-child(3){white-space:nowrap}.error-pairs th:first-child,.error-pairs td:first-child{text-align:left}.error-pairs td:nth-child(4){white-space:nowrap}.pairs td.detail{min-width:150px;color:#64748b}.pairs .numeric{text-align:right;white-space:nowrap}.error-pairs th:last-child,.error-pairs td:last-child{text-align:left;white-space:normal}td.path{overflow-wrap:anywhere}
.recognition{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(270px,1fr);gap:28px;align-items:stretch}
.recognition-figure,.metric-list,section.panel{background:white;border:0;border-radius:0;overflow:hidden}
.recognition-figure{padding:8px 0;display:flex;flex-direction:column;justify-content:center}.recognition-figure h3{font-size:15px;margin-top:0}.recognition-figure svg{flex:0 0 auto}
.metric-list{display:flex;flex-direction:column}.metric-row{flex:1;padding:10px 14px;border-bottom:1px solid #d8e1ec}.metric-row{background:white}.metric-row:last-child{border-bottom:0}.metric-line{display:flex;justify-content:space-between;gap:12px;align-items:baseline}.metric-line span{font-size:13px}.metric-line strong{font-size:17px;font-weight:800;color:#334155;font-variant-numeric:tabular-nums}.metric-row small{display:block;margin-top:4px;line-height:1.55}.sample-limited .metric-line strong{color:#64748b}.sample-note{color:#8a5a11!important}.warning-row{background:#fff6e8!important}.status-badge{display:inline-block;padding:2px 7px;border-radius:4px;background:#edf2f8;color:#334155;font-weight:400}.warning-row .status-badge{background:#ffebc8;color:#784d0a}.metric-line{flex-wrap:wrap}.metric-line strong{margin-left:auto}.error-pairs td{overflow-wrap:anywhere}.error-pairs th:nth-child(3),.error-pairs td:nth-child(3),.error-pairs th:nth-child(4),.error-pairs td:nth-child(4){text-align:right;white-space:nowrap}.error-pairs small{display:block;margin-top:4px}
.figure-caption{border-top:1px solid #d8e1ec;padding-top:10px;margin:12px 0 0;color:#64748b;font-size:12px}.charts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}.charts section:only-child{grid-column:1/-1}section.panel{padding:18px}
svg{display:block;width:100%;max-width:440px;height:auto;margin:0 auto}svg text{font:400 11px 'FingerprintReport','NanumSquare Neo Regular','Noto Sans KR','Segoe UI','Malgun Gothic',sans-serif;fill:#64748b}
details{margin:20px 0}summary{cursor:pointer;background:#e6edf5;border:1px solid #ccd7e5;border-radius:6px;padding:12px 16px;font-weight:800;color:#1e3a5f}summary::marker{color:#2563eb}details[open] summary{border-radius:6px 6px 0 0}
.scroll{overflow:auto}.print-hint{float:right;color:#64748b;font-size:12px}.toc{padding:18px 24px;border:1px solid #ccd7e5;background:white;margin:28px 0}.toc h2{margin-top:0}.toc ol{padding-left:22px;margin:0}.toc a{color:#1e3a5f;text-decoration:none}.toc a:hover{text-decoration:underline}.report-text{margin:12px 0 18px;line-height:1.85}footer{font-size:12px;color:#64748b;margin-top:32px;border-top:1px solid #d8e1ec;padding-top:16px}
@media(max-width:800px){main{margin:0;padding:18px}.recognition,.charts{grid-template-columns:1fr}.metrics th:nth-child(1),.metrics td:nth-child(1){width:64%}.scroll{max-width:100%}.charts section:only-child{grid-column:auto}}
@media print{body{background:white}main{margin:0;padding:0;border:0;box-shadow:none}.print-hint{display:none}.recognition,section.panel{break-inside:avoid}table{break-inside:auto}tr{break-inside:avoid;page-break-inside:avoid}.recognition{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:14px}.pairs td:last-child{min-width:0}.metric-line strong{font-size:15px}.scroll{overflow:visible;max-width:none}svg{max-width:440px}.charts{display:block}.charts section{margin:16px 0}.scroll{overflow:visible}thead{display:table-header-group}details{display:block}details::details-content{display:block;content-visibility:visible}h2{break-after:avoid}.pairs th,.pairs td{font-size:9px;padding:5px}}
</style><main><header><span class="print-hint">인쇄 / PDF 저장 · Ctrl+P</span><span class="badge">Fingerprint Lab · 지문 인식 평가</span><h1>지문 인식 평가 보고서</h1>)REPORT";
    html << L"</header>";
    std::wostringstream contentsHtml;
    contentsHtml << L"<nav class=toc aria-label='목차'><h2>목차</h2><ol>";
    for (size_t i = 0; i < data.sections.size(); ++i)
        contentsHtml << L"<li><a href='#section-" << i + 1 << L"'>" << escape(data.sections[i].title) << L"</a></li>";
    contentsHtml << L"</ol></nav>";
    html << contentsHtml.str();
    size_t number = 0;
    for (const auto& section : data.sections) {
        ++number;
        html << L"<h2 id='section-" << number << L"'>" << number << L". " << escape(section.title) << L"</h2>";
        for (const auto& block : section.blocks) {
            if (auto text = std::get_if<std::wstring>(&block))
                html << L"<p class=report-text>" << escape(*text) << L"</p>";
            else if (auto rows = std::get_if<Table>(&block)) table(html, *rows);
            else if (auto list = std::get_if<ErrorList>(&block)) errors(html, data, *list);
            else if (auto columns = std::get_if<Comparisons>(&block)) comparisons(html, data, *columns);
            else if (std::holds_alternative<Recognition>(block)) recognition(html, data);
            else gallery(html, data, charts);
        }
    }
    if (html.str().find(L"—") != std::wstring::npos)
        html << L"<footer><p>측정값이 없는 항목은 —로 표시하였다.</p></footer>";
    html << LR"PRINT(</main><script>
(()=>{let states=[];
addEventListener('beforeprint',()=>{if(states.length)return;states=Array.from(document.querySelectorAll('details'),node=>[node,node.open]);for(const [node] of states)node.open=true;});
addEventListener('afterprint',()=>{for(const [node,open] of states)node.open=open;states=[];});
})();
</script></html>)PRINT";
    auto htmlDocument = html.str();
    embedFonts(htmlDocument);
    if (data.recognitionVisible) {
        const std::wstring token = L"<!--RECOGNITION_CHART-->";
        const auto pos = htmlDocument.find(token);
        if (pos != std::wstring::npos) htmlDocument.replace(pos, token.size(), charts[1].svg);
    }
    return utf8(htmlDocument);
}
} // namespace demo::report
