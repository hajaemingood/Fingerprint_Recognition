#include "report_data.h"
#include <windows.h>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <map>
#include <memory>
#include <sstream>

namespace demo::report {
// Self-contained vector PDF export: standard PDF fonts and paths, no printer or extra DLL.
std::string evaluationGraphsPdf(const Statistics &stats, const ReportOptions &options)
{
    auto allowed = [&](size_t index)
    {
        return options.recognition && options.includes(index) &&
            !(index == 0 && options.eer == ReportEer::SuccessfulOnly) &&
            !(index == 1 && options.eer == ReportEer::AllComparisons);
    };
    const auto &displayEerPoint = allowed(0) ? stats.eerPoint : stats.eerWithoutFailuresPoint;
    const double displayEer = allowed(0) ? stats.eer : stats.eerWithoutFailures;
    const std::string eerName = allowed(0) ? "EER" : "EER*";
    auto number = [](double value, int digits = 3)
    {
        std::ostringstream out;
        out.imbue(std::locale::classic());
        out << std::fixed << std::setprecision(digits) << value;
        return out.str();
    };
    auto pdfString = [](const std::string &value)
    {
        std::string escaped;
        for (char ch : value)
        {
            if (ch == '(' || ch == ')' || ch == '\\') escaped += '\\';
            escaped += ch;
        }
        return escaped;
    };
    constexpr const char *blue = "0.145 0.388 0.922", *green = "0.102 0.561 0.463";
    constexpr const char *yellow = "0.792 0.600 0.149", *ink = "0.114 0.149 0.243";
    constexpr const char *muted = "0.39 0.45 0.55", *grid = "0.88 0.91 0.95";
    const char *titles[]{"Score distribution", "FMR(t) / FNMR(t)", "DET curve"};
    std::array<std::string, 3> pages;
    for (int chart = 0; chart < 3; ++chart)
    {
        std::ostringstream canvas;
        canvas.imbue(std::locale::classic());
        auto text = [&](double x, double y, const std::string &value, double size = 11.,
                        const char *color = "0.114 0.149 0.243", bool bold = false)
        {
            canvas << "BT /" << (bold ? "F2" : "F1") << " " << number(size) << " Tf " << color
                   << " rg 1 0 0 1 " << number(x) << " " << number(y) << " Tm ("
                   << pdfString(value) << ") Tj ET\n";
        };
        auto line = [&](double x1, double y1, double x2, double y2, const char *color, double width = 1.)
        {
            canvas << color << " RG " << number(width) << " w " << number(x1) << " " << number(y1)
                   << " m " << number(x2) << " " << number(y2) << " l S\n";
        };
        auto rect = [&](double x, double y, double width, double height, const char *color)
        {
            if (width <= 0 || height <= 0) return;
            canvas << color << " rg " << number(x) << " " << number(y) << " " << number(width)
                   << " " << number(height) << " re f\n";
        };
        auto dot = [&](double x, double y, const char *color)
        {
            const double r = 4., k = r * .5522847498;
            canvas << color << " rg " << number(x + r) << " " << number(y) << " m "
                   << number(x + r) << " " << number(y + k) << " " << number(x + k) << " " << number(y + r)
                   << " " << number(x) << " " << number(y + r) << " c "
                   << number(x - k) << " " << number(y + r) << " " << number(x - r) << " " << number(y + k)
                   << " " << number(x - r) << " " << number(y) << " c "
                   << number(x - r) << " " << number(y - k) << " " << number(x - k) << " " << number(y - r)
                   << " " << number(x) << " " << number(y - r) << " c "
                   << number(x + k) << " " << number(y - r) << " " << number(x + r) << " " << number(y - k)
                   << " " << number(x + r) << " " << number(y) << " c f\n";
        };
        constexpr double left = 90, bottom = 142, width = 660, height = 330;
        auto axis = [](double rate) { return (std::log10((std::max)(1e-4, rate)) + 4.) / 4.; };
        text(64, 540, titles[chart], 22, ink, true);
        text(64, 513, "Genuine: " + std::to_string(stats.genuineOk) + "   Impostor: " +
             std::to_string(stats.impostorOk) + (stats.provisional ? "   |   Provisional / partial evaluation" : ""), 11, muted);
        for (int i = 0; i <= 4; ++i)
        {
            const double f = i / 4.;
            line(left, bottom + height * f, left + width, bottom + height * f, grid, .6);
            line(left + width * f, bottom, left + width * f, bottom + height, grid, .6);
            const auto percent = chart == 2 ? number(std::pow(10., i - 2), i < 2 ? 2 : 0) + "%"
                                            : number(f * 100., 0) + "%";
            text(40, bottom + height * f - 4, percent, 10, muted);
            const auto tick = chart == 2 ? percent : number(f, 2);
            text(left + width * f - tick.size() * 2.6, bottom - 22, tick, 10, muted);
        }
        text(left, bottom + height + 12, chart == 2 ? "FNMR" : chart == 0 ? "Comparisons (%)" : "Error rate (%)", 11, muted);
        const std::string xLabel = chart == 0 ? "Matching score" : chart == 1 ? "Decision threshold" : "FMR (log scale)";
        text(left + width - 150, bottom - 46, xLabel, 11, muted);
        canvas << "q " << number(left) << " " << number(bottom) << " " << number(width) << " "
               << number(height) << " re W n\n";
        if (chart == 0)
        {
            std::array<size_t, 20> genuine{}, impostor{};
            for (double score : stats.genuineScores) ++genuine[(std::clamp)(static_cast<int>(score * 20), 0, 19)];
            for (double score : stats.impostorScores) ++impostor[(std::clamp)(static_cast<int>(score * 20), 0, 19)];
            for (int bin = 0; bin < 20; ++bin)
            {
                const double g = stats.genuineOk ? genuine[bin] / static_cast<double>(stats.genuineOk) : 0.;
                const double i = stats.impostorOk ? impostor[bin] / static_cast<double>(stats.impostorOk) : 0.;
                rect(left + width * bin / 20. + 2, bottom, 13, height * g, green);
                rect(left + width * bin / 20. + 17, bottom, 13, height * i, yellow);
            }
        }
        else
        {
            for (int series = 0; series < (chart == 2 ? 1 : 2); ++series)
            {
                const char *color = chart == 2 ? blue : series ? green : yellow;
                canvas << color << " RG 2 w\n";
                bool first = true;
                for (const auto &point : stats.curve)
                {
                    double x = chart == 2 ? point.fmr : point.threshold;
                    double y = chart == 2 ? point.fnmr : series ? point.fnmr : point.fmr;
                    if (!std::isfinite(x) || !std::isfinite(y)) continue;
                    if (chart == 2) { x = axis(x); y = axis(y); }
                    const double px = left + width * (std::clamp)(x, 0., 1.);
                    const double py = bottom + height * (std::clamp)(y, 0., 1.);
                    canvas << number(px) << " " << number(py) << (first ? " m\n" : " l\n");
                    first = false;
                }
                if (!first) canvas << "S\n";
            }
        }
        if (chart != 2 && (allowed(0) || allowed(1)) && std::isfinite(displayEer) && std::isfinite(displayEerPoint.threshold))
        {
            const double x = left + width * (std::clamp)(displayEerPoint.threshold, 0., 1.);
            canvas << "[4 4] 0 d\n";
            line(x, bottom, x, bottom + height, blue, 1.);
            canvas << "[] 0 d\n";
            if (chart == 1)
                for (double rate : {displayEerPoint.fmr, displayEerPoint.fnmr})
                    if (std::isfinite(rate)) dot(x, bottom + height * rate, blue);
        }
        canvas << "Q\n";
        if (chart == 1)
        {
            const Statistics::Point points[]{stats.eerPoint, stats.eerWithoutFailuresPoint,
                stats.fmr100Point, stats.fmr1000Point, stats.zeroFmrPoint, stats.zeroFnmrPoint};
            std::vector<std::pair<double, double>> labelPositions;
            for (int i = 0; i < 6; ++i)
            {
                const double rate = i == 5 ? points[i].fmr : points[i].fnmr;
                if (!allowed(i)) continue;
                if (!std::isfinite(points[i].threshold) || !std::isfinite(rate)) continue;
                const double x = left + width * (std::clamp)(points[i].threshold, 0., 1.);
                const double y = bottom + height * (std::clamp)(rate, 0., 1.);
                dot(x, y, blue);
                const double lx = (std::clamp)(x + (i % 2 ? -14. : 8.), left + 4, left + width - 14);
                double ly = (std::clamp)(y + 10, bottom + 10, bottom + height - 12);
                for (size_t tries = 0; tries <= labelPositions.size(); ++tries)
                {
                    bool overlaps = false;
                    for (const auto &previous : labelPositions)
                        if (std::abs(previous.first - lx) < 22 && std::abs(previous.second - ly) < 16)
                            overlaps = true;
                    if (!overlaps) break;
                    ly += 17;
                }
                labelPositions.emplace_back(lx, ly);
                text(lx, ly, std::to_string(i + 1), 10, blue, true);
            }
            text(90, 110, "Numbered points identify the selected recognition metrics.", 10, muted);
        }
        if (chart == 2)
        {
            const Statistics::Point points[]{displayEerPoint, stats.fmr100Point, stats.fmr1000Point};
            const char *labels[]{eerName.c_str(), "FMR100", "FMR1000"};
            const bool shown[]{allowed(0) || allowed(1), allowed(2), allowed(3)};
            for (int i = 0; i < 3; ++i)
            {
                if (!shown[i] || !std::isfinite(points[i].threshold) || !std::isfinite(points[i].fmr) || !std::isfinite(points[i].fnmr)) continue;
                const double x = left + width * axis(points[i].fmr), y = bottom + height * axis(points[i].fnmr);
                dot(x, y, blue);
                text((std::min)(x + 9, left + width - 80), (std::clamp)(y + 12 + 14 * i, bottom + 10, bottom + height - 10), labels[i], 10, blue, true);
            }
            text(90, 77, "Zero rates are displayed at the minimum tick (0.01%).", 10, muted);
        }
        else
        {
            rect(90, 74, 10, 10, green);
            text(108, 74, chart == 0 ? "Genuine" : "FNMR", 11, muted);
            rect(240, 74, 10, 10, yellow);
            text(258, 74, chart == 0 ? "Impostor" : "FMR", 11, muted);
        }
        if (allowed(0) || allowed(1))
        {
            if (std::isfinite(displayEer) && std::isfinite(displayEerPoint.threshold))
                text(90, 44, eerName + ": " + (displayEer > 0 && displayEer * 100. < .005 ? std::string("<0.01%") : number(displayEer * 100., 2) + "%") + "   |   threshold: " + number(displayEerPoint.threshold, 6), 11, blue);
            else text(90, 44, eerName + " unavailable: both comparison classes are required.", 10, muted);
        }
        text(712, 24, std::to_string(chart + 1) + " / 3", 10, muted);
        pages[chart] = canvas.str();
    }
    std::vector<std::string> objects{
        "<< /Type /Catalog /Pages 2 0 R >>", "",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"};
    std::ostringstream kids;
    kids << "<< /Type /Pages /Count 3 /Kids [";
    for (int i = 0; i < 3; ++i) kids << 5 + i * 2 << " 0 R ";
    kids << "] >>";
    objects[1] = kids.str();
    for (int i = 0; i < 3; ++i)
    {
        objects.push_back("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 842 595] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents " +
                          std::to_string(6 + i * 2) + " 0 R >>");
        objects.push_back("<< /Length " + std::to_string(pages[i].size()) + " >>\nstream\n" + pages[i] + "endstream");
    }
    std::string pdf = "%PDF-1.4\n%\xe2\xe3\xcf\xd3\n";
    std::vector<size_t> offsets{0};
    for (size_t i = 0; i < objects.size(); ++i)
    {
        offsets.push_back(pdf.size());
        pdf += std::to_string(i + 1) + " 0 obj\n" + objects[i] + "\nendobj\n";
    }
    const size_t xref = pdf.size();
    std::ostringstream trailer;
    trailer.imbue(std::locale::classic());
    trailer << "xref\n0 " << offsets.size() << "\n0000000000 65535 f \n";
    for (size_t i = 1; i < offsets.size(); ++i)
        trailer << std::setw(10) << std::setfill('0') << offsets[i] << " 00000 n \n";
    trailer << "trailer\n<< /Size " << offsets.size() << " /Root 1 0 R >>\nstartxref\n" << xref << "\n%%EOF\n";
    return pdf + trailer.str();
}

const wchar_t* chartCaption(int chart) {
    return chart == 0
        ? L"각 집단의 성공 비교 수로 정규화한 점수 빈도. 두 분포가 겹치는 구간에서 판정 오류가 발생할 수 있습니다."
        : chart == 1 ? L"임계값을 높이면 FMR은 감소하고 FNMR은 증가합니다. 점은 개별 성능 지표의 측정 위치입니다."
                     : L"가로 FMR · 세로 FNMR의 로그축. 왼쪽 아래에 가까울수록 두 오류율이 함께 낮습니다. 0은 표시 하한 0.01%에 배치합니다.";
}

std::array<Chart, 3> renderCharts(const ReportData& data, bool metafiles) {
    std::array<Chart, 3> charts;
    const auto& options = data.options;
    if (!options.charts && !data.recognitionVisible) return charts;
    const auto& stats = data.stats;
    const double threshold = data.threshold;
    const auto &displayEerPoint = data.metricAllowed(0) ? stats.eerPoint : stats.eerWithoutFailuresPoint;
    const double displayEer = data.metricAllowed(0) ? stats.eer : stats.eerWithoutFailures;
    const std::wstring eerName = data.metricAllowed(0) ? L"EER" : L"EER*";
    auto releaseGraphFont=[](HFONT font) { if (font) DeleteObject(font); };
    std::unique_ptr<std::remove_pointer_t<HFONT>,decltype(releaseGraphFont)> graphTypeface(
        metafiles ? CreateFontW(-12,0,0,0,FW_NORMAL,FALSE,FALSE,FALSE,DEFAULT_CHARSET,
            OUT_DEFAULT_PRECIS,CLIP_DEFAULT_PRECIS,CLEARTYPE_QUALITY,DEFAULT_PITCH|FF_SWISS,L"NanumSquare Neo Regular"):nullptr,
        releaseGraphFont);
    for (int chart = 0; chart < 3; ++chart)
    {
        if (!options.charts && chart != 1) continue;
        const RECT frame{0, 0, 9525, 7144};
        HDC emf = metafiles ? CreateEnhMetaFileW(nullptr, nullptr, &frame, nullptr) : nullptr;
        if (metafiles && !emf)
            throw std::runtime_error("Word 보고서 그래프를 만들지 못했습니다.");
        auto closeEmf = [](HDC dc) { DeleteEnhMetaFile(CloseEnhMetaFile(dc)); };
        std::unique_ptr<std::remove_pointer_t<HDC>, decltype(closeEmf)> recording(emf, closeEmf);
        if (emf)
        {
            SetMapMode(emf, MM_ANISOTROPIC);
            SetWindowExtEx(emf, 360, 270, nullptr);
            SetViewportExtEx(emf, 360, 270, nullptr);
            SetBkMode(emf, TRANSPARENT);
            SetTextColor(emf, RGB(45, 55, 75));
            SelectObject(emf, graphTypeface?reinterpret_cast<HGDIOBJ>(graphTypeface.get()):GetStockObject(DEFAULT_GUI_FONT));
        }
        auto graphText = [&](int x, int y, const std::wstring &label, bool centered = false)
        {
            if (!emf)
                return;
            SetTextAlign(emf, (centered ? TA_CENTER : TA_LEFT) | TA_BASELINE);
            TextOutW(emf, x, y, label.c_str(), static_cast<int>(label.size()));
        };
        std::wostringstream svg;
        svg.imbue(std::locale::classic());
        const int plotLeft=chart==2?64:48,plotRight=340,plotTop=38,plotBottom=210;
        const int plotWidth=plotRight-plotLeft,plotHeight=plotBottom-plotTop;
        std::array<size_t,20> genuineBins{},impostorBins{};
        double ymax=1.;
        if (chart==0)
        {
            for(double score:stats.genuineScores) ++genuineBins[(std::clamp)(static_cast<int>(score*20),0,19)];
            for(double score:stats.impostorScores) ++impostorBins[(std::clamp)(static_cast<int>(score*20),0,19)];
            double maximum=0.;
            for(int i=0;i<20;++i)
            {
                if(stats.genuineOk)maximum=(std::max)(maximum,genuineBins[i]/static_cast<double>(stats.genuineOk));
                if(stats.impostorOk)maximum=(std::max)(maximum,impostorBins[i]/static_cast<double>(stats.impostorOk));
            }
            ymax=(std::min)(1.,(std::max)(.1,std::ceil(maximum*10)/10));
        }
        auto logAxis=[](double rate) {return (std::log10((std::clamp)(rate,1e-4,1.))+4)/4;};
        auto xPixel=[&](double value) {return static_cast<int>(std::lround(plotLeft+plotWidth*(std::clamp)(value,0.,1.)));};
        auto yPixel=[&](double value) {return static_cast<int>(std::lround(plotBottom-plotHeight*(std::clamp)(value,0.,1.)));};
        svg << L"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 360 270' role='img'>"
            << L"<title>" << escape(graphTitles[chart]) << L"</title><desc>"
            << escape(L"동일 손가락 "+std::to_wstring(stats.genuineOk)+L"쌍, 다른 손가락 "+std::to_wstring(stats.impostorOk)+
                      L"쌍. 운영 판정 임계값 t = "+fmt(threshold)+L". FMR "+pct(stats.fmr)+L", FNMR "+pct(stats.fnmr)+L".")
            << L"</desc><rect width='360' height='270' fill='white'/>";
        for(int g=0;g<=4;++g)
        {
            const int y=plotBottom-plotHeight*g/4;
            const auto label=chart==2?fmt(std::pow(10.,g-2),2)+L"%":pct(ymax*g/4.);
            svg << L"<path d='M" << plotLeft << L" " << y << L" H340' stroke='#e4e8f2'/>"
                << L"<text text-anchor='end' x='" << plotLeft-8 << L"' y='" << y+4 << L"'>" << escape(label) << L"</text>";
            if(emf)
            {
                RECT grid{plotLeft,y,plotRight,y+1};FillRect(emf,&grid,static_cast<HBRUSH>(GetStockObject(LTGRAY_BRUSH)));
                graphText(plotLeft-46,y+4,label);
            }
        }
        if(chart==0)
        {
            for(int bin=0;bin<20;++bin)
                for(int series=0;series<2;++series)
                {
                    const size_t count=series?impostorBins[bin]:genuineBins[bin];
                    const size_t total=series?stats.impostorOk:stats.genuineOk;
                    if(!count || !total)continue;
                    const double height=plotHeight*count/static_cast<double>(total)/ymax;
                    const double x=plotLeft+plotWidth*bin/20.;
                    svg << L"<rect x='" << fmt(x) << L"' y='" << fmt(plotBottom-height)
                        << L"' width='" << fmt(plotWidth/20.) << L"' height='" << fmt(height)
                        << L"' fill='" << (series?L"#ca9926":L"#1a8f76") << L"' fill-opacity='.65'/>";
                    if(emf)
                    {
                        RECT bar{static_cast<LONG>(std::lround(x)),static_cast<LONG>(std::lround(plotBottom-height)),
                            static_cast<LONG>(std::lround(x+plotWidth/20.)),plotBottom};
                        auto brush=CreateSolidBrush(series?RGB(202,153,38):RGB(26,143,118));
                        FillRect(emf,&bar,brush);DeleteObject(brush);
                    }
                }
        }
        else for(int series=0;series<(chart==1?2:1);++series)
        {
            const wchar_t *color=chart==2?L"#2563eb":series?L"#1a8f76":L"#ca9926";
            svg << L"<polyline fill='none' stroke='" << color << L"' stroke-width='2' "
                << (chart==1 && series?L"stroke-dasharray='5 3' ":L"") << L"points='";
            std::vector<POINT> points;
            for(const auto &point:stats.curve)
            {
                double x=chart==1?point.threshold:point.fmr,y=chart==1?(series?point.fnmr:point.fmr):point.fnmr;
                if(!std::isfinite(x)||!std::isfinite(y))continue;
                if(chart==2){x=logAxis(x);y=logAxis(y);}
                const POINT pixel{xPixel(x),yPixel(y)};
                svg << pixel.x << L"," << pixel.y << L" ";points.push_back(pixel);
            }
            svg << L"'/>";
            if(emf && points.size()>1)
            {
                auto pen=CreatePen(chart==1 && series?PS_DASH:PS_SOLID,1,
                    chart==2?RGB(37,99,235):series?RGB(26,143,118):RGB(202,153,38));
                auto old=SelectObject(emf,pen);Polyline(emf,points.data(),static_cast<int>(points.size()));
                SelectObject(emf,old);DeleteObject(pen);
            }
        }
        for(int tick=0;tick<=4;++tick)
        {
            const int x=plotLeft+plotWidth*tick/4;
            const auto label=chart==2?fmt(std::pow(10.,tick-2),2)+L"%":fmt(tick/4.,2);
            graphText(x,229,label,true);
            svg << L"<text text-anchor='middle' x='" << x << L"' y='229'>" << escape(label) << L"</text>";
        }
        const auto axisY=chart==0?L"구간별 비율 (%)":chart==1?L"오류율 (%)":L"FNMR (로그축)";
        const auto axisX=chart==0?L"정합 점수":chart==1?L"판정 임계값":L"FMR (로그축)";
        svg << L"<text x='" << plotLeft << L"' y='20'>" << axisY << L"</text>"
            << L"<text text-anchor='end' x='340' y='263'>" << axisX << L"</text>";
        graphText(plotLeft,20,axisY);graphText(258,263,axisX);
        // Real legend swatches follow exactly the curve colors and line styles.
        for(int series=0;series<(chart==2?1:2);++series)
        {
            const int x=plotLeft+series*148;
            const auto color=chart==2?L"#2563eb":series?L"#ca9926":L"#1a8f76";
            const auto curveColor=chart==2?L"#2563eb":series?L"#1a8f76":L"#ca9926";
            const std::wstring label=chart==0?(series?L"다른 손가락":L"동일 손가락"):
                chart==1?(series?L"FNMR":L"FMR"):L"오류율 곡선 (DET)";
            if(chart==0)svg << L"<rect x='" << x << L"' y='239' width='12' height='7' fill='" << color << L"'/>";
            else svg << L"<path d='M" << x << L" 243 h12' stroke='" << curveColor << L"' stroke-width='2' "
                     << (chart==1 && series?L"stroke-dasharray='4 2'":L"") << L"/>";
            svg << L"<text x='" << x+18 << L"' y='247'>" << label << L"</text>";
            graphText(x+18,247,label);
        }
        if(chart<2 && std::isfinite(threshold))
        {
            const int x=xPixel(threshold);
            svg << L"<path d='M" << x << L" " << plotTop << L" V" << plotBottom
                << L"' stroke='#64748b' stroke-dasharray='7 4'/>"
                << L"<text x='340' y='20' text-anchor='end'>운영 t = " << fmt(threshold) << L"</text>";
            if(emf){MoveToEx(emf,x,plotTop,nullptr);LineTo(emf,x,plotBottom);graphText(228,20,L"운영 t = "+fmt(threshold));}
        }
        if(chart==1 && options.recognition && (data.metricAllowed(0)||data.metricAllowed(1)) && std::isfinite(displayEerPoint.threshold))
        {
            const int x=xPixel(displayEerPoint.threshold);
            if(!std::isfinite(threshold) || std::abs(displayEerPoint.threshold-threshold)>1e-12)
                svg << L"<path d='M" << x << L" " << plotTop << L" V" << plotBottom << L"' stroke='#9aa5b4' stroke-dasharray='2 3'/>";
            const auto label=eerName+L" "+pct(displayEer)+L" · t ≈ "+fmt(displayEerPoint.threshold);
            svg << L"<text x='" << plotLeft << L"' y='263'>" << escape(label) << L"</text>";
            graphText(plotLeft,263,label);
        }
        if(chart>0 && options.recognition)
        {
            const Statistics::Point points[]{stats.eerPoint,stats.eerWithoutFailuresPoint,
                stats.fmr100Point,stats.fmr1000Point,stats.zeroFmrPoint,stats.zeroFnmrPoint};
            std::map<std::pair<int,int>,std::vector<int>> markers;
            auto addMarker=[&](int index,double x,double y)
            {
                if(!std::isfinite(x)||!std::isfinite(y))return;
                if(chart==2){x=logAxis(x);y=logAxis(y);}
                auto &ids=markers[{xPixel(x),yPixel(y)}];
                if(std::find(ids.begin(),ids.end(),index+1)==ids.end())ids.push_back(index+1);
            };
            for(int i=0;i<6;++i)
            {
                if(!data.metricAllowed(i)||!std::isfinite(points[i].threshold))continue;
                if(chart==2)addMarker(i,points[i].fmr,points[i].fnmr);
                else
                {
                    addMarker(i,points[i].threshold,i==5?points[i].fmr:points[i].fnmr);
                    if(i<2)addMarker(i,points[i].threshold,points[i].fmr);
                }
            }
            std::vector<RECT> labels;
            for(const auto &[coordinate,ids]:markers)
            {
                const int x=coordinate.first,y=coordinate.second;
                std::wstring label;
                for(int id:ids){if(!label.empty())label+=L"·";label+=std::to_wstring(id);}
                const int labelWidth=static_cast<int>(label.size())*7+4;
                int lx=(std::clamp)(x+8,plotLeft+4,plotRight-labelWidth),ly=40;
                for(int attempt=0;attempt<24;++attempt)
                {
                    ly=(std::clamp)(y+(attempt%2?16:-10)+(attempt%2?1:-1)*(attempt/2)*15,42,200);
                    RECT candidate{lx-2,ly-11,lx+labelWidth+2,ly+3};
                    bool overlaps=false;
                    for(const auto &other:labels){RECT intersection{};if(IntersectRect(&intersection,&candidate,&other))overlaps=true;}
                    if(!overlaps || attempt==23){labels.push_back(candidate);break;}
                }
                svg << L"<circle cx='" << x << L"' cy='" << y << L"' r='4' fill='#2563eb' stroke='white' stroke-width='1.2'/>"
                    << L"<text x='" << lx << L"' y='" << ly << L"' style='fill:#1e3a5f;font-weight:800;paint-order:stroke;stroke:white;stroke-width:3px'>"
                    << label << L"</text>";
                if(emf)
                {
                    auto brush=CreateSolidBrush(RGB(37,99,235));auto old=SelectObject(emf,brush);
                    Ellipse(emf,x-4,y-4,x+4,y+4);SelectObject(emf,old);DeleteObject(brush);graphText(lx,ly,label);
                }
            }
        }
        svg << L"</svg>";
        charts[chart].svg = svg.str();
        if (emf)
        {
            const auto image = CloseEnhMetaFile(recording.release());
            const UINT size = GetEnhMetaFileBits(image, 0, nullptr);
            std::vector<BYTE> bytes(size);
            const UINT read = size ? GetEnhMetaFileBits(image, size, bytes.data()) : 0;
            DeleteEnhMetaFile(image);
            if (!read || read != size)
                throw std::runtime_error("Word 보고서 그래프를 인코딩하지 못했습니다.");
            std::ostringstream picture;
            picture << "{\\pict\\emfblip\\picw9525\\pich7144\\picwgoal5400\\pichgoal4050\n";
            constexpr char hex[] = "0123456789abcdef";
            for (BYTE byte : bytes)
                picture << hex[byte >> 4] << hex[byte & 15];
            picture << "}";
            charts[chart].picture = picture.str();
        }
    }
    return charts;
}
} // namespace demo::report
