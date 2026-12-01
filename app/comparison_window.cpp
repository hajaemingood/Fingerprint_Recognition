#include "comparison_window.h"
#include "fingerprint_image.h"
#include "image_format.h"
#include <commctrl.h>
#include <commdlg.h>
#include <shobjidl.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <iomanip>
#include <mutex>
#include <map>
#include <sstream>
#include <thread>
#include <chrono>
#include <random>
#include <tuple>

// Four pages share one evaluation state; navigation never restarts an evaluation.
// Windows messages and painting stay here; rule generation and DLL calls are in
// fingerprint_image.cpp.
namespace
{
using namespace demo;
constexpr wchar_t kClassName[] = L"FingerprintLabDemo";
constexpr COLORREF kBackground = RGB(244, 246, 251), kCard = RGB(255, 255, 255),
                   kInk = RGB(29, 38, 62);
constexpr COLORREF kMuted = RGB(120, 130, 151), kBorder = RGB(228, 232, 242),
                   kAccent = RGB(91, 79, 224);
constexpr COLORREF kAccentLight = RGB(240, 238, 255), kGenuine = RGB(26, 143, 118),
                   kImpostor = RGB(213, 145, 43);
constexpr COLORREF kDanger = RGB(207, 73, 96);
enum Id
{
    Db = 100,
    BrowseDb,
    Registration,
    Genuine,
    Impostor,
    RegistrationIndex,
    GenuineIndex,
    ImpostorIndex,
    RandomCount,
    Generate,
    RunStop,
    FilterAll,
    FilterGenuine,
    FilterImpostor,
    FilterErrors,
    ChartDistribution,
    ChartErrors,
    PairTable,
    EmptyTable,
    Parallel,
    SavePairs,
    LoadPairs,
    NavSettings,
    NavResults,
    NavRecognition,
    NavPerformance,
    NavSummary,
    NextPage,
    DllPath,
    BrowseDll,
    SummaryOverview,
    SummaryDetails,
    SaveReport,
    PreviousStep,
    NextStep,
    DistributionZoom,
    DistributionBins
};
enum Font
{
    Small,
    Body,
    Medium,
    Heading,
    Number,
    SectionTitle,
    SummaryValue,
    FontCount
};
struct PreviewImage
{
    fs::path path;
    int width = 0, height = 0;
    std::vector<DWORD> pixels;
    std::wstring error;
};
struct AppState
{
    HWND window = nullptr;
    std::map<int, HWND> controls;
    std::array<HFONT, FontCount> fonts{};
    HBRUSH white = nullptr;
    double sx = 1, sy = 1, threshold = .85;
    fs::path root, database, algorithm;
    Plan plan;
    std::vector<Result> results, liveResults;
    std::vector<size_t> visible;
    Statistics statistics;
    size_t previewPair = std::numeric_limits<size_t>::max();
    bool previewPinned = false;
    std::array<PreviewImage, 2> previewImages;
    EvaluationTiming timing;
    std::chrono::steady_clock::time_point runStarted;
    double elapsedMilliseconds = 0;
    int filter = 0, chart = 0, page = 0, summaryTab = 0, setupStage = 0;
    bool distributionZoom = true;
    int distributionBins = 20;
    int sortColumn = 0;
    bool sortAscending = true;
    bool dirty = false, running = false, ready = false, hasRun = false;
    std::wstring status = L"준비 완료 · 규칙을 확인하고 비교를 실행하세요.";
    std::thread worker;
    std::mutex mutex;
    std::atomic<bool> cancel{false}, finished{false};
    std::atomic<size_t> completed{0};
    std::wstring workerError;
    ~AppState()
    {
        cancel = true;
        if (worker.joinable())
            worker.join();
        for (auto font : fonts)
            if (font)
                DeleteObject(font);
        if (white)
            DeleteObject(white);
    }
};

// 1. Geometry and drawing helpers. All positions use a 1280 x 884 design canvas.
RECT box(const AppState &s, int x, int y, int w, int h)
{
    return {static_cast<LONG>(x * s.sx), static_cast<LONG>(y * s.sy),
            static_cast<LONG>((x + w) * s.sx), static_cast<LONG>((y + h) * s.sy)};
}
void fill(HDC dc, RECT rect, COLORREF color)
{
    HBRUSH brush = CreateSolidBrush(color);
    FillRect(dc, &rect, brush);
    DeleteObject(brush);
}
void rounded(HDC dc, RECT rect, COLORREF color, COLORREF border, int radius)
{
    HBRUSH brush = CreateSolidBrush(color);
    HPEN pen = CreatePen(PS_SOLID, 1, border);
    auto oldBrush = SelectObject(dc, brush), oldPen = SelectObject(dc, pen);
    RoundRect(dc, rect.left, rect.top, rect.right, rect.bottom, radius, radius);
    SelectObject(dc, oldBrush);
    SelectObject(dc, oldPen);
    DeleteObject(brush);
    DeleteObject(pen);
}
void write(const AppState &s, HDC dc, const std::wstring &value, int x, int y, int w, int h,
           Font font = Body, COLORREF color = kInk,
           UINT flags = DT_LEFT | DT_VCENTER | DT_SINGLELINE | DT_END_ELLIPSIS)
{
    auto previous = SelectObject(dc, s.fonts[font]);
    SetBkMode(dc, TRANSPARENT);
    SetTextColor(dc, color);
    RECT area = box(s, x, y, w, h);
    DrawTextW(dc, value.c_str(), static_cast<int>(value.size()), &area, flags);
    SelectObject(dc, previous);
}
void line(const AppState &s, HDC dc, int x1, int y1, int x2, int y2, COLORREF color, int width = 1)
{
    HPEN pen = CreatePen(PS_SOLID, width, color);
    auto previous = SelectObject(dc, pen);
    MoveToEx(dc, static_cast<int>(x1 * s.sx), static_cast<int>(y1 * s.sy), nullptr);
    LineTo(dc, static_cast<int>(x2 * s.sx), static_cast<int>(y2 * s.sy));
    SelectObject(dc, previous);
    DeleteObject(pen);
}
void dot(const AppState &s, HDC dc, int x, int y, int size, COLORREF color)
{
    HBRUSH brush = CreateSolidBrush(color);
    auto oldBrush = SelectObject(dc, brush), oldPen = SelectObject(dc, GetStockObject(NULL_PEN));
    auto r = box(s, x, y, size, size);
    Ellipse(dc, r.left, r.top, r.right, r.bottom);
    SelectObject(dc, oldBrush);
    SelectObject(dc, oldPen);
    DeleteObject(brush);
}
std::wstring number(double value, int decimals = 3)
{
    if (!std::isfinite(value))
        return L"—";
    std::wostringstream out;
    out << std::fixed << std::setprecision(decimals) << value;
    return out.str();
}
std::wstring percent(double value)
{
    return std::isfinite(value) ? number(value * 100, 1) + L"%" : L"—";
}
std::wstring fromUtf8(const std::string &value)
{
    int n =
        MultiByteToWideChar(CP_UTF8, 0, value.data(), static_cast<int>(value.size()), nullptr, 0);
    std::wstring out(n, L' ');
    if (n)
        MultiByteToWideChar(CP_UTF8, 0, value.data(), static_cast<int>(value.size()), out.data(),
                            n);
    return out;
}
std::wstring text(HWND field)
{
    int length = GetWindowTextLengthW(field);
    std::wstring out(length + 1, L'\0');
    GetWindowTextW(field, out.data(), length + 1);
    out.resize(length);
    return out;
}
int selected(const AppState &s, int id)
{
    return static_cast<int>(SendMessageW(s.controls.at(id), CB_GETCURSEL, 0, 0));
}
void invalidate(AppState &s) { InvalidateRect(s.window, nullptr, FALSE); }

// 2. A small set of native input controls; cards, buttons and graphs are custom drawn.
HWND add(AppState &s, int id, const wchar_t *kind, const wchar_t *value, DWORD style,
         DWORD extended = 0)
{
    HWND control = CreateWindowExW(extended, kind, value, WS_CHILD | WS_VISIBLE | style, 0, 0, 1, 1,
                                   s.window, reinterpret_cast<HMENU>(static_cast<INT_PTR>(id)),
                                   GetModuleHandleW(nullptr), nullptr);
    if (!control)
        throw std::runtime_error("화면 컨트롤을 만들지 못했습니다.");
    s.controls[id] = control;
    SendMessageW(control, WM_SETFONT, reinterpret_cast<WPARAM>(s.fonts[Body]), FALSE);
    return control;
}
void addButton(AppState &s, int id, const wchar_t *title)
{
    add(s, id, L"BUTTON", title, WS_TABSTOP | BS_OWNERDRAW);
}
void addCombo(AppState &s, int id, const std::vector<const wchar_t *> &options, int initial = 0)
{
    HWND c = add(s, id, L"COMBOBOX", L"", WS_TABSTOP | CBS_DROPDOWNLIST | WS_VSCROLL);
    for (auto item : options)
        SendMessageW(c, CB_ADDSTRING, 0, reinterpret_cast<LPARAM>(item));
    SendMessageW(c, CB_SETCURSEL, initial, 0);
}
void makeFonts(AppState &s)
{
    const int heights[]{12, 14, 17, 28, 30, 17, 24};
    double scale = (std::min)(s.sx, s.sy);
    for (int i = 0; i < FontCount; ++i)
    {
        if (s.fonts[i])
            DeleteObject(s.fonts[i]);
        s.fonts[i] = CreateFontW(-static_cast<int>(heights[i] * scale), 0, 0, 0,
                                 i == SectionTitle || i == Heading ? FW_BOLD :
                                 i == Medium || i == Number || i == SummaryValue ? FW_SEMIBOLD : FW_NORMAL,
                                 FALSE, FALSE, FALSE,
                                 DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS,
                                 CLEARTYPE_QUALITY, DEFAULT_PITCH, L"맑은 고딕");
    }
    for (const auto &[id, control] : s.controls)
        SendMessageW(control, WM_SETFONT, reinterpret_cast<WPARAM>(s.fonts[Body]), FALSE);
}
void place(AppState &s, int id, int x, int y, int w, int h)
{
    RECT r = box(s, x, y, w, h);
    MoveWindow(s.controls.at(id), r.left, r.top, r.right - r.left, r.bottom - r.top, TRUE);
}
void updatePageVisibility(AppState &s)
{
    // Controls exist once. Only their page is visible and reachable with Tab.
    for (const auto &[id, control] : s.controls)
    {
        bool visible =
            (id >= NavSettings && id <= NavSummary) || id == PreviousStep || id == NextStep;
        if (s.page >= 2 && s.running && id == RunStop)
            visible = true;
        if (s.page == 0 && s.setupStage == 0)
            visible = visible || id == Db || id == BrowseDb || id == DllPath || id == BrowseDll;
        if (s.page == 0 && s.setupStage == 1)
            visible = visible || id == Registration || id == Genuine || id == Impostor ||
                      id == RandomCount || id == Parallel || id == Generate || id == LoadPairs;
        if (s.page == 1)
            visible = visible || (id >= FilterAll && id <= FilterErrors) || id == PairTable ||
                      id == SavePairs || id == LoadPairs ||
                      (id == EmptyTable && s.visible.empty());
        if (s.page == 4)
            visible = visible || id == SummaryOverview || id == SummaryDetails;
        if (s.page == 2)
            visible = visible || id == ChartDistribution || id == ChartErrors;
        if (s.page == 2 && s.chart == 0 && (id == DistributionZoom || id == DistributionBins))
            visible = true;
        for (auto entry : {std::pair<int, int>{RegistrationIndex, Registration},
                           {GenuineIndex, Genuine},
                           {ImpostorIndex, Impostor}})
            if (id == entry.first)
                visible =
                    s.page == 0 && s.setupStage == 1 && (entry.second == Registration ? selected(s, entry.second) == 2
                                                                 : selected(s, entry.second) == 3);
        ShowWindow(control, visible ? SW_SHOW : SW_HIDE);
    }
}
void updateEnabled(AppState &s)
{
    for (int id :
         {Db, BrowseDb, DllPath, BrowseDll, Registration, Genuine, Impostor, RegistrationIndex,
          GenuineIndex, ImpostorIndex, RandomCount, Generate, Parallel, LoadPairs})
        EnableWindow(s.controls.at(id), !s.running);
    EnableWindow(s.controls.at(Generate), !s.running && !s.database.empty());
    EnableWindow(s.controls.at(SavePairs), !s.running && !s.dirty && !s.plan.pairs.empty());
    EnableWindow(s.controls.at(NextPage), !s.dirty && !s.plan.pairs.empty());
    EnableWindow(s.controls.at(RunStop),
                 s.running || (!s.dirty && !s.plan.pairs.empty() && !s.algorithm.empty()));
    bool random =
        selected(s, Registration) == 1 || selected(s, Genuine) == 2 || selected(s, Impostor) == 2;
    EnableWindow(s.controls.at(RandomCount), !s.running && random);
    EnableWindow(s.controls.at(PreviousStep), s.page > 0 || s.setupStage == 1);
    SetWindowTextW(s.controls.at(PreviousStep),
                   s.page == 0 ? L"← 파일 선택" :
                   s.page == 4 && s.summaryTab == 1 ? L"← 핵심 결과" :
                   s.page == 2 && s.chart == 1 ? L"← 점수 분포" : L"← 이전 단계");
    bool canExport = !s.running && !s.dirty && s.workerError.empty() && s.statistics.completed > 0;
    bool nextEnabled = s.page == 0   ? !s.running && !s.database.empty() && !s.algorithm.empty()
                       : s.page == 1 ? s.running || (!s.dirty && !s.plan.pairs.empty() && !s.algorithm.empty())
                       : s.page == 4 ? canExport
                                     : s.running || s.statistics.completed > 0;
    EnableWindow(s.controls.at(NextStep), nextEnabled);
    const wchar_t *nextLabels[]{L"비교 목록 확인  →", L"인식 성능 보기  →",
                                L"처리 성능 보기  →", L"평가 요약 보기  →", L"보고서 저장  ↓"};
    SetWindowTextW(s.controls.at(NextStep),
                   s.page == 2 && s.chart == 0 ? L"FMR·FNMR·EER  →" :
                   s.page == 4 && s.summaryTab == 0 ? L"상세 지표 보기  →" :
                   s.page == 0 && s.setupStage == 0 ? L"비교 설정  →" :
                   s.page == 1 ? (s.running ? L"비교 중지" :
                       s.statistics.completed > 0 && !s.dirty ? L"인식 성능 보기  →" : L"비교 실행  →") :
                   nextLabels[s.page]);
    SetWindowTextW(s.controls.at(RunStop), s.running ? L"비교 중지" :
                   s.statistics.completed > 0 && !s.dirty ? L"다시 비교" : L"비교 실행  →");
    SetWindowTextW(s.controls.at(LoadPairs), L"비교 목록 불러오기");
    updatePageVisibility(s);
}
void syncPreview(AppState &s);
void layout(AppState &s)
{
    RECT area{};
    GetClientRect(s.window, &area);
    s.sx = area.right / 1280.;
    s.sy = area.bottom / 884.;
    makeFonts(s);
    for (int page = 0; page < 5; ++page)
        place(s, NavSettings + page, 24 + 250 * page, 126, 232, 44);
    place(s, SummaryOverview, 24, 196, 180, 38);
    place(s, SummaryDetails, 216, 196, 180, 38);
    place(s, Db, 104, 374, 488, 36);
    place(s, BrowseDb, 104, 430, 488, 44);
    place(s, DllPath, 688, 374, 488, 36);
    place(s, BrowseDll, 688, 430, 488, 44);
    place(s, Registration, 104, 344, 632, 200);
    place(s, RegistrationIndex, 674, 310, 62, 28);
    place(s, Genuine, 104, 440, 632, 200);
    place(s, GenuineIndex, 674, 406, 62, 28);
    place(s, Impostor, 104, 536, 632, 200);
    place(s, ImpostorIndex, 674, 502, 62, 28);
    place(s, RandomCount, 104, 636, 180, 36);
    place(s, Parallel, 808, 344, 368, 48);
    place(s, Generate, 808, 640, 368, 48);
    place(s, NextPage, 808, 700, 368, 44);
    place(s, PreviousStep, 24, 818, 180, 36);
    place(s, NextStep, 1036, 818, 220, 36);
    if (s.page == 1)
        place(s, RunStop, 1036, 330, 220, 40);
    else
        place(s, RunStop, 824, 818, 196, 36);
    place(s, FilterAll, 492, 382, 60, 40);
    place(s, FilterGenuine, 560, 382, 60, 40);
    place(s, FilterImpostor, 628, 382, 60, 40);
    place(s, FilterErrors, 696, 382, 112, 40);
    place(s, SavePairs, 820, 382, 196, 40);
    if (s.page == 0)
        place(s, LoadPairs, 104, 690, 632, 44);
    else
        place(s, LoadPairs, 1028, 382, 228, 40);
    place(s, PairTable, 492, 444, 764, 304);
    place(s, EmptyTable, 584, 548, 580, 76);
    const int widths[]{70, 70, 40, 48, 124, 54, 50};
    RECT tableArea{};
    GetClientRect(s.controls.at(PairTable), &tableArea);
    const int available =
        (std::max)(100, static_cast<int>(tableArea.right) - GetSystemMetrics(SM_CXVSCROLL) - 4);
    int used = 0;
    for (int i = 0; i < 7; ++i)
    {
        int width = i == 6 ? available - used : available * widths[i] / 456;
        used += width;
        SendMessageW(s.controls.at(PairTable), LVM_SETCOLUMNWIDTH, i, width);
    }
    place(s, ChartDistribution, 24, 196, 604, 40);
    place(s, ChartErrors, 652, 196, 604, 40);
    place(s, DistributionZoom, 170, 750, 184, 28);
    place(s, DistributionBins, 370, 750, 184, 160);
    updateEnabled(s);
    if (s.page == 1) syncPreview(s);
    for (int id : {NavSettings, NavResults, NavRecognition, NavPerformance, NavSummary,
                   ChartDistribution, ChartErrors, SummaryOverview, SummaryDetails})
        InvalidateRect(s.controls.at(id), nullptr, TRUE);
    invalidate(s);
}

int positiveInput(AppState &s, int id, int limit)
{
    auto value = text(s.controls.at(id));
    size_t end = 0;
    long long number = 0;
    try
    {
        number = std::stoll(value, &end);
    }
    catch (...)
    {
        throw std::runtime_error("촬영번호·개수에 정수를 입력하세요.");
    }
    int minimum = 1;
    if (end != value.size() || number < minimum || number > limit)
        throw std::runtime_error("입력 숫자의 범위를 확인하세요.");
    return static_cast<int>(number);
}
Settings settings(AppState &s)
{
    Settings out;
    out.database = s.database;
    out.algorithm = s.algorithm;
    out.registration = static_cast<RegistrationRule>(selected(s, Registration));
    out.genuine = static_cast<ComparisonRule>(selected(s, Genuine));
    out.impostor = static_cast<ComparisonRule>(selected(s, Impostor));
    out.registrationIndex = positiveInput(s, RegistrationIndex, 9999);
    out.genuineIndex = positiveInput(s, GenuineIndex, 9999);
    out.impostorIndex = positiveInput(s, ImpostorIndex, 9999);
    out.randomCount = positiveInput(s, RandomCount, 100000);
    out.seed =
        std::random_device{}() & 0x7fffffffu; // Internal only; CSV stores the exact selected pairs.
    out.parallelism = positiveInput(s, Parallel, 16);
    out.reuseFeatures = false;
    return out;
}
bool failed(const Result &r)
{
    return r.status != Status::Success && r.status != Status::Pending &&
           r.status != Status::Running && r.status != Status::Cancelled;
}
// Only the UI thread decodes previews. Two path-keyed images are reused across paints.
void loadPreviewImage(PreviewImage &preview, const fs::path &path)
{
    if (preview.path == path) return;
    preview = {};
    preview.path = path;
    FingerprintImage image;
    if (!loadFingerprintImage(path.c_str(), image, preview.error)) return;
    const auto format = fingerprint::imageFormat(image.type);
    preview.width = format.width;
    preview.height = format.height;
    preview.pixels.reserve(image.pixels.size());
    for (unsigned char gray : image.pixels)
        preview.pixels.push_back(0xff000000u | (static_cast<DWORD>(gray) * 0x010101u));
}
void syncPreview(AppState &s)
{
    const size_t count = (std::min)(s.plan.pairs.size(), s.results.size());
    if (!count)
    {
        s.previewPair = std::numeric_limits<size_t>::max();
        s.previewImages = {};
        return;
    }
    size_t selected = s.previewPair;
    if (!s.previewPinned || selected >= count)
    {
        selected = 0;
        size_t latest = 0;
        bool foundRunning = false;
        for (size_t i = 0; i < count; ++i)
        {
            const auto &result = s.results[i];
            if (result.completionOrder > latest)
            {
                latest = result.completionOrder;
                selected = i;
            }
            else if (!latest && !foundRunning && result.status == Status::Running)
            {
                selected = i;
                foundRunning = true;
            }
        }
    }
    s.previewPair = selected;
    const auto &pair = s.plan.pairs[selected];
    loadPreviewImage(s.previewImages[0], s.plan.images[pair.registration].path);
    loadPreviewImage(s.previewImages[1], s.plan.images[pair.attempt].path);
}
std::wstring comparisonVerdict(const AppState &s, size_t index)
{
    const auto &result = s.results[index];
    const auto &pair = s.plan.pairs[index];
    if (result.status == Status::Running) return L"비교 중";
    if (result.status == Status::Pending) return L"대기";
    if (result.status == Status::Cancelled) return L"중지";
    if (result.status != Status::Success) return L"처리 실패";
    if ((result.score >= s.threshold) != pair.genuine)
        return pair.genuine ? L"동일 지문 미인식" : L"다른 지문 오인식";
    return pair.genuine ? L"같음 (정상)" : L"다름 (정상)";
}
void refreshTable(AppState &s)
{
    s.visible.clear();
    for (size_t i = 0; i < s.plan.pairs.size(); ++i)
    {
        const auto &p = s.plan.pairs[i];
        const auto &r = s.results[i];
        if (s.filter == 1 && !p.genuine)
            continue;
        if (s.filter == 2 && p.genuine)
            continue;
        if (s.filter == 3 && (!failed(r) && !(r.status == Status::Success &&
                                              ((r.score >= s.threshold) != p.genuine))))
            continue;
        s.visible.push_back(i);
    }
    // Sort only the display indices. Plan order remains the saved execution order.
    std::sort(s.visible.begin(), s.visible.end(),
              [&](size_t a, size_t b)
              {
                  auto key = [&](size_t row)
                  {
                      const auto &pair = s.plan.pairs[row];
                      const auto &first =
                          s.plan.images[s.sortColumn == 0 ? pair.registration : pair.attempt];
                      const auto &second =
                          s.plan.images[s.sortColumn == 0 ? pair.attempt : pair.registration];
                      return std::make_tuple(first.finger, first.impression, second.finger,
                                             second.impression, row);
                  };
                  return s.sortAscending ? key(a) < key(b) : key(b) < key(a);
              });
    HWND header =
        reinterpret_cast<HWND>(SendMessageW(s.controls.at(PairTable), LVM_GETHEADER, 0, 0));
    for (int column = 0; column < 2; ++column)
    {
        HDITEMW item{};
        item.mask = HDI_FORMAT;
        SendMessageW(header, HDM_GETITEMW, column, reinterpret_cast<LPARAM>(&item));
        item.fmt &= ~(HDF_SORTUP | HDF_SORTDOWN);
        if (column == s.sortColumn)
            item.fmt |= s.sortAscending ? HDF_SORTUP : HDF_SORTDOWN;
        SendMessageW(header, HDM_SETITEMW, column, reinterpret_cast<LPARAM>(&item));
    }
    SendMessageW(s.controls.at(PairTable), LVM_SETITEMCOUNT, s.visible.size(), LVSICF_NOSCROLL);
    updatePageVisibility(s);
    InvalidateRect(s.controls.at(PairTable), nullptr, FALSE);
    s.statistics = summarize(s.plan, s.results, s.threshold);
    if (s.page == 1) syncPreview(s);
    invalidate(s);
}
void generate(AppState &s)
{
    auto plan = buildPlan(settings(s));
    s.plan = std::move(plan);
    s.results.assign(s.plan.pairs.size(), {});
    s.hasRun = false;
    s.previewPinned = false;
    s.previewPair = std::numeric_limits<size_t>::max();
    s.previewImages = {};
    s.dirty = false;
    s.filter = 0;
    s.completed = 0;
    s.timing = {};
    s.elapsedMilliseconds = 0;
    s.statistics = {};
    s.status = L"비교 목록을 만들었습니다. 같은 이미지끼리의 비교는 제외했습니다.";
    refreshTable(s);
    updateEnabled(s);
}
void startOrStop(AppState &s)
{
    if (s.running)
    {
        s.cancel = true;
        s.status = L"진행 중인 비교가 끝나면 중지합니다…";
        invalidate(s);
        return;
    }
    if (s.dirty || s.plan.pairs.empty() || s.algorithm.empty())
        return;
    s.plan.settings.algorithm = s.algorithm;
    s.plan.settings.parallelism = positiveInput(s, Parallel, 16);
    s.plan.settings.reuseFeatures = false;
    if (s.worker.joinable())
        s.worker.join();
    s.results.assign(s.plan.pairs.size(), {});
    s.hasRun = false;
    s.previewPinned = false;
    s.previewPair = std::numeric_limits<size_t>::max();
    s.previewImages = {};
    s.liveResults = s.results;
    s.workerError.clear();
    s.cancel = false;
    s.finished = false;
    s.completed = 0;
    s.timing = {};
    s.elapsedMilliseconds = 0;
    s.running = true;
    s.hasRun = true;
    s.runStarted = std::chrono::steady_clock::now();
    s.filter = 0;
    s.status = L"동시 실행 " + std::to_wstring(s.plan.settings.parallelism) +
               L"개 · 등록 준비 후 비교 목록을 평가합니다.";
    refreshTable(s);
    updateEnabled(s);
    for (int id : {ChartDistribution, ChartErrors})
        InvalidateRect(s.controls.at(id), nullptr, TRUE);
    try
    {
        s.worker = std::thread(
            [&s]
            {
                try
                {
                    auto timing = evaluate(
                        s.plan, s.cancel,
                        [&s](size_t row, const Result &result)
                        {
                            {
                                std::lock_guard<std::mutex> guard(s.mutex);
                                s.liveResults[row] = result;
                            }
                            ++s.completed;
                        },
                        [&s](size_t row, int slot)
                        {
                            std::lock_guard<std::mutex> guard(s.mutex);
                            s.liveResults[row].status = Status::Running;
                            s.liveResults[row].worker = slot;
                        });
                    std::lock_guard<std::mutex> guard(s.mutex);
                    s.timing = timing;
                }
                catch (const std::exception &error)
                {
                    std::lock_guard<std::mutex> guard(s.mutex);
                    s.workerError = fromUtf8(error.what());
                }
                s.finished = true;
            });
    }
    catch (...)
    {
        s.running = false;
        s.hasRun = false;
        s.previewPinned = false;
        s.previewPair = std::numeric_limits<size_t>::max();
        s.previewImages = {};
        updateEnabled(s);
        throw;
    }
}
void pollResults(AppState &s)
{
    if (!s.running)
        return;
    {
        std::lock_guard<std::mutex> guard(s.mutex);
        s.results = s.liveResults;
    }
    s.elapsedMilliseconds =
        std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - s.runStarted)
            .count();
    if (s.finished)
    {
        s.worker.join();
        s.running = false;
        if (s.timing.totalMilliseconds > 0)
            s.elapsedMilliseconds = s.timing.totalMilliseconds;
        {
            std::lock_guard<std::mutex> guard(s.mutex);
            s.results = s.liveResults;
        }
        for (auto &result : s.results)
            if (result.status == Status::Pending || result.status == Status::Running)
            {
                if (s.cancel)
                    result.status = Status::Cancelled;
                else if (!s.workerError.empty())
                {
                    result.status = Status::ImageError;
                    result.detail = s.workerError;
                }
            }
        if (!s.workerError.empty())
            s.status = L"실행 오류: " + s.workerError;
        else if (s.cancel)
            s.status = L"비교를 중지했습니다. 그래프는 완료된 비교만 보여 줍니다.";
        else
            s.status = L"비교 완료 · 인식 성능과 평가 요약을 확인하세요.";
        updateEnabled(s);
    }
    refreshTable(s);
    updateEnabled(s); // Includes evaluations that finish before the first timer tick.
}

// 3. Page rendering. All pages read the same plan/results; none owns a second run.
void drawCard(const AppState &s, HDC dc, int x, int y, int w, int h)
{
    rounded(dc, box(s, x, y + 2, w, h), RGB(235, 238, 246), RGB(235, 238, 246), 16);
    rounded(dc, box(s, x, y, w, h), kCard, kBorder, 16);
}
void drawMetric(AppState &s, HDC dc, int index, const std::wstring &label,
                const std::wstring &value, const std::wstring &caption, COLORREF color = kInk)
{
    int x = 24 + index * 312;
    drawCard(s, dc, x, 196, 296, 106);
    write(s, dc, label, x + 20, 207, 256, 24, Body, kMuted);
    write(s, dc, value, x + 20, 235, 256, 36, Number, color);
    write(s, dc, caption, x + 20, 276, 256, 20, Small, kMuted);
}
struct LatencySummary
{
    double mean = NAN, p95 = NAN, throughput = NAN;
    size_t successful = 0;
};
LatencySummary latencySummary(const AppState &s)
{
    LatencySummary summary;
    std::vector<double> times;
    double sum = 0;
    for (const auto &r : s.results)
        if (r.status == Status::Success)
        {
            times.push_back(r.milliseconds);
            sum += r.milliseconds;
        }
    summary.successful = times.size();
    if (!times.empty())
    {
        std::sort(times.begin(), times.end());
        summary.mean = sum / times.size();
        summary.p95 = times[static_cast<size_t>(std::ceil(times.size() * .95)) - 1];
    }
    if (s.elapsedMilliseconds > 0)
        summary.throughput = summary.successful * 1000. / s.elapsedMilliseconds;
    return summary;
}
void drawSetupPage(AppState &s, HDC dc)
{
    // Compact progress rail; only the active pair of setup panels is shown.
    line(s, dc, 352, 222, 400, 222, kBorder);
    for (int stage = 0; stage < 2; ++stage)
    {
        const bool active = s.setupStage == stage;
        const int x = stage == 0 ? 80 : 400;
        rounded(dc, box(s, x, 200, 272, 44), active ? kAccentLight : kBackground,
                active ? kAccentLight : kBorder, 14);
        write(s, dc, stage == 0 ? L"01  파일 선택" : L"02  비교 설정", x + 20, 206,
              232, 32, Body, active ? kAccent : kMuted);
    }
    if (s.setupStage == 0)
    {
        drawCard(s, dc, 80, 272, 536, 292);
        drawCard(s, dc, 664, 272, 536, 292);
        // Code-drawn file icons keep the app portable without external UI assets.
        rounded(dc, box(s, 104, 298, 24, 14), kAccentLight, kAccentLight, 6);
        rounded(dc, box(s, 104, 308, 44, 30), kAccentLight, kAccentLight, 6);
        line(s, dc, 112, 319, 140, 319, kAccent);
        rounded(dc, box(s, 688, 294, 48, 48), kAccentLight, kAccentLight, 12);
        write(s, dc, L"DLL", 688, 300, 48, 36, Small, kAccent,
              DT_CENTER | DT_VCENTER | DT_SINGLELINE);
        write(s, dc, L"데이터 선택", 168, 298, 424, 34, SectionTitle);
        write(s, dc, L"알고리즘 DLL", 752, 298, 424, 34, SectionTitle);
        write(s, dc, std::to_wstring(s.plan.images.size()) + L"장 · " +
              std::to_wstring(s.plan.fingers) + L"개 손가락", 104, 510, 488, 28, Body, kMuted);
        write(s, dc, s.algorithm.empty() ? L"미선택" : s.algorithm.filename().wstring(),
              688, 510, 488, 28, Body, s.algorithm.empty() ? kMuted : kGenuine);
        return;
    }
    drawCard(s, dc, 80, 252, 680, 500);
    drawCard(s, dc, 784, 252, 416, 500);
    rounded(dc, box(s, 104, 272, 36, 32), kAccentLight, kAccentLight, 8);
    write(s, dc, L"3", 104, 272, 36, 32, Body, kAccent,
          DT_CENTER | DT_VCENTER | DT_SINGLELINE);
    write(s, dc, L"비교 목록 규칙", 156, 274, 580, 32, SectionTitle);
    write(s, dc, L"등록 이미지", 104, 310, 546, 28, Body);
    write(s, dc, L"같은 손가락 비교", 104, 406, 546, 28, Body);
    write(s, dc, L"다른 손가락 비교", 104, 502, 546, 28, Body);
    write(s, dc, L"무작위 선택 장수", 104, 602, 632, 28, Body);
    rounded(dc, box(s, 808, 272, 36, 32), kAccentLight, kAccentLight, 8);
    write(s, dc, L"4", 808, 272, 36, 32, Body, kAccent,
          DT_CENTER | DT_VCENTER | DT_SINGLELINE);
    write(s, dc, L"동시 비교 수", 860, 274, 316, 32, SectionTitle);
}
void drawPreviewImage(const AppState &s, HDC dc, const PreviewImage &image,
                      int x, int y, int width, int height)
{
    rounded(dc, box(s, x, y, width, height), RGB(250, 251, 253), kBorder, 10);
    if (image.pixels.empty() || image.width <= 0 || image.height <= 0)
    {
        write(s, dc, image.error.empty() ? L"이미지 없음" : image.error,
              x + 10, y + 10, width - 20, height - 20, Body, kMuted, DT_CENTER | DT_WORDBREAK);
        return;
    }
    const double scale = (std::min)((width - 12.) / image.width, (height - 12.) / image.height);
    const int w = static_cast<int>(image.width * scale), h = static_cast<int>(image.height * scale);
    const RECT target = box(s, x + (width - w) / 2, y + (height - h) / 2, w, h);
    BITMAPINFO info{};
    info.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    info.bmiHeader.biWidth = image.width;
    info.bmiHeader.biHeight = -image.height;
    info.bmiHeader.biPlanes = 1;
    info.bmiHeader.biBitCount = 32;
    info.bmiHeader.biCompression = BI_RGB;
    const int previousMode = SetStretchBltMode(dc, HALFTONE);
    POINT previousOrigin{};
    SetBrushOrgEx(dc, 0, 0, &previousOrigin);
    StretchDIBits(dc, target.left, target.top, target.right - target.left, target.bottom - target.top,
                  0, 0, image.width, image.height, image.pixels.data(), &info, DIB_RGB_COLORS, SRCCOPY);
    SetBrushOrgEx(dc, previousOrigin.x, previousOrigin.y, nullptr);
    SetStretchBltMode(dc, previousMode);
}
void drawResultsPage(AppState &s, HDC dc)
{
    drawCard(s, dc, 24, 196, 604, 106);
    drawCard(s, dc, 652, 196, 604, 106);
    write(s, dc, L"완료 / 전체", 48, 208, 556, 28, Body, kMuted);
    write(s, dc, std::to_wstring(s.statistics.completed) + L" / " +
          std::to_wstring(s.plan.pairs.size()), 48, 246, 556, 40, Number, kAccent);
    write(s, dc, L"전체 경과 시간", 676, 208, 556, 28, Body, kMuted);
    write(s, dc, number(s.elapsedMilliseconds / 1000., 3) + L" 초",
          676, 246, 556, 40, Number);
    const size_t total = s.plan.pairs.size();
    const size_t done = s.hasRun ? (std::min)(s.completed.load(), total) : 0;
    const double ratio = total && !s.dirty ? static_cast<double>(done) / total : 0.;
    const bool matching = done > 0 || std::any_of(s.results.begin(), s.results.end(),
        [](const Result &r) { return r.status == Status::Running; });
    const bool preparing = s.running && !matching;
    std::wstring phase = L"실행 대기";
    COLORREF progressColor = kAccent;
    if (s.dirty) phase = L"비교 목록 변경됨";
    else if (s.running)
        phase = s.cancel ? L"중지 중" : preparing ? L"초기화·등록 준비 중" : L"비교 중";
    else if (s.hasRun)
    {
        if (!s.workerError.empty()) { phase = L"실행 오류"; progressColor = kDanger; }
        else if (s.cancel) { phase = L"비교 중지됨"; progressColor = kMuted; }
        else if (done == total && total)
        {
            phase = s.statistics.failed ? L"비교 종료 · 처리 실패 " +
                std::to_wstring(s.statistics.failed) + L"건" : L"비교 완료";
            progressColor = s.statistics.failed ? kDanger : kGenuine;
        }
        else phase = L"비교 미완료";
    }
    write(s, dc, phase, 24, 314, 980, 28, Body, progressColor);
    write(s, dc, preparing ? L"—" : number(ratio * 100, 1) + L"%",
          1036, 314, 220, 28, Body, kMuted, DT_RIGHT | DT_SINGLELINE | DT_VCENTER);
    rounded(dc, box(s, 24, 350, 1232, 10), kBorder, kBorder, 6);
    if (preparing)
    {
        // Preparation has no progress callback; animate without inventing a percentage.
        const int offset = static_cast<int>(s.elapsedMilliseconds / 8) % (1232 + 180) - 180;
        const int begin = (std::max)(0, offset), end = (std::min)(1232, offset + 180);
        if (end > begin) fill(dc, box(s, 24 + begin, 350, end - begin, 10), progressColor);
    }
    else if (ratio > 0)
        fill(dc, box(s, 24, 350, static_cast<int>(1232 * ratio), 10), progressColor);
    drawCard(s, dc, 24, 382, 448, 406);
    drawCard(s, dc, 492, 434, 764, 354);
    const bool valid = s.previewPair < s.plan.pairs.size() && s.previewPair < s.results.size();
    std::wstring previewTitle = L"1:1 지문 비교";
    if (valid)
        previewTitle = s.previewPinned ? L"선택한 비교" :
            s.results[s.previewPair].completionOrder ? L"최근 완료 비교" : L"현재 비교";
    write(s, dc, previewTitle, 48, 402, 400, 30, SectionTitle);
    std::wstring enrolled = L"등록", attempted = L"비교";
    if (valid)
    {
        const auto &pair = s.plan.pairs[s.previewPair];
        enrolled += L" · " + s.plan.images[pair.registration].path.stem().wstring();
        attempted += L" · " + s.plan.images[pair.attempt].path.stem().wstring();
    }
    write(s, dc, enrolled, 48, 444, 188, 28, Body);
    write(s, dc, attempted, 264, 444, 188, 28, Body);
    drawPreviewImage(s, dc, s.previewImages[0], 48, 476, 188, 196);
    drawPreviewImage(s, dc, s.previewImages[1], 264, 476, 188, 196);
    write(s, dc, L"정합 점수", 48, 698, 188, 28, Body, kMuted);
    write(s, dc, L"판정", 264, 698, 188, 28, Body, kMuted);
    const bool scored = valid && s.results[s.previewPair].status == Status::Success;
    COLORREF verdictColor = kMuted;
    if (valid)
    {
        const auto &result = s.results[s.previewPair];
        if (failed(result)) verdictColor = kDanger;
        else if (scored) verdictColor = (result.score >= s.threshold) ==
            s.plan.pairs[s.previewPair].genuine ? kGenuine : kDanger;
    }
    write(s, dc, scored ? number(s.results[s.previewPair].score) : L"—",
          48, 728, 188, 40, Number, kAccent);
    write(s, dc, valid ? comparisonVerdict(s, s.previewPair) : L"대기",
          264, 734, 188, 30, Medium, verdictColor);
    write(s, dc, std::to_wstring(s.visible.size()) + L"쌍", 516, 760, 716, 22, Body, kMuted);
}

double detAxis(double rate) { return (std::log10((std::max)(1e-4, rate)) + 4) / 4; }

void drawErrorMarkers(const AppState &s, HDC dc, const Statistics &stats, int chart, int left,
                      int top, int right, int bottom)
{
    if (chart == 1 && std::isfinite(stats.eerPoint.threshold))
    {
        const int x =
            left + static_cast<int>((right - left) * (std::min)(1., stats.eerPoint.threshold));
        line(s, dc, x, top, x, bottom, kMuted);
        for (double rate : {stats.eerPoint.fmr, stats.eerPoint.fnmr})
            dot(s, dc, x - 4, bottom - static_cast<int>((bottom - top) * rate) - 4, 8, kAccent);
    }
    if (chart == 2)
    {
        const Statistics::Point points[]{stats.eerPoint, stats.fmr100Point, stats.fmr1000Point};
        const wchar_t *labels[]{L"EER", L"FMR100", L"FMR1000"};
        for (int i = 0; i < 3; ++i)
        {
            const auto &point = points[i];
            if (!std::isfinite(point.threshold))
                continue;
            const int x = left + static_cast<int>((right - left) * detAxis(point.fmr));
            const int y = bottom - static_cast<int>((bottom - top) * detAxis(point.fnmr));
            dot(s, dc, x - 4, y - 4, 8, kAccent);
            write(s, dc, labels[i], (std::min)(x + 6, right - 64),
                  (std::clamp)(y - 16 - 14 * i, top, bottom - 18), 64, 18, Small, kMuted);
        }
    }
}

// Both distribution plots share score bins, display range, and percentage scale.
// They read successful results without changing matching or evaluation rules.
void drawRecognitionPage(AppState &s, HDC dc)
{
    const auto &stats = s.statistics;
    auto legend = [&](int x, int y, COLORREF color, const std::wstring &label, int width)
    {
        dot(s, dc, x, y + 10, 7, color);
        write(s, dc, label, x + 15, y, width, 28, Body, kMuted);
    };
    auto axes = [&](int left, int top, int right, int bottom, double maximum, bool percentage)
    {
        for (int i = 0; i <= 4; ++i)
        {
            int y = bottom - (bottom - top) * i / 4;
            line(s, dc, left, y, right, y, kBorder);
            auto label = number(maximum * i / 4 * (percentage ? 100 : 1), percentage ? 1 : 2);
            write(s, dc, label + (percentage ? L"%" : L""), left - 57, y - 11, 49, 22,
                  Small, kMuted, DT_RIGHT | DT_VCENTER | DT_SINGLELINE);
        }
    };
    auto empty = [&](int left, int right)
    {
        write(s, dc, L"비교 결과 없음", left, 520, right - left, 36, Medium, kMuted,
              DT_CENTER | DT_VCENTER | DT_SINGLELINE);
    };

    if (s.chart == 0)
    {
        drawCard(s, dc, 24, 256, 1232, 532);
        line(s, dc, 762, 274, 762, 728, kBorder);
        write(s, dc, L"점수 분포 · Score distribution", 48, 274, 660, 32, SectionTitle);
        write(s, dc, L"겹침 분포", 796, 274, 436, 32, SectionTitle);
        legend(48, 318, kGenuine, L"같은 손가락 평균", 280);
        write(s, dc, number(stats.genuineMean), 48, 350, 280, 44, Number, kGenuine);
        legend(372, 318, kImpostor, L"다른 손가락 평균", 320);
        write(s, dc, number(stats.impostorMean), 372, 350, 320, 44, Number, kImpostor);
        legend(796, 318, kAccent, L"분포 겹침률", 400);
        const int top = 436, bottom = 688, left = 90, right = 720;

        double xmin = 0, xmax = 1;
        if (s.distributionZoom && (!stats.genuineScores.empty() || !stats.impostorScores.empty()))
        {
            double lo = 1, hi = 0;
            for (const auto *scores : {&stats.genuineScores, &stats.impostorScores})
                if (!scores->empty())
                {
                    lo = (std::min)(lo, scores->front());
                    hi = (std::max)(hi, scores->back());
                }
            const double pad = (std::max)(.025, (hi - lo) * .08);
            xmin = (std::max)(0., std::floor((lo - pad) * 20) / 20);
            xmax = (std::min)(1., std::ceil((hi + pad) * 20) / 20);
        }
        const int dl = 842, dr = 1218;
        const int bins = s.distributionBins;
        const double span = xmax - xmin;
        std::array<size_t, 60> genuine{}, impostor{};
        auto binFor = [&](double score)
        { return (std::clamp)(static_cast<int>((score - xmin) / span * bins), 0, bins - 1); };
        for (double score : stats.genuineScores) ++genuine[binFor(score)];
        for (double score : stats.impostorScores) ++impostor[binFor(score)];
        double ymax = .05;
        // Histogram overlap coefficient: sum of per-bin minimum class proportions.
        // Missing either class means overlap is unavailable, rather than zero.
        double overlapRatio = 0.;
        for (int i = 0; i < bins; ++i)
        {
            const double g = stats.genuineOk ? genuine[i] / static_cast<double>(stats.genuineOk) : 0.;
            const double n = stats.impostorOk ? impostor[i] / static_cast<double>(stats.impostorOk) : 0.;
            ymax = (std::max)(ymax, (std::max)(g, n));
            overlapRatio += (std::min)(g, n);
        }
        if (!stats.genuineOk || !stats.impostorOk)
            overlapRatio = std::numeric_limits<double>::quiet_NaN();
        write(s, dc, percent(overlapRatio), 796, 350, 400, 44, Number, kAccent);
        ymax = (std::min)(1., std::ceil(ymax * 20) / 20);
        axes(left, top, right, bottom, ymax, true);
        axes(dl, top, dr, bottom, ymax, true);
        for (int i = 0; i < bins; ++i)
        {
            // Normalize each class separately; the shared part is min(g, n).
            const double g = stats.genuineOk ? genuine[i] / static_cast<double>(stats.genuineOk) : 0;
            const double n = stats.impostorOk ? impostor[i] / static_cast<double>(stats.impostorOk) : 0;
            const int gh = static_cast<int>((bottom - top) * g / ymax);
            const int nh = static_cast<int>((bottom - top) * n / ymax);
            const int x = left + (right - left) * i / bins;
            const int next = left + (right - left) * (i + 1) / bins;
            const int half = (next - x) / 2;
            // Adjacent class bars preserve both distributions, even in shared bins.
            fill(dc, box(s, x, bottom - gh, (std::max)(1, half - 1), gh), kGenuine);
            fill(dc, box(s, x + half, bottom - nh,
                         (std::max)(1, next - x - half - 1), nh), kImpostor);
            const int ox = dl + (dr - dl) * i / bins;
            const int ow = (std::max)(1, (dr - dl) * (i + 1) / bins - (dr - dl) * i / bins - 1);
            const int overlap = static_cast<int>((bottom - top) * (std::min)(g, n) / ymax);
            fill(dc, box(s, ox, bottom - overlap, ow, overlap), kAccent);
        }
        for (int i = 0; i <= 4; ++i)
        {
            const auto label = number(xmin + span * i / 4, 2);
            write(s, dc, label, left + (right - left) * i / 4 - 24,
                  bottom + 10, 48, 24, Small, kMuted, DT_CENTER | DT_VCENTER | DT_SINGLELINE);
            write(s, dc, label, dl + (dr - dl) * i / 4 - 24,
                  bottom + 10, 48, 24, Small, kMuted, DT_CENTER | DT_VCENTER | DT_SINGLELINE);
        }
        write(s, dc, L"비교 비율 (%)", 48, 406, 200, 24, Small, kMuted);
        write(s, dc, L"겹침 비율 (%)", 796, 406, 200, 24, Small, kMuted);
        write(s, dc, L"정합 점수", 530, 716, 190, 24, Small, kMuted,
              DT_RIGHT | DT_VCENTER | DT_SINGLELINE);
        write(s, dc, L"정합 점수", 1050, 716, 168, 24, Small, kMuted,
              DT_RIGHT | DT_VCENTER | DT_SINGLELINE);
        line(s, dc, 48, 742, 1232, 742, kBorder);
        write(s, dc, L"공통 구간", 48, 750, 110, 28, Body, kMuted);
        if (!stats.genuineOk && !stats.impostorOk)
        {
            empty(left, right);
            empty(dl, dr);
        }
        return;
    }

    drawCard(s, dc, 104, 256, 1072, 532);
    legend(128, 278, kImpostor, L"FMR", 260);
    write(s, dc, percent(stats.fmr), 128, 314, 280, 48, Number, kImpostor);
    legend(474, 278, kGenuine, L"FNMR", 260);
    write(s, dc, percent(stats.fnmr), 474, 314, 280, 48, Number, kGenuine);
    legend(820, 278, kAccent, stats.provisional ? L"잠정 EER" : L"EER", 300);
    write(s, dc, percent(stats.eer), 820, 314, 300, 48, Number, kAccent);
    write(s, dc, L"판정 기준 " + number(s.threshold), 930, 366, 222, 28, Body, kMuted,
          DT_RIGHT | DT_VCENTER | DT_SINGLELINE);
    const int left = 170, top = 436, right = 1130, bottom = 688;
    axes(left, top, right, bottom, 1., true);
    write(s, dc, L"오류율 (%)", 128, 406, 200, 24, Body, kMuted);
    for (int i = 0; i <= 4; ++i)
        write(s, dc, number(i / 4., 2), left + (right - left) * i / 4 - 24,
              bottom + 10, 48, 24, Small, kMuted, DT_CENTER | DT_VCENTER | DT_SINGLELINE);
    write(s, dc, L"판정 기준", 930, 742, 200, 28, Body, kMuted,
          DT_RIGHT | DT_VCENTER | DT_SINGLELINE);
    for (int series = 0; series < 2; ++series)
    {
        HPEN pen = CreatePen(PS_SOLID, 2, series ? kGenuine : kImpostor);
        auto previous = SelectObject(dc, pen);
        bool first = true;
        for (const auto &point : stats.curve)
        {
            const double rate = series ? point.fnmr : point.fmr;
            if (!std::isfinite(point.threshold) || !std::isfinite(rate)) continue;
            const int x = static_cast<int>((left + (right - left) *
                (std::clamp)(point.threshold, 0., 1.)) * s.sx);
            const int y = static_cast<int>((bottom - (bottom - top) * rate) * s.sy);
            if (first) MoveToEx(dc, x, y, nullptr);
            else LineTo(dc, x, y);
            first = false;
        }
        SelectObject(dc, previous);
        DeleteObject(pen);
    }
    // EER is an operating point on these curves, not a third independent curve.
    if (std::isfinite(stats.eer) && std::isfinite(stats.eerPoint.threshold))
    {
        drawErrorMarkers(s, dc, stats, 1, left, top, right, bottom);
        const int x = left + static_cast<int>((right - left) *
            (std::clamp)(stats.eerPoint.threshold, 0., 1.));
        write(s, dc, L"EER 기준 " + number(stats.eerPoint.threshold, 3),
              (std::clamp)(x - 80, left, right - 200), 406, 200, 24, Body, kAccent);
    }
    if (!stats.genuineOk && !stats.impostorOk)
        empty(left, right);
}
void drawPerformancePage(AppState &s, HDC dc)
{
    const auto performance = latencySummary(s);
    const auto timing = s.running ? EvaluationTiming{} : s.timing;
    drawMetric(s, dc, 0, L"전체 경과 시간", number(s.elapsedMilliseconds / 1000., 3) + L" 초", L"");
    drawMetric(s, dc, 1, L"성공 처리량", number(performance.throughput, 1) + L" 쌍/초", L"", kAccent);
    drawMetric(s, dc, 2, L"평균 비교 지연", number(performance.mean, 2) + L" ms", L"");
    drawMetric(s, dc, 3, L"P95 비교 지연", number(performance.p95, 2) + L" ms", L"");
    drawCard(s, dc, 24, 326, 604, 462);
    drawCard(s, dc, 648, 326, 608, 182);
    drawCard(s, dc, 648, 528, 608, 260);
    write(s, dc, L"API 평균 처리 시간", 48, 348, 556, 32, SectionTitle);
    const bool apiReady = !s.running && timing.totalMilliseconds > 0;
    auto average = [&](double total, size_t count)
    { return apiReady && count ? total / count : std::numeric_limits<double>::quiet_NaN(); };
    const double apiMeans[]{average(timing.enrollmentMilliseconds, timing.enrollmentCalls),
        average(timing.attemptMilliseconds, timing.attemptCalls),
        apiReady ? s.statistics.matchMean : std::numeric_limits<double>::quiet_NaN()};
    const wchar_t *apiNames[]{L"등록", L"테스트 특징 추출", L"정합"};
    const COLORREF apiColors[]{kAccent, kGenuine, kImpostor};
    double maximum = 0.;
    for (double value : apiMeans)
        if (std::isfinite(value)) maximum = (std::max)(maximum, value);
    for (int row = 0; row < 3; ++row)
    {
        const int y = 398 + row * 84;
        const double value = apiMeans[row];
        write(s, dc, apiNames[row], 48, y, 330, 30, Body);
        write(s, dc, std::isfinite(value) ? number(value, 3) + L" ms" : L"—",
              378, y, 226, 32, Body, kInk, DT_RIGHT | DT_SINGLELINE | DT_VCENTER);
        rounded(dc, box(s, 48, y + 42, 556, 14), kBackground, kBackground, 6);
        if (maximum > 0 && std::isfinite(value) && value > 0)
        {
            const int width = static_cast<int>(std::lround(556 * value / maximum));
            if (width > 0) fill(dc, box(s, 48, y + 42, width, 14), apiColors[row]);
        }
    }
    line(s, dc, 48, 644, 604, 644, kBorder);
    write(s, dc, L"같은 손가락 평균 정합", 48, 664, 350, 30, Body);
    write(s, dc, apiReady ? number(s.statistics.genuineMatchMean, 3) + L" ms" : L"—",
          398, 664, 206, 30, Body, kInk, DT_RIGHT | DT_SINGLELINE | DT_VCENTER);
    write(s, dc, L"다른 손가락 평균 정합", 48, 722, 350, 30, Body);
    write(s, dc, apiReady ? number(s.statistics.impostorMatchMean, 3) + L" ms" : L"—",
          398, 722, 206, 30, Body, kInk, DT_RIGHT | DT_SINGLELINE | DT_VCENTER);
    write(s, dc, L"실행 단계별 경과 시간", 672, 348, 560, 32, SectionTitle);
    const bool measured = !s.running && timing.totalMilliseconds > 0;
    write(s, dc, L"이미지 읽기·등록 준비", 672, 396, 320, 30, Body);
    write(s, dc, measured ? number(timing.preparationMilliseconds, 1) + L" ms" : L"—",
          992, 396, 240, 30, Body, kInk, DT_RIGHT | DT_SINGLELINE | DT_VCENTER);
    write(s, dc, L"비교 단계", 672, 452, 320, 30, Body);
    write(s, dc, measured ? number(timing.matchingMilliseconds, 1) + L" ms" : L"—",
          992, 452, 240, 30, Body, kInk, DT_RIGHT | DT_SINGLELINE | DT_VCENTER);
    const int slots = static_cast<int>(
        (std::min)(s.plan.pairs.size(), static_cast<size_t>(s.plan.settings.parallelism)));
    write(s, dc, slots > 1 ? L"병렬 작업 현황" : L"순차 작업 현황", 672, 550, 340, 30, SectionTitle);
    write(s, dc, L"동시 " + std::to_wstring(slots) + L"개", 1032, 550, 200, 30, Body, kMuted,
          DT_RIGHT | DT_SINGLELINE | DT_VCENTER);
    for (int slot = 1; slot <= slots; ++slot)
    {
        size_t done = 0;
        bool active = false;
        for (const auto &result : s.results)
        {
            if (result.worker != slot) continue;
            if (result.status == Status::Running) active = true;
            else if (result.completionOrder) ++done;
        }
        const int x = 672 + ((slot - 1) % 4) * 142, y = 596 + ((slot - 1) / 4) * 42;
        rounded(dc, box(s, x, y, 134, 34), active ? kAccentLight : RGB(248, 249, 253), kBorder, 8);
        write(s, dc, L"W" + std::to_wstring(slot) + L" · " +
              (active ? L"진행" : std::to_wstring(done) + L"건"),
              x + 8, y + 3, 118, 28, Body, active ? kAccent : kInk);
    }
    if (!slots) write(s, dc, L"비교 결과 없음", 672, 624, 560, 40, Body, kMuted);
}
void drawThresholdSummary(const AppState &s, HDC dc, const Statistics &stats)
{
    const Statistics::Point points[]{stats.eerPoint, stats.eerWithoutFailuresPoint,
        stats.fmr100Point, stats.fmr1000Point, stats.zeroFmrPoint, stats.zeroFnmrPoint};
    constexpr int left = 88, right = 768, top = 398, bottom = 692;
    double minimum = 1., maximum = 0., peak = 0.;
    bool hasPoint = false;
    for (const auto &point : points)
    {
        if (!std::isfinite(point.threshold)) continue;
        hasPoint = true;
        minimum = (std::min)(minimum, point.threshold);
        maximum = (std::max)(maximum, point.threshold);
        if (std::isfinite(point.fmr)) peak = (std::max)(peak, point.fmr);
        if (std::isfinite(point.fnmr)) peak = (std::max)(peak, point.fnmr);
    }
    const double xmin = hasPoint ? (std::max)(0., std::floor((minimum - .075) * 10) / 10) : 0.;
    const double xmax = hasPoint ? (std::min)(1., std::ceil((maximum + .075) * 10) / 10) : 1.;
    double ymax = 1.;
    if (hasPoint)
        for (double scale : {.04, .08, .10, .20, .40, .60, .80, 1.})
            if (peak * 1.15 <= scale) { ymax = scale; break; }
    auto xAt = [&](double threshold)
    { return left + static_cast<int>((right - left) * (threshold - xmin) / (xmax - xmin)); };
    auto yAt = [&](double rate)
    { return bottom - static_cast<int>((bottom - top) * rate / ymax); };
    drawCard(s, dc, 24, 288, 776, 496);
    write(s, dc, L"임계값에 따른 성능 지표", 48, 308, 728, 32, SectionTitle);
    dot(s, dc, 48, 355, 8, kImpostor);
    write(s, dc, L"FMR", 66, 345, 112, 28, Body, kMuted);
    dot(s, dc, 206, 355, 8, kGenuine);
    write(s, dc, L"FNMR", 224, 345, 112, 28, Body, kMuted);
    dot(s, dc, 390, 355, 8, kAccent);
    write(s, dc, L"평가 지점", 408, 345, 180, 28, Body, kMuted);
    for (int tick = 0; tick <= 4; ++tick)
    {
        const double rate = ymax * tick / 4.;
        const int y = yAt(rate);
        line(s, dc, left, y, right, y, kBorder);
        write(s, dc, number(rate * 100, 1) + L"%", 32, y - 10, 48, 22, Small, kMuted,
              DT_RIGHT | DT_VCENTER | DT_SINGLELINE);
        write(s, dc, number(xmin + (xmax - xmin) * tick / 4., 2),
              left + (right - left) * tick / 4 - 26, bottom + 10, 52, 24, Small, kMuted,
              DT_CENTER | DT_VCENTER | DT_SINGLELINE);
    }
    write(s, dc, L"오류율 (%)", 48, 372, 180, 24, Small, kMuted);
    write(s, dc, L"판정 임계값", 488, 742, 280, 28, Body, kMuted,
          DT_RIGHT | DT_VCENTER | DT_SINGLELINE);
    const int saved = SaveDC(dc);
    if (saved)
    {
        const auto plot = box(s, left, top, right - left + 1, bottom - top + 1);
        IntersectClipRect(dc, plot.left, plot.top, plot.right, plot.bottom);
    }
    for (bool genuine : {false, true})
    {
        const auto pen = CreatePen(PS_SOLID, 2, genuine ? kGenuine : kImpostor);
        const auto previous = SelectObject(dc, pen);
        bool first = true;
        for (const auto &point : stats.curve)
        {
            const double rate = genuine ? point.fnmr : point.fmr;
            if (!std::isfinite(point.threshold) || !std::isfinite(rate)) continue;
            const int x = static_cast<int>(xAt(point.threshold) * s.sx);
            const int y = static_cast<int>(yAt(rate) * s.sy);
            if (first) MoveToEx(dc, x, y, nullptr);
            else LineTo(dc, x, y);
            first = false;
        }
        SelectObject(dc, previous);
        DeleteObject(pen);
    }
    if (saved) RestoreDC(dc, saved);
    const wchar_t *labels[]{L"EER", L"EER*", L"FMR100", L"FMR1000", L"ZeroFMR", L"ZeroFNMR"};
    const double values[]{stats.eer, stats.eerWithoutFailures, stats.fmr100, stats.fmr1000,
                          stats.zeroFmr, stats.zeroFnmr};
    struct PointLabel
    {
        int x, y;
        std::wstring text;
    };
    std::vector<PointLabel> markers;
    for (int i = 0; i < 6; ++i)
    {
        if (!std::isfinite(points[i].threshold) || !std::isfinite(values[i])) continue;
        const int x = (std::clamp)(xAt(points[i].threshold), left, right);
        const int y = (std::clamp)(yAt(values[i]), top, bottom);
        auto same = std::find_if(markers.begin(), markers.end(),
            [&](const PointLabel &marker) { return marker.x == x && marker.y == y; });
        if (same == markers.end()) markers.push_back({x, y, labels[i]});
        else same->text += L" · " + std::wstring(labels[i]);
    }
    std::vector<RECT> placed;
    auto intersects = [](const RECT &a, const RECT &b)
    { return a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top; };
    for (const auto &marker : markers)
    {
        // Measure the real font, then choose a nearby free label position inside the plot.
        SIZE extent{};
        const auto oldFont = SelectObject(dc, s.fonts[Body]);
        GetTextExtentPoint32W(dc, marker.text.c_str(), static_cast<int>(marker.text.size()), &extent);
        SelectObject(dc, oldFont);
        const int width = (std::min)(right - left - 16,
            static_cast<int>(std::ceil(extent.cx / s.sx)) + 20);
        constexpr int height = 30;
        RECT best{};
        double bestCost = std::numeric_limits<double>::infinity();
        for (int ring = 0; ring < 7; ++ring)
            for (int side = 0; side < 4; ++side)
            {
                int x = side == 1 ? marker.x + 16 : side == 2 ? marker.x - width - 16
                                                                          : marker.x - width / 2;
                int y = side == 3 ? marker.y + 16 + ring * 36
                                 : marker.y - height - 16 - ring * 36;
                x = (std::clamp)(x, left + 4, right - width - 4);
                y = (std::clamp)(y, top + 4, bottom - height - 4);
                RECT candidate{x, y, x + width, y + height};
                const int dx = (std::max)({x - marker.x, 0, marker.x - x - width});
                const int dy = (std::max)({y - marker.y, 0, marker.y - y - height});
                double cost = static_cast<double>(dx) * dx + static_cast<double>(dy) * dy;
                for (const auto &other : placed)
                {
                    RECT padded{other.left - 6, other.top - 6, other.right + 6, other.bottom + 6};
                    if (intersects(candidate, padded)) cost += 1000000.;
                }
                for (const auto &point : markers)
                {
                    RECT halo{point.x - 13, point.y - 13, point.x + 13, point.y + 13};
                    if (intersects(candidate, halo)) cost += 1000000.;
                }
                if (cost < bestCost) { bestCost = cost; best = candidate; }
            }
        placed.push_back(best);
        write(s, dc, marker.text, best.left + 10, best.top, width - 20, height,
              Body, kAccent, DT_CENTER | DT_VCENTER | DT_SINGLELINE);
    }
    // Draw larger halos last so nearby labels and curves cannot obscure the measured points.
    for (const auto &marker : markers)
    {
        dot(s, dc, marker.x - 11, marker.y - 11, 22, kAccentLight);
        dot(s, dc, marker.x - 8, marker.y - 8, 16, kCard);
        dot(s, dc, marker.x - 5, marker.y - 5, 10, kAccent);
    }
    if (!std::isfinite(stats.fmr) || !std::isfinite(stats.fnmr))
        write(s, dc, L"같은·다른 손가락 비교 결과 필요", left, 526, right - left, 36,
              Body, kMuted, DT_CENTER | DT_VCENTER | DT_SINGLELINE);
}

void drawSummaryPage(AppState &s, HDC dc)
{
    const auto &stats = s.statistics;
    const auto timing = s.running ? EvaluationTiming{} : s.timing;
    const auto metrics = evaluationMetrics(stats, timing);
    std::wstring scope = s.database.empty() ? L"DB 미선택" : s.database.filename().wstring();
    scope += L" · " + std::to_wstring(stats.completed) + L" / " +
             std::to_wstring(s.plan.pairs.size()) + L"쌍";
    if (stats.provisional) scope += L" · 잠정 결과";
    write(s, dc, scope, 24, 248, 1232, 25, Body, kMuted);
    if (!s.running && !s.workerError.empty())
    {
        drawCard(s, dc, 24, 288, 1232, 400);
        write(s, dc, L"평가 실행 오류", 48, 320, 1184, 40, Heading, kDanger);
        write(s, dc, s.workerError, 48, 385, 1184, 180, Body, kMuted, DT_WORDBREAK);
        return;
    }
    if (s.summaryTab == 0)
    {
        drawThresholdSummary(s, dc, stats);
        const wchar_t *labels[]{L"EER", L"EER*", L"FMR100", L"FMR1000", L"ZeroFMR", L"ZeroFNMR"};
        const wchar_t *notes[]{L"두 오류율 균형 · 처리 실패 포함",
            L"처리 실패를 제외한 등오류율", L"FMR ≤ 1%에서 최소 FNMR",
            L"FMR ≤ 0.1%에서 최소 FNMR", L"FMR = 0에서 최소 FNMR", L"FNMR = 0에서 최소 FMR"};
        for (int i = 0; i < 6; ++i)
        {
            const int y = 288 + i * 84;
            drawCard(s, dc, 824, y, 432, 76);
            write(s, dc, labels[i], 844, y + 7, 160, 28, Body, kMuted);
            write(s, dc, metrics[i].value, 1004, y + 3, 232, 38, SummaryValue, kAccent,
                  DT_RIGHT | DT_VCENTER | DT_SINGLELINE);
            write(s, dc, notes[i], 844, y + 44, 392, 24, Body, kMuted);
        }
        return;
    }
    drawCard(s, dc, 24, 288, 608, 444);
    drawCard(s, dc, 648, 288, 608, 444);
    write(s, dc, L"처리 실패 · 템플릿 · 메모리", 44, 308, 568, 30, SectionTitle);
    write(s, dc, L"API 평균 처리 시간", 668, 308, 568, 30, SectionTitle);
    int l = 0, r = 0;
    for (size_t i = 6; i < metrics.size(); ++i)
    {
        const auto &m = metrics[i];
        const bool right = m.group == L"처리 시간";
        const int x = right ? 668 : 44, y = 352 + (right ? r++ : l++) * 49;
        write(s, dc, m.title, x, y, 390, 28, Body, kInk);
        write(s, dc, m.value, x + 390, y, 178, 28, Body, kInk,
              DT_RIGHT | DT_SINGLELINE | DT_VCENTER);
        if (y < 680) line(s, dc, x, y + 46, x + 568, y + 46, kBorder);
    }
    write(s, dc, L"전체 경과 " + number(s.elapsedMilliseconds / 1000., 3) + L"초",
          668, 650, 568, 30, Body);
    write(s, dc, L"FMR " + percent(stats.fmr) + L" · FNMR " + percent(stats.fnmr) +
          L" · 기준 " + number(s.threshold), 24, 750, 1232, 30, Body, kMuted);
}

void drawDashboard(AppState &s, HDC dc)
{
    RECT client{};
    GetClientRect(s.window, &client);
    fill(dc, client, kBackground);
    fill(dc, box(s, 0, 0, 1280, 108), kCard);
    line(s, dc, 0, 107, 1280, 107, kBorder);
    // Keep page navigation on its own surface above the page content.
    fill(dc, box(s, 0, 108, 1280, 76), kCard);
    line(s, dc, 0, 184, 1280, 184, RGB(211, 216, 230));
    fill(dc, box(s, 24 + 250 * s.page, 181, 232, 3), kAccent);
    const wchar_t *titles[]{L"실험 설정", L"비교 실행 · 결과", L"인식 성능", L"처리 성능",
                            L"평가 요약"};
    write(s, dc, titles[s.page], 24, 20, 804, 38, Heading);
    rounded(dc, box(s, 1001, 27, 255, 48), RGB(235, 247, 241), RGB(235, 247, 241), 12);
    dot(s, dc, 1018, 47, 8, kGenuine);
    write(s, dc, recognitionBackendLabel(s.algorithm), 1034, 30, 211, 42, Small, kGenuine);
    if (s.page == 0)
        drawSetupPage(s, dc);
    else if (s.page == 1)
        drawResultsPage(s, dc);
    else if (s.page == 2)
        drawRecognitionPage(s, dc);
    else if (s.page == 3)
        drawPerformancePage(s, dc);
    else
        drawSummaryPage(s, dc);
    fill(dc, box(s, 0, 808, 1280, 52), kCard);
    line(s, dc, 24, 808, 1256, 808, kBorder);
    const auto stepStatus = L"단계 " + std::to_wstring(s.page + 1) + L" / 5";
    write(s, dc, stepStatus, 228, 821, 780, 28, Body, kMuted);
    dot(s, dc, 28, 872, 6, s.running ? kAccent : kGenuine);
    write(s, dc, s.status, 43, 861, 1195, 22, Small, kMuted);
}

void drawButton(AppState &s, const DRAWITEMSTRUCT &item)
{
    int id = static_cast<int>(item.CtlID);
    bool disabled = (item.itemState & ODS_DISABLED) != 0;
    bool primary = id == NextPage || id == NextStep || id == RunStop;
    const bool pageTab = id >= NavSettings && id <= NavSummary;
    const bool stopping = s.running && (id == RunStop || (id == NextStep && s.page == 1));
    bool active =
        (id >= FilterAll && id <= FilterErrors && id - FilterAll == s.filter) ||
        (id >= ChartDistribution && id <= ChartErrors && id - ChartDistribution == s.chart) ||
        (id >= NavSettings && id <= NavSummary && id - NavSettings == s.page) ||
        (id >= SummaryOverview && id <= SummaryDetails && id - SummaryOverview == s.summaryTab) ||
        (id == DistributionZoom && s.distributionZoom);
    COLORREF bg = primary  ? (stopping ? kDanger : kAccent)
                  : active ? kAccentLight
                           : RGB(248, 249, 253);
    COLORREF fg = primary ? RGB(255, 255, 255) : active ? kAccent : pageTab ? kInk : kMuted;
    if (id == Generate)
    {
        bg = RGB(246, 245, 255);
        fg = kAccent;
    }
    if (disabled)
    {
        bg = RGB(241, 243, 248);
        fg = RGB(172, 180, 195);
    }
    if ((item.itemState & ODS_SELECTED) && !disabled)
        bg = primary ? RGB(72, 60, 195) : RGB(231, 229, 250);
    RECT area = item.rcItem;
    fill(item.hDC, area, kCard);
    InflateRect(&area, -1, -1);
    rounded(item.hDC, area, bg,
            primary  ? bg
            : active ? kAccentLight
                     : kBorder,
            static_cast<int>(9 * (std::min)(s.sx, s.sy)));
    SetBkMode(item.hDC, TRANSPARENT);
    SetTextColor(item.hDC, fg);
    auto previous = SelectObject(item.hDC, s.fonts[pageTab ? SectionTitle : primary ? Medium : Body]);
    auto title = text(item.hwndItem);
    DrawTextW(item.hDC, title.c_str(), -1, &area, DT_CENTER | DT_VCENTER | DT_SINGLELINE);
    if (item.itemState & ODS_FOCUS)
    {
        InflateRect(&area, -4, -4);
        DrawFocusRect(item.hDC, &area);
    }
    SelectObject(item.hDC, previous);
}

// 4. User actions, list contents and selection details.
std::wstring chooseFolder(HWND owner, const fs::path &initial)
{
    IFileOpenDialog *dialog = nullptr;
    if (FAILED(CoCreateInstance(CLSID_FileOpenDialog, nullptr, CLSCTX_INPROC_SERVER,
                                IID_PPV_ARGS(&dialog))))
        return {};
    DWORD options = 0;
    dialog->GetOptions(&options);
    dialog->SetOptions(options | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM);
    dialog->SetTitle(L"한 DB의 TIFF 이미지가 들어 있는 폴더 선택");
    // Resolve the default folder through the Shell API without another link dependency.
    HMODULE shell = LoadLibraryW(L"shell32.dll");
    if (shell)
    {
        using CreateItem = HRESULT(WINAPI *)(PCWSTR, IBindCtx *, REFIID, void **);
        auto createItem =
            reinterpret_cast<CreateItem>(GetProcAddress(shell, "SHCreateItemFromParsingName"));
        IShellItem *folder = nullptr;
        if (createItem &&
            SUCCEEDED(createItem(fs::weakly_canonical(initial).make_preferred().c_str(), nullptr,
                                 IID_PPV_ARGS(&folder))))
        {
            dialog->SetFolder(folder);
            folder->Release();
        }
        FreeLibrary(shell);
    }
    std::wstring result;
    if (SUCCEEDED(dialog->Show(owner)))
    {
        IShellItem *item = nullptr;
        if (SUCCEEDED(dialog->GetResult(&item)))
        {
            PWSTR path = nullptr;
            if (SUCCEEDED(item->GetDisplayName(SIGDN_FILESYSPATH, &path)))
            {
                result = path;
                CoTaskMemFree(path);
            }
            item->Release();
        }
    }
    dialog->Release();
    return result;
}
std::wstring chooseCsv(AppState &s, bool save)
{
    std::array<wchar_t, 32768> file{};
    if (save)
        lstrcpynW(file.data(), L"comparison-pairs.csv", static_cast<int>(file.size()));
    OPENFILENAMEW dialog{};
    dialog.lStructSize = sizeof(dialog);
    dialog.hwndOwner = s.window;
    dialog.lpstrFile = file.data();
    dialog.nMaxFile = static_cast<DWORD>(file.size());
    dialog.lpstrFilter = L"비교 목록 CSV (*.csv)\0*.csv\0\0";
    dialog.lpstrDefExt = L"csv";
    dialog.lpstrTitle = save ? L"전체 비교 쌍과 순서 저장" : L"평가할 비교 쌍 CSV 선택";
    dialog.lpstrInitialDir = s.root.c_str();
    dialog.Flags =
        OFN_NOCHANGEDIR | OFN_PATHMUSTEXIST | (save ? OFN_OVERWRITEPROMPT : OFN_FILEMUSTEXIST);
    bool accepted = save ? GetSaveFileNameW(&dialog) : GetOpenFileNameW(&dialog);
    if (!accepted && CommDlgExtendedError())
        throw std::runtime_error("CSV 파일 선택 창을 열지 못했습니다.");
    return accepted ? file.data() : L"";
}
void useImportedPlan(AppState &s, Plan plan)
{
    const auto config = plan.settings;
    s.ready = false;
    s.database = config.database;
    plan.settings.algorithm = s.algorithm;
    SetWindowTextW(s.controls.at(Db), s.database.c_str());
    SendMessageW(s.controls.at(Registration), CB_SETCURSEL, static_cast<int>(config.registration),
                 0);
    SendMessageW(s.controls.at(Genuine), CB_SETCURSEL, static_cast<int>(config.genuine), 0);
    SendMessageW(s.controls.at(Impostor), CB_SETCURSEL, static_cast<int>(config.impostor), 0);
    for (auto entry : {std::pair<int, unsigned>{RegistrationIndex,
                                                static_cast<unsigned>(config.registrationIndex)},
                       {GenuineIndex, static_cast<unsigned>(config.genuineIndex)},
                       {ImpostorIndex, static_cast<unsigned>(config.impostorIndex)},
                       {RandomCount, static_cast<unsigned>(config.randomCount)},
                       {Parallel, static_cast<unsigned>(config.parallelism)}})
        SetWindowTextW(s.controls.at(entry.first), std::to_wstring(entry.second).c_str());
    plan.settings.reuseFeatures = false;
    s.ready = true;
    s.plan = std::move(plan);
    s.results.assign(s.plan.pairs.size(), {});
    s.hasRun = false;
    s.previewPinned = false;
    s.previewPair = std::numeric_limits<size_t>::max();
    s.previewImages = {};
    s.dirty = false;
    s.filter = 0;
    s.completed = 0;
    s.timing = {};
    s.elapsedMilliseconds = 0;
    s.status = L"CSV에서 " + std::to_wstring(s.plan.pairs.size()) +
               L"쌍을 불러왔습니다. 이 목록만 평가합니다. 병렬 완료 순서는 달라질 수 있습니다.";
    refreshTable(s);
    updateEnabled(s);
}

void markDirty(AppState &s)
{
    s.dirty = true;
    s.status = L"규칙이 변경되었습니다. 목록 만들기를 눌러 적용하세요.";
    updateEnabled(s);
    invalidate(s);
}
std::wstring rowText(AppState &s, size_t row, int column)
{
    if (row >= s.visible.size())
        return {};
    size_t index = s.visible[row];
    const auto &pair = s.plan.pairs[index];
    const auto &r = s.results[index];
    switch (column)
    {
    case 0:
        return s.plan.images[pair.registration].path.stem().wstring();
    case 1:
        return s.plan.images[pair.attempt].path.stem().wstring();
    case 2:
        return pair.genuine ? L"본인" : L"타인";
    case 3:
        return r.status == Status::Success ? number(r.score) : L"—";
    case 4:
        return comparisonVerdict(s, index);
    case 5:
        return r.status == Status::Success ? number(r.milliseconds, 2) : L"—";
    case 6:
        return r.worker ? L"W" + std::to_wstring(r.worker) : L"—";
    }
    return {};
}
void selectionDetail(AppState &s)
{
    int row = static_cast<int>(
        SendMessageW(s.controls.at(PairTable), LVM_GETNEXTITEM, -1, LVNI_SELECTED));
    if (row < 0 || static_cast<size_t>(row) >= s.visible.size())
        return;
    const auto index = s.visible[row];
    s.previewPair = index;
    s.previewPinned = true;
    syncPreview(s);
    const auto &pair = s.plan.pairs[index];
    const auto &r = s.results[index];
    s.status = s.plan.images[pair.registration].path.filename().wstring() + L" → " +
               s.plan.images[pair.attempt].path.filename().wstring() + L"  ·  " +
               rowText(s, row, 2) + L"  ·  " + rowText(s, row, 4);
    if (r.status == Status::Success)
    {
        s.status += pair.genuine ? L"  ·  실제: 같은 손가락" : L"  ·  실제: 다른 손가락";
        s.status += r.score >= s.threshold ? L" / 판정: 같은 지문" : L" / 판정: 다른 지문";
    }
    if (r.cacheHit)
        s.status += L"  ·  특징 재사용";
    else if (r.featureCalled)
        s.status += L"  ·  특징 새 추출";
    if (r.worker)
        s.status += L"  ·  작업 W" + std::to_wstring(r.worker);
    if (r.completionOrder)
        s.status += L"  ·  완료 순서 " + std::to_wstring(r.completionOrder) + L"번";
    if (!r.detail.empty())
        s.status += L"  ·  " + r.detail;
    invalidate(s);
}
struct ReportDialog
{
    ReportOptions options;
    bool word = false;
};

INT_PTR CALLBACK reportDialogProc(HWND dialog, UINT message, WPARAM wParam, LPARAM lParam)
{
    constexpr int firstItem = 100, eer = 110, format = 111;
    const std::array<bool ReportOptions::*, 7> items{
        &ReportOptions::experiment, &ReportOptions::recognition, &ReportOptions::failures,
        &ReportOptions::processing, &ReportOptions::resources,   &ReportOptions::charts,
        &ReportOptions::comparisons};
    if (message == WM_INITDIALOG)
    {
        SetWindowLongPtrW(dialog, DWLP_USER, lParam);
        SetWindowTextW(dialog, L"성능 보고서 내보내기");
        auto add = [&](const wchar_t *type, const wchar_t *label, DWORD style, int id, int x, int y,
                       int width, int height)
        {
            RECT rect{x, y, x + width, y + height};
            MapDialogRect(dialog, &rect);
            HWND control =
                CreateWindowExW(0, type, label, WS_CHILD | WS_VISIBLE | style, rect.left, rect.top,
                                rect.right - rect.left, rect.bottom - rect.top, dialog,
                                reinterpret_cast<HMENU>(static_cast<INT_PTR>(id)),
                                GetModuleHandleW(nullptr), nullptr);
            SendMessageW(control, WM_SETFONT,
                         reinterpret_cast<WPARAM>(GetStockObject(DEFAULT_GUI_FONT)), TRUE);
            return control;
        };
        add(L"STATIC", L"보고서에 포함할 항목", 0, -1, 10, 8, 210, 12);
        const wchar_t *labels[]{L"실험 정보",  L"인식 성능",       L"처리 실패",
                                L"처리 시간",  L"템플릿 · 메모리", L"그래프 및 별도 SVG",
                                L"비교별 결과"};
        for (size_t i = 0; i < items.size(); ++i)
        {
            auto checkbox = add(L"BUTTON", labels[i], WS_TABSTOP | BS_AUTOCHECKBOX,
                                firstItem + static_cast<int>(i), 10 + 114 * (i % 2),
                                24 + 16 * (i / 2), 110, 13);
            SendMessageW(checkbox, BM_SETCHECK, BST_CHECKED, 0);
        }
        auto combo =
            [&](const wchar_t *label, int id, int y, std::initializer_list<const wchar_t *> choices)
        {
            add(L"STATIC", label, 0, -1, 10, y + 2, 65, 12);
            auto control = add(L"COMBOBOX", L"", WS_TABSTOP | CBS_DROPDOWNLIST, id, 77, y, 157, 90);
            for (const auto *choice : choices)
                SendMessageW(control, CB_ADDSTRING, 0, reinterpret_cast<LPARAM>(choice));
            SendMessageW(control, CB_SETCURSEL, 0, 0);
        };
        combo(L"EER 집계 방식", eer, 92, {L"두 방식 모두", L"처리 실패 포함", L"성공한 비교만"});
        combo(L"문서 형식", format, 113, {L"HTML (.html)", L"Microsoft Word 호환 RTF (.rtf)"});
        add(L"BUTTON", L"다음", WS_TABSTOP | BS_DEFPUSHBUTTON, IDOK, 122, 139, 53, 16);
        add(L"BUTTON", L"취소", WS_TABSTOP | BS_PUSHBUTTON, IDCANCEL, 181, 139, 53, 16);
        return TRUE;
    }
    if (message != WM_COMMAND)
        return FALSE;
    switch (LOWORD(wParam))
    {
    case firstItem + 1:
        EnableWindow(GetDlgItem(dialog, eer),
                     IsDlgButtonChecked(dialog, firstItem + 1) == BST_CHECKED);
        return TRUE;
    case IDOK:
    {
        auto &config = *reinterpret_cast<ReportDialog *>(GetWindowLongPtrW(dialog, DWLP_USER));
        bool any = false;
        for (size_t i = 0; i < items.size(); ++i)
        {
            const bool checked =
                IsDlgButtonChecked(dialog, firstItem + static_cast<int>(i)) == BST_CHECKED;
            config.options.*items[i] = checked;
            any |= checked;
        }
        if (!any)
        {
            MessageBoxW(dialog, L"보고서에 포함할 항목을 하나 이상 선택하세요.", L"성능 보고서",
                        MB_OK | MB_ICONINFORMATION);
            return TRUE;
        }
        config.options.eer =
            static_cast<ReportEer>(SendDlgItemMessageW(dialog, eer, CB_GETCURSEL, 0, 0));
        config.word = SendDlgItemMessageW(dialog, format, CB_GETCURSEL, 0, 0) == 1;
        EndDialog(dialog, IDOK);
        return TRUE;
    }
    case IDCANCEL:
        EndDialog(dialog, IDCANCEL);
        return TRUE;
    default:
        return FALSE;
    }
}

bool chooseReportOptions(HWND owner, ReportDialog &config)
{
    struct alignas(DWORD) Template
    {
        DLGTEMPLATE dialog;
        WORD menu = 0, windowClass = 0, title = 0;
    } definition{};
    definition.dialog.style = WS_POPUP | WS_CAPTION | WS_SYSMENU | DS_MODALFRAME | DS_CENTER;
    definition.dialog.cx = 244;
    definition.dialog.cy = 165;
    const auto result =
        DialogBoxIndirectParamW(GetModuleHandleW(nullptr), &definition.dialog, owner,
                                reportDialogProc, reinterpret_cast<LPARAM>(&config));
    if (result == -1)
        throw std::runtime_error("보고서 설정 창을 열지 못했습니다.");
    return result == IDOK;
}

void command(AppState &s, int id, int code)
{
    if (!s.ready)
        return;
    if (code == CBN_SELCHANGE && id == DistributionBins)
    {
        const int choices[]{20, 40, 60};
        int choice = selected(s, DistributionBins);
        if (choice >= 0 && choice < 3)
            s.distributionBins = choices[choice];
        invalidate(s);
        return;
    }
    if (code == CBN_SELCHANGE && (id == Registration || id == Genuine || id == Impostor))
    {
        markDirty(s);
        return;
    }
    if (code == EN_CHANGE &&
        (id == RandomCount || id == RegistrationIndex || id == GenuineIndex || id == ImpostorIndex))
    {
        markDirty(s);
        return;
    }
    if (code != BN_CLICKED)
        return;
    if (id >= FilterAll && id <= FilterErrors)
    {
        s.filter = id - FilterAll;
        refreshTable(s);
        for (int i = FilterAll; i <= FilterErrors; ++i)
            InvalidateRect(s.controls.at(i), nullptr, TRUE);
        return;
    }
    if (id >= NavSettings && id <= NavSummary)
    {
        if (id == NavSummary && s.page != 4)
            s.summaryTab = 0;
        if (id == NavRecognition && s.page != 2)
            s.chart = 0;
        s.page = id - NavSettings;
        layout(s);
        return;
    }
    if (id >= SummaryOverview && id <= SummaryDetails)
    {
        s.summaryTab = id - SummaryOverview;
        updateEnabled(s);
        for (int button = SummaryOverview; button <= SummaryDetails; ++button)
            InvalidateRect(s.controls.at(button), nullptr, TRUE);
        invalidate(s);
        return;
    }
    if (id == PreviousStep)
    {
        if (s.page == 2 && s.chart == 1)
            s.chart = 0;
        else if (s.page == 4 && s.summaryTab == 1)
            s.summaryTab = 0;
        else if (s.page == 0 && s.setupStage == 1)
            s.setupStage = 0;
        else
            s.page = (std::max)(0, s.page - 1);
        layout(s);
        return;
    }
    if (id == NextStep)
    {
        if (s.page == 0 && s.setupStage == 0)
        {
            if (s.database.empty() || s.algorithm.empty())
                return;
            s.setupStage = 1;
            layout(s);
            SetFocus(s.controls.at(Registration));
            return;
        }
        if (s.page == 2 && s.chart == 0)
        {
            s.chart = 1;
            layout(s);
            return;
        }
        if (s.page == 4)
        {
            if (s.summaryTab == 0)
            {
                s.summaryTab = 1;
                layout(s);
                return;
            }
            id = SaveReport;
        }
        else if (s.page == 1)
        {
            if (!s.running && !s.dirty && s.statistics.completed > 0)
            {
                s.page = 2;
                s.chart = 0;
                layout(s);
                return;
            }
            id = RunStop;
        }
        else
        {
            if (s.page == 0 && (s.dirty || s.plan.pairs.empty()))
                generate(s);
            s.page = (std::min)(4, s.page + 1);
            if (s.page == 4) s.summaryTab = 0;
            layout(s);
            return;
        }
    }
    if (id == SaveReport)
    {
        if (s.running || s.dirty || !s.workerError.empty() || !s.statistics.completed)
            return;
        ReportDialog config;
        if (!chooseReportOptions(s.window, config))
            return;
        const auto *extension = config.word ? L"rtf" : L"html";
        std::array<wchar_t, 32768> path{};
        SYSTEMTIME now{};
        GetLocalTime(&now);
        std::wostringstream name;
        name << L"fingerprint-report-" << now.wYear << now.wMonth << now.wDay << L"-" << now.wHour
             << now.wMinute << now.wSecond << L"." << extension;
        lstrcpynW(path.data(), name.str().c_str(), static_cast<int>(path.size()));
        OPENFILENAMEW dialog{};
        dialog.lStructSize = sizeof(dialog);
        dialog.hwndOwner = s.window;
        dialog.lpstrFile = path.data();
        dialog.nMaxFile = static_cast<DWORD>(path.size());
        dialog.lpstrFilter = config.word ? L"Word 호환 RTF (*.rtf)\0*.rtf\0\0"
                                         : L"평가 보고서 HTML (*.html)\0*.html\0\0";
        dialog.lpstrDefExt = extension;
        dialog.lpstrTitle = L"평가 요약·그래프·비교 결과 보고서 저장";
        dialog.lpstrInitialDir = s.root.c_str();
        dialog.Flags = OFN_NOCHANGEDIR | OFN_PATHMUSTEXIST | OFN_OVERWRITEPROMPT;
        if (!GetSaveFileNameW(&dialog))
            return;
        if (CompareStringOrdinal(demo::fs::path(path.data()).extension().c_str(), -1,
                                 (std::wstring(L".") + extension).c_str(), -1, TRUE) != CSTR_EQUAL)
            throw std::runtime_error("선택한 문서 형식과 파일 확장자가 다릅니다.");
        saveEvaluationReport(s.plan, s.results, s.timing, s.threshold, s.elapsedMilliseconds,
                             s.cancel, path.data(), config.options);
        s.status = (config.options.charts ? L"보고서와 별도 SVG 그래프를 저장했습니다. "
                                          : L"보고서를 저장했습니다. ") +
                   std::wstring(path.data());
        invalidate(s);
        return;
    }
    if (id == NextPage)
    {
        s.page = 1;
        layout(s);
        return;
    }
    if (id == DistributionZoom)
    {
        s.distributionZoom = !s.distributionZoom;
        SetWindowTextW(s.controls.at(DistributionZoom),
                       s.distributionZoom ? L"분포 확대 보기" : L"전체 0~1 보기");
        InvalidateRect(s.controls.at(DistributionZoom), nullptr, TRUE);
        invalidate(s);
        return;
    }
    if (id == ChartDistribution || id == ChartErrors)
    {
        s.chart = id - ChartDistribution;
        for (int button : {ChartDistribution, ChartErrors})
            InvalidateRect(s.controls.at(button), nullptr, TRUE);
        updateEnabled(s);
        invalidate(s);
        return;
    }
    if (id == Generate)
    {
        generate(s);
        s.page = 1;
        layout(s);
    }
    else if (id == SavePairs)
    {
        auto file = chooseCsv(s, true);
        if (file.empty())
            return;
        auto plan = s.plan;
        plan.settings.parallelism = positiveInput(s, Parallel, 16);
        plan.settings.reuseFeatures = false;
        savePlan(plan, file);
        s.status = L"전체 " + std::to_wstring(plan.pairs.size()) +
                   L"쌍의 파일 경로와 순서를 저장했습니다: " + file;
        invalidate(s);
    }
    else if (id == LoadPairs)
    {
        auto file = chooseCsv(s, false);
        if (!file.empty())
        {
            auto fallback = s.plan.settings;
            fallback.database = s.database;
            useImportedPlan(s, loadPlan(file, fallback));
            s.page = 1;
            layout(s);
        }
    }
    else if (id == RunStop)
    {
        startOrStop(s);
        // Stay on the comparison page so progress and individual results remain visible.
        layout(s);
    }
    else if (id == BrowseDb)
    {
        auto initial = s.database.empty() ? s.root / L"data/fvc" : s.database;
        if (!fs::is_directory(initial))
            initial = s.root;
        auto path = chooseFolder(s.window, initial);
        if (path.empty())
            return;
        // Build successfully before replacing the current usable DB and results.
        auto candidate = settings(s);
        candidate.database = path;
        auto plan = buildPlan(candidate);
        useImportedPlan(s, std::move(plan));
        s.status = L"새 DB의 비교 목록을 만들었습니다.";
        if (s.page == 0)
        {
            if (!s.database.empty() && !s.algorithm.empty())
                s.setupStage = 1;
            layout(s);
            SetFocus(s.controls.at(s.setupStage == 1 ? Registration : BrowseDll));
        }
    }
    else if (id == BrowseDll)
    {
        std::array<wchar_t, 32768> file{};
        OPENFILENAMEW dialog{};
        dialog.lStructSize = sizeof(dialog);
        dialog.hwndOwner = s.window;
        dialog.lpstrFile = file.data();
        dialog.nMaxFile = static_cast<DWORD>(file.size());
        dialog.lpstrFilter = L"알고리즘 DLL (*.dll)\0*.dll\0\0";
        dialog.lpstrTitle = L"공통 KISA 함수를 제공하는 x64 DLL 선택";
        std::array<wchar_t, 32768> exe{};
        GetModuleFileNameW(nullptr, exe.data(), static_cast<DWORD>(exe.size()));
        auto initial =
            s.algorithm.empty() ? fs::path(exe.data()).parent_path() : s.algorithm.parent_path();
        dialog.lpstrInitialDir = initial.c_str();
        dialog.Flags = OFN_NOCHANGEDIR | OFN_PATHMUSTEXIST | OFN_FILEMUSTEXIST;
        if (!GetOpenFileNameW(&dialog))
            return;
        validateAlgorithm(file.data()); // Commit only after loading and checking all exports.
        s.algorithm = fs::canonical(file.data());
        s.plan.settings.algorithm = s.algorithm;
        SetWindowTextW(s.controls.at(DllPath), s.algorithm.c_str());
        SetWindowTextW(s.controls.at(Parallel), L"1");
        s.results.assign(s.plan.pairs.size(), {});
        s.hasRun = false;
        s.previewPinned = false;
        s.previewPair = std::numeric_limits<size_t>::max();
        s.previewImages = {};
        s.liveResults.clear();
        s.timing = {};
        s.completed = 0;
        s.elapsedMilliseconds = 0;
        s.workerError.clear();
        s.status = L"DLL 연결 확인 완료 · 새 알고리즘으로 비교를 실행하세요. "
                   L"병렬 지원 여부를 "
                   L"확인한 뒤 동시 비교 수를 늘리세요.";
        refreshTable(s);
        updateEnabled(s);
        if (s.page == 0)
        {
            if (!s.database.empty() && !s.algorithm.empty())
                s.setupStage = 1;
            layout(s);
            SetFocus(s.controls.at(s.setupStage == 1 ? Registration : BrowseDb));
        }
    }
}

// 5. Initialization and the Windows event loop.
fs::path findRoot()
{
    std::vector<wchar_t> path(32768);
    GetModuleFileNameW(nullptr, path.data(), static_cast<DWORD>(path.size()));
    fs::path directory = fs::path(path.data()).parent_path();
    for (auto p = directory; !p.empty(); p = p.parent_path())
    {
        if (fs::is_directory(p / L"data" / L"fvc"))
            return p;
        if (p == p.parent_path())
            break;
    }
    return directory;
}
void createControls(AppState &s)
{
    s.white = CreateSolidBrush(kCard);
    makeFonts(s);
    s.root = findRoot();
    add(s, Db, L"EDIT", L"DB 폴더를 선택하세요", ES_READONLY | ES_AUTOHSCROLL, WS_EX_CLIENTEDGE);
    addButton(s, BrowseDb, L"DB 폴더 선택…");
    add(s, DllPath, L"EDIT", L"알고리즘 DLL을 선택하세요", ES_READONLY | ES_AUTOHSCROLL,
        WS_EX_CLIENTEDGE);
    addButton(s, BrowseDll, L"알고리즘 DLL 선택…");
    addCombo(s, Registration,
             {L"첫 번째 촬영본", L"무작위 1장", L"촬영번호 지정", L"모든 촬영본 각각"});
    addCombo(s, Genuine, {L"나머지 촬영본 모두", L"첫 후보 1장", L"무작위 N개", L"촬영번호 지정"});
    addCombo(
        s, Impostor,
        {L"다른 손가락의 모든 촬영본", L"다른 손가락의 첫 촬영본", L"무작위 N개", L"촬영번호 지정"},
        1);
    for (auto input : {std::pair<int, const wchar_t *>{RegistrationIndex, L"1"},
                       {GenuineIndex, L"2"},
                       {ImpostorIndex, L"1"},
                       {RandomCount, L"3"},
                       {Parallel, L"1"}})
        add(s, input.first, L"EDIT", input.second, WS_TABSTOP | ES_AUTOHSCROLL, WS_EX_CLIENTEDGE);
    addButton(s, Generate, L"새 비교 목록 만들기  →");
    addButton(s, RunStop, L"비교 실행  →");
    addButton(s, SavePairs, L"비교 목록 저장");
    addButton(s, LoadPairs, L"비교 목록 불러오기");
    addButton(s, FilterAll, L"전체");
    addButton(s, FilterGenuine, L"본인");
    addButton(s, FilterImpostor, L"타인");
    addButton(s, FilterErrors, L"잘못된 판정");
    addButton(s, DistributionZoom, L"분포 확대 보기");
    addCombo(s, DistributionBins, {L"20개 구간", L"40개 구간", L"60개 구간"});
    addButton(s, ChartDistribution, L"점수 분포 · 겹침 분석");
    addButton(s, ChartErrors, L"FMR · FNMR · EER");
    addButton(s, NavSettings, L"01  실험 설정");
    addButton(s, NavResults, L"02  비교 실행 · 결과");
    addButton(s, NavRecognition, L"03  인식 성능");
    addButton(s, NavPerformance, L"04  처리 성능");
    addButton(s, SummaryOverview, L"핵심 결과");
    addButton(s, SummaryDetails, L"상세 지표");
    addButton(s, NavSummary, L"05  평가 요약");

    addButton(s, PreviousStep, L"← 이전 단계");
    addButton(s, NextStep, L"다음 단계  →");
    addButton(s, NextPage, L"현재 목록으로 이동  →");
    HWND list = add(s, PairTable, WC_LISTVIEWW, L"비교 목록",
                    WS_TABSTOP | LVS_REPORT | LVS_OWNERDATA | LVS_SINGLESEL | LVS_SHOWSELALWAYS, 0);
    SendMessageW(list, CCM_SETUNICODEFORMAT, TRUE, 0);
    SendMessageW(list, LVM_SETEXTENDEDLISTVIEWSTYLE, 0, LVS_EX_FULLROWSELECT | LVS_EX_DOUBLEBUFFER);
    SendMessageW(list, LVM_SETBKCOLOR, 0, kCard);
    SendMessageW(list, LVM_SETTEXTBKCOLOR, 0, CLR_NONE);
    const wchar_t *columns[]{L"등록", L"비교", L"관계", L"점수", L"판정", L"시간 (ms)", L"작업"};
    for (int i = 0; i < 7; ++i)
    {
        LVCOLUMNW c{};
        c.mask = LVCF_TEXT | LVCF_WIDTH | LVCF_FMT;
        c.pszText = const_cast<wchar_t *>(columns[i]);
        c.cx = 80;
        c.fmt = i == 3 || i == 5 ? LVCFMT_RIGHT : LVCFMT_LEFT;
        SendMessageW(list, LVM_INSERTCOLUMNW, i, reinterpret_cast<LPARAM>(&c));
    }
    add(s, EmptyTable, L"STATIC", L"조건에 맞는 비교가 없습니다", SS_OWNERDRAW);
    // Native controls use the Windows Explorer theme; no image assets or extra source files.
    HMODULE theme = LoadLibraryW(L"uxtheme.dll");
    if (theme)
    {
        auto apply = reinterpret_cast<HRESULT(WINAPI *)(HWND, LPCWSTR, LPCWSTR)>(
            GetProcAddress(theme, "SetWindowTheme"));
        if (apply)
            apply(list, L"Explorer", nullptr);
        FreeLibrary(theme);
    }
    s.ready = true;
    layout(s);
    s.status = L"DB 폴더와 알고리즘 DLL을 선택하세요.";
    updateEnabled(s);
}

LRESULT CALLBACK windowProcedure(HWND window, UINT message, WPARAM wParam, LPARAM lParam)
{
    auto *s = reinterpret_cast<AppState *>(GetWindowLongPtrW(window, GWLP_USERDATA));
    try
    {
        switch (message)
        {
        case WM_CREATE:
            s = static_cast<AppState *>(reinterpret_cast<CREATESTRUCTW *>(lParam)->lpCreateParams);
            s->window = window;
            SetWindowLongPtrW(window, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(s));
            createControls(*s);
            SetTimer(window, 1, 80, nullptr);
            return 0;
        case WM_SIZE:
            if (s && s->ready)
                layout(*s);
            return 0;
        case WM_GETMINMAXINFO:
            reinterpret_cast<MINMAXINFO *>(lParam)->ptMinTrackSize = {1080, 720};
            return 0;
        case WM_COMMAND:
            if (s)
                command(*s, LOWORD(wParam), HIWORD(wParam));
            return 0;
        case WM_TIMER:
            if (s)
                pollResults(*s);
            return 0;
        case WM_NOTIFY:
            if (s && reinterpret_cast<NMHDR *>(lParam)->idFrom == PairTable)
            {
                auto *header = reinterpret_cast<NMHDR *>(lParam);
                if (header->code == LVN_COLUMNCLICK)
                {
                    const auto *click = reinterpret_cast<NMLISTVIEW *>(lParam);
                    if (click->iSubItem >= 0 && click->iSubItem <= 1)
                    {
                        s->sortAscending =
                            s->sortColumn == click->iSubItem ? !s->sortAscending : true;
                        s->sortColumn = click->iSubItem;
                        LVITEMW item{};
                        item.stateMask = LVIS_SELECTED | LVIS_FOCUSED;
                        SendMessageW(s->controls.at(PairTable), LVM_SETITEMSTATE, -1,
                                     reinterpret_cast<LPARAM>(&item));
                        refreshTable(*s);
                    }
                    return 0;
                }
                if (header->code == LVN_GETDISPINFOW)
                {
                    auto *item = reinterpret_cast<NMLVDISPINFOW *>(lParam);
                    if (item->item.mask & LVIF_TEXT)
                    {
                        auto value =
                            rowText(*s, static_cast<size_t>(item->item.iItem), item->item.iSubItem);
                        if (item->item.pszText && item->item.cchTextMax > 0)
                            lstrcpynW(item->item.pszText, value.c_str(), item->item.cchTextMax);
                    }
                    return 0;
                }
                if (header->code == LVN_ITEMCHANGED)
                {
                    selectionDetail(*s);
                    return 0;
                }
                if (header->code == NM_CUSTOMDRAW)
                {
                    auto *draw = reinterpret_cast<NMLVCUSTOMDRAW *>(lParam);
                    if (draw->nmcd.dwDrawStage == CDDS_PREPAINT)
                        return CDRF_NOTIFYITEMDRAW;
                    if (draw->nmcd.dwDrawStage == CDDS_ITEMPREPAINT)
                    {
                        draw->clrTextBk = draw->nmcd.dwItemSpec % 2 ? RGB(249, 250, 253) : kCard;
                        draw->clrText = kInk;
                        return CDRF_NOTIFYSUBITEMDRAW;
                    }
                    if (draw->nmcd.dwDrawStage == (CDDS_ITEMPREPAINT | CDDS_SUBITEM))
                    {
                        draw->clrText = kInk;
                        size_t row = draw->nmcd.dwItemSpec;
                        if (row < s->visible.size())
                        {
                            const auto index = s->visible[row];
                            const auto &p = s->plan.pairs[index];
                            const auto &r = s->results[index];
                            if (draw->iSubItem == 2 || draw->iSubItem == 3)
                                draw->clrText = p.genuine ? kGenuine : kImpostor;
                            if (draw->iSubItem == 4)
                                draw->clrText =
                                    failed(r) || (r.status == Status::Success &&
                                                  ((r.score >= s->threshold) != p.genuine))
                                        ? kDanger
                                    : r.status == Status::Pending ? kMuted
                                                                  : kGenuine;
                        }
                        return CDRF_DODEFAULT;
                    }
                }
            }
            break;
        case WM_DRAWITEM:
            if (s)
            {
                const auto &item = *reinterpret_cast<DRAWITEMSTRUCT *>(lParam);
                if (item.CtlID == EmptyTable)
                {
                    fill(item.hDC, item.rcItem, kCard);
                    SetBkMode(item.hDC, TRANSPARENT);
                    SetTextColor(item.hDC, kMuted);
                    auto old = SelectObject(item.hDC, s->fonts[Body]);
                    RECT r = item.rcItem;
                    DrawTextW(item.hDC, L"조건에 맞는 비교가 없습니다", -1, &r,
                              DT_CENTER | DT_VCENTER | DT_SINGLELINE);
                    SelectObject(item.hDC, old);
                }
                else
                    drawButton(*s, item);
                return TRUE;
            }
            break;
        case WM_CTLCOLORSTATIC:
        case WM_CTLCOLOREDIT:
        case WM_CTLCOLORLISTBOX:
            if (s)
            {
                HDC dc = reinterpret_cast<HDC>(wParam);
                SetTextColor(dc, kInk);
                SetBkColor(dc, kCard);
                return reinterpret_cast<LRESULT>(s->white);
            }
            break;
        case WM_ERASEBKGND:
            return TRUE;
        case WM_PAINT:
            if (s)
            {
                PAINTSTRUCT paint{};
                HDC dc = BeginPaint(window, &paint);
                RECT area{};
                GetClientRect(window, &area);
                HDC buffer = CreateCompatibleDC(dc);
                HBITMAP bitmap = CreateCompatibleBitmap(dc, area.right, area.bottom);
                auto old = SelectObject(buffer, bitmap);
                drawDashboard(*s, buffer);
                BitBlt(dc, 0, 0, area.right, area.bottom, buffer, 0, 0, SRCCOPY);
                SelectObject(buffer, old);
                DeleteObject(bitmap);
                DeleteDC(buffer);
                EndPaint(window, &paint);
                return 0;
            }
            break;
        case WM_CLOSE:
            if (s)
                s->cancel = true;
            DestroyWindow(window);
            return 0;
        case WM_DESTROY:
            KillTimer(window, 1);
            PostQuitMessage(0);
            return 0;
        }
    }
    catch (const std::exception &error)
    {
        if (message == WM_CREATE)
        {
            MessageBoxW(window, fromUtf8(error.what()).c_str(), L"데모 초기화",
                        MB_OK | MB_ICONERROR);
            return -1;
        }
        if (s)
        {
            s->status = fromUtf8(error.what());
            invalidate(*s);
        }
        MessageBoxW(window, fromUtf8(error.what()).c_str(), L"설정을 확인하세요",
                    MB_OK | MB_ICONINFORMATION);
    }
    return DefWindowProcW(window, message, wParam, lParam);
}
} // namespace

int runComparisonWindow(HINSTANCE instance, int showCommand)
{
    HMODULE common = LoadLibraryW(L"comctl32.dll");
    if (!common)
        return 1;
    auto initialize = reinterpret_cast<BOOL(WINAPI *)(const INITCOMMONCONTROLSEX *)>(
        GetProcAddress(common, "InitCommonControlsEx"));
    INITCOMMONCONTROLSEX controls{sizeof(controls), ICC_LISTVIEW_CLASSES | ICC_BAR_CLASSES};
    if (!initialize || !initialize(&controls))
    {
        FreeLibrary(common);
        return 1;
    }
    WNDCLASSW type{};
    type.lpfnWndProc = windowProcedure;
    type.hInstance = instance;
    type.lpszClassName = kClassName;
    type.hCursor = LoadCursorW(nullptr, MAKEINTRESOURCEW(32512));
    type.hIcon = LoadIconW(nullptr, MAKEINTRESOURCEW(32512));
    AppState state;
    RECT work{};
    SystemParametersInfoW(SPI_GETWORKAREA, 0, &work, 0);
    RECT bounds{0, 0, 1280, 884};
    constexpr DWORD style = WS_OVERLAPPEDWINDOW | WS_CLIPCHILDREN;
    AdjustWindowRect(&bounds, style, FALSE);
    int w = (std::min)(bounds.right - bounds.left, work.right - work.left),
        h = (std::min)(bounds.bottom - bounds.top, work.bottom - work.top);
    HWND window =
        RegisterClassW(&type)
            ? CreateWindowExW(WS_EX_CONTROLPARENT, kClassName, L"Fingerprint Lab · 지문 비교 데모",
                              style, work.left + (work.right - work.left - w) / 2,
                              work.top + (work.bottom - work.top - h) / 2, w, h, nullptr, nullptr,
                              instance, &state)
            : nullptr;
    if (!window)
    {
        FreeLibrary(common);
        return 1;
    }
    ShowWindow(window, showCommand);
    UpdateWindow(window);
    MSG message{};
    BOOL received;
    while ((received = GetMessageW(&message, nullptr, 0, 0)) > 0)
        if (!IsDialogMessageW(window, &message))
        {
            TranslateMessage(&message);
            DispatchMessageW(&message);
        }
    FreeLibrary(common);
    return received < 0 ? 1 : static_cast<int>(message.wParam);
}
