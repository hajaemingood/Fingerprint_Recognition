#include "fingerprint_image.h"
#include "deepprint_resource.h"
#include "image_format.h"
#include "kisa_api.h"

#include <windows.h>
#include <wincodec.h>
#include <memory>
#include <utility>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cwctype>
#include <map>
#include <random>
#include <set>
#include <stdexcept>
#include <tuple>
#include <fstream>
#include <sstream>
#include <string_view>
#include <array>
#include <iomanip>
#include <mutex>
#include <thread>
#include <exception>
#include <condition_variable>
#include <psapi.h>
#include <cstdint>
#include <new>
#include <type_traits>

namespace
{

struct ReleaseCom
{
    void operator()(IUnknown *object) const { object->Release(); }
};

template <class T> using ComPtr = std::unique_ptr<T, ReleaseCom>;

bool fail(std::wstring &error, const wchar_t *message)
{
    error = message;
    return false;
}

} // namespace

bool loadFingerprintImage(const wchar_t *path, FingerprintImage &image, std::wstring &error)
{
    IWICImagingFactory *factoryRaw = nullptr;
    const HRESULT initialized = CoCreateInstance(CLSID_WICImagingFactory, nullptr,
                                                 CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&factoryRaw));
    if (FAILED(initialized))
    {
        return fail(error, L"Windows 이미지 디코더를 시작할 수 없습니다.");
    }
    const ComPtr<IWICImagingFactory> factory(factoryRaw);

    IWICBitmapDecoder *decoderRaw = nullptr;
    if (FAILED(factory->CreateDecoderFromFilename(path, nullptr, GENERIC_READ,
                                                  WICDecodeMetadataCacheOnDemand, &decoderRaw)))
    {
        return fail(error, L"이미지 파일을 열 수 없습니다.");
    }
    const ComPtr<IWICBitmapDecoder> decoder(decoderRaw);

    GUID container{};
    if (FAILED(decoder->GetContainerFormat(&container)) || container != GUID_ContainerFormatTiff)
    {
        return fail(error, L"TIFF(.tif, .tiff) 파일을 선택하세요.");
    }

    IWICBitmapFrameDecode *frameRaw = nullptr;
    if (FAILED(decoder->GetFrame(0, &frameRaw)))
    {
        return fail(error, L"TIFF의 첫 번째 영상을 읽을 수 없습니다.");
    }
    const ComPtr<IWICBitmapFrameDecode> frame(frameRaw);

    UINT width = 0;
    UINT height = 0;
    if (FAILED(frame->GetSize(&width, &height)))
    {
        return fail(error, L"영상 크기를 읽을 수 없습니다.");
    }
    FingerprintImage decoded;
    for (const int type : {1, 2, 3, 5, 7, 8, 9})
    {
        const auto format = fingerprint::imageFormat(type);
        if (width == static_cast<UINT>(format.width) && height == static_cast<UINT>(format.height))
        {
            decoded.type = type;
            break;
        }
    }
    if (decoded.type == 0)
    {
        return fail(error, L"공통 image_format.h에 정의된 영상 크기가 아닙니다.");
    }

    IWICFormatConverter *converterRaw = nullptr;
    if (FAILED(factory->CreateFormatConverter(&converterRaw)))
    {
        return fail(error, L"회색조 변환기를 시작할 수 없습니다.");
    }
    const ComPtr<IWICFormatConverter> converter(converterRaw);
    if (FAILED(converter->Initialize(frame.get(), GUID_WICPixelFormat8bppGray,
                                     WICBitmapDitherTypeNone, nullptr, 0.0,
                                     WICBitmapPaletteTypeCustom)))
    {
        return fail(error, L"영상을 8비트 회색조로 변환할 수 없습니다.");
    }

    decoded.pixels.resize(width * height);
    if (FAILED(converter->CopyPixels(nullptr, width, width * height, decoded.pixels.data())))
    {
        return fail(error, L"TIFF 픽셀을 읽을 수 없습니다.");
    }
    image = std::move(decoded);
    error.clear();
    return true;
}

namespace demo
{
fs::path findFontAsset(const wchar_t *fileName)
{
    std::vector<wchar_t> modulePath(32768);
    const DWORD size=GetModuleFileNameW(nullptr,modulePath.data(),static_cast<DWORD>(modulePath.size()));
    if(!size || size>=modulePath.size())return {};
    for(auto directory=fs::path(modulePath.data()).parent_path();!directory.empty();directory=directory.parent_path())
    {
        for(const auto &folder:std::array<fs::path,2>{directory/L"fonts",directory/L"app"/L"fonts"})
        {
            const auto candidate=folder/fileName;std::error_code error;
            if(fs::is_regular_file(candidate,error))return candidate;
        }
        if(directory==directory.parent_path())break;
    }
    return {};
}
namespace
{
std::wstring apiError(const wchar_t *stage, int code, const char *message)
{
    // The current DLL returns ASCII messages; convert bounded output for the UI.
    const auto end = std::find(message, message + 256, '\0');
    int count =
        MultiByteToWideChar(CP_ACP, 0, message, static_cast<int>(end - message), nullptr, 0);
    std::wstring detail(count, L' ');
    if (count)
        MultiByteToWideChar(CP_ACP, 0, message, static_cast<int>(end - message), detail.data(),
                            count);
    return std::wstring(stage) + L" 실패 (" + std::to_wstring(code) + L") " + detail;
}
double ratio(size_t count, size_t total)
{
    return total ? static_cast<double>(count) / total : NAN;
}
} // namespace

Plan buildPlan(const Settings &settings)
{
    if (!fs::is_directory(settings.database))
        throw std::runtime_error("테스트 DB 폴더를 선택하세요.");
    if (settings.randomCount < 1 || settings.registrationIndex < 1 || settings.genuineIndex < 1 ||
        settings.impostorIndex < 1 || settings.parallelism < 1 || settings.parallelism > 16)
        throw std::runtime_error("촬영번호와 무작위 개수는 1 이상이어야 합니다.");
    Plan plan;
    plan.settings = settings;
    std::set<std::pair<int, int>> ids;
    for (const auto &file : fs::directory_iterator(settings.database))
    {
        if (!file.is_regular_file())
            continue;
        auto ext = file.path().extension().wstring();
        std::transform(ext.begin(), ext.end(), ext.begin(), ::towlower);
        if (ext != L".tif" && ext != L".tiff")
            continue;
        auto stem = file.path().stem().wstring();
        auto split = stem.find(L'_');
        auto digits = [](const std::wstring &value)
        { return !value.empty() && value.find_first_not_of(L"0123456789") == std::wstring::npos; };
        if (split == std::wstring::npos || !digits(stem.substr(0, split)) ||
            !digits(stem.substr(split + 1)))
            throw std::runtime_error(
                "TIFF 파일명은 손가락번호_촬영번호 형식이어야 합니다. 예: 101_1.tif");
        ImageFile image{fs::weakly_canonical(file.path()), std::stoi(stem.substr(0, split)),
                        std::stoi(stem.substr(split + 1))};
        if (image.finger <= 0 || image.impression <= 0 ||
            !ids.insert({image.finger, image.impression}).second)
            throw std::runtime_error("중복되거나 올바르지 않은 손가락·촬영번호가 있습니다.");
        plan.images.push_back(std::move(image));
    }
    if (plan.images.size() < 2)
        throw std::runtime_error("한 FVC DB의 TIFF 이미지가 두 장 이상 필요합니다.");
    std::sort(plan.images.begin(), plan.images.end(), [](const auto &a, const auto &b)
              { return std::tie(a.finger, a.impression) < std::tie(b.finger, b.impression); });
    std::map<int, std::vector<size_t>> groups;
    for (size_t i = 0; i < plan.images.size(); ++i)
        groups[plan.images[i].finger].push_back(i);
    plan.fingers = groups.size();
    std::mt19937 random(settings.seed);
    std::vector<size_t> registrations;
    for (const auto &[finger, candidates] : groups)
    {
        if (settings.registration == RegistrationRule::All)
            registrations.insert(registrations.end(), candidates.begin(), candidates.end());
        else if (settings.registration == RegistrationRule::First)
            registrations.push_back(candidates.front());
        else if (settings.registration == RegistrationRule::Random)
            registrations.push_back(candidates[std::uniform_int_distribution<size_t>(
                0, candidates.size() - 1)(random)]);
        else
        {
            auto it =
                std::find_if(candidates.begin(), candidates.end(), [&](size_t i)
                             { return plan.images[i].impression == settings.registrationIndex; });
            if (it == candidates.end())
                throw std::runtime_error("일부 손가락에 지정한 등록 촬영번호가 없습니다.");
            registrations.push_back(*it);
        }
    }
    plan.registrations = registrations.size();
    for (size_t registered : registrations)
    {
        for (bool genuine : {true, false})
        {
            auto rule = genuine ? settings.genuine : settings.impostor;
            int index = genuine ? settings.genuineIndex : settings.impostorIndex;
            std::vector<size_t> candidates;
            for (const auto &[finger, group] : groups)
            {
                if ((finger == plan.images[registered].finger) != genuine)
                    continue;
                for (size_t attempt : group)
                {
                    if (attempt == registered)
                        continue;
                    if (rule == ComparisonRule::Impression &&
                        plan.images[attempt].impression != index)
                        continue;
                    candidates.push_back(attempt);
                    if (rule == ComparisonRule::First)
                        break;
                }
            }
            if (rule == ComparisonRule::Random)
            {
                std::shuffle(candidates.begin(), candidates.end(), random);
                if (candidates.size() > static_cast<size_t>(settings.randomCount))
                    candidates.resize(settings.randomCount);
            }
            for (size_t attempt : candidates)
                plan.pairs.push_back({registered, attempt, genuine});
        }
    }
    if (plan.pairs.empty())
        throw std::runtime_error("규칙에 맞는 비교 쌍이 없습니다. 촬영번호를 확인하세요.");
    std::shuffle(plan.pairs.begin(), plan.pairs.end(), random);
    return plan;
}

namespace
{
std::string csvField(const std::string &value)
{
    std::string out = "\"";
    for (char ch : value)
    {
        if (ch == '"')
            out += '"';
        out += ch;
    }
    return out + '"';
}
bool csvRow(std::istream &in, std::vector<std::string> &row)
{
    row.clear();
    std::string field;
    bool quoted = false, closed = false, started = false;
    char ch;
    while (in.get(ch))
    {
        started = true;
        if (quoted)
        {
            if (ch == '"')
            {
                if (in.peek() == '"')
                {
                    in.get();
                    field += '"';
                }
                else
                {
                    quoted = false;
                    closed = true;
                }
            }
            else
                field += ch;
        }
        else if (ch == ',')
        {
            row.push_back(field);
            field.clear();
            closed = false;
        }
        else if (ch == '\r' || ch == '\n')
        {
            if (ch == '\r' && in.peek() == '\n')
                in.get();
            row.push_back(field);
            return true;
        }
        else if (ch == '"' && field.empty() && !closed)
            quoted = true;
        else
        {
            if (closed || ch == '"')
                throw std::runtime_error("CSV 따옴표 형식이 올바르지 않습니다.");
            field += ch;
        }
        if (field.size() > 65536 || row.size() > 16)
            throw std::runtime_error("CSV 필드가 너무 큽니다.");
    }
    if (quoted)
        throw std::runtime_error("CSV의 따옴표가 닫히지 않았습니다.");
    if (started)
        row.push_back(field);
    return started;
}
int csvInteger(const std::string &text, int minimum, int maximum)
{
    size_t end = 0;
    long long value = 0;
    try
    {
        value = std::stoll(text, &end);
    }
    catch (...)
    {
        throw std::runtime_error("CSV 설정의 숫자를 확인하세요.");
    }
    if (end != text.size() || value < minimum || value > maximum)
        throw std::runtime_error("CSV 설정의 숫자 범위를 확인하세요.");
    return static_cast<int>(value);
}
fs::path currentDatabasePath(fs::path path)
{
    if (!fs::exists(path) && path.filename() == L"FVC2002_DB3_B" &&
        path.parent_path().filename() == L"fvc")
    {
        auto renamed = path.parent_path() / L"FVC2002_DB2_B";
        if (fs::is_directory(renamed))
            return renamed;
    }
    return path;
}
ImageFile csvImage(fs::path path)
{
    path = currentDatabasePath(path.parent_path()) / path.filename();
    if (!fs::is_regular_file(path))
        throw std::runtime_error("CSV에 지정한 지문 파일이 없습니다.");
    auto extension = path.extension().wstring();
    std::transform(extension.begin(), extension.end(), extension.begin(), ::towlower);
    if (extension != L".tif" && extension != L".tiff")
        throw std::runtime_error("CSV에는 TIFF 파일만 지정할 수 있습니다.");
    auto name = path.stem().u8string();
    auto underscore = name.find('_');
    auto digits = [](const std::string &value)
    { return !value.empty() && value.find_first_not_of("0123456789") == std::string::npos; };
    if (underscore == std::string::npos || !digits(name.substr(0, underscore)) ||
        !digits(name.substr(underscore + 1)))
        throw std::runtime_error("CSV 파일명은 손가락번호_촬영번호 형식이어야 합니다.");
    return {fs::weakly_canonical(path), csvInteger(name.substr(0, underscore), 1, 2147483647),
            csvInteger(name.substr(underscore + 1), 1, 2147483647)};
}
} // namespace

void savePlan(const Plan &plan, const fs::path &file)
{
    if (plan.pairs.empty())
        throw std::runtime_error("먼저 비교 목록을 만드세요.");
    std::ofstream out(file, std::ios::binary);
    if (!out)
        throw std::runtime_error("비교 목록 저장 파일을 열지 못했습니다.");
    const auto &s = plan.settings;
    out << "\xEF\xBB\xBF" << "#fingerprint_demo,1\r\n";
    if (plan.errorSubset) out << "#purpose,error-replay\r\n";
    auto storedDatabase =
        fs::absolute(s.database).lexically_relative(fs::absolute(file).parent_path());
    if (storedDatabase.empty())
        storedDatabase = fs::absolute(s.database);
    out << "#database," << csvField(storedDatabase.u8string()) << "\r\n";
    out << "#settings," << static_cast<int>(s.registration) << ',' << static_cast<int>(s.genuine)
        << ',' << static_cast<int>(s.impostor) << ',' << s.registrationIndex << ','
        << s.genuineIndex << ',' << s.impostorIndex << ',' << s.randomCount << ',' << s.seed << ','
        << s.parallelism << "\r\n";
    out << "#reuse_features," << (s.reuseFeatures ? 1 : 0) << "\r\n";
    out << "enroll,attempt,relation\r\n";
    // Save the actual directed pairs in display order, not just a random seed.
    for (const auto &p : plan.pairs)
    {
        out << csvField(plan.images.at(p.registration).path.filename().u8string()) << ','
            << csvField(plan.images.at(p.attempt).path.filename().u8string()) << ','
            << (p.genuine ? "genuine" : "impostor") << "\r\n";
    }
    if (!out)
        throw std::runtime_error("비교 목록을 끝까지 저장하지 못했습니다.");
}

Plan loadPlan(const fs::path &file, const Settings &fallback)
{
    std::ifstream in(file, std::ios::binary);
    if (!in)
        throw std::runtime_error("비교 목록 CSV를 열지 못했습니다.");
    // Strip only the optional UTF-8 BOM, before parsing quoted CSV fields.
    char bom[3]{};
    in.read(bom, 3);
    if (in.gcount() != 3 || std::string(bom, 3) != "\xEF\xBB\xBF")
    {
        in.clear();
        in.seekg(0);
    }
    Plan plan;
    plan.settings = fallback;
    plan.sourceFile = fs::absolute(file);
    std::vector<std::string> row;
    bool header = false, databaseMetadata = false;
    std::set<std::pair<size_t, size_t>> seen;
    std::set<int> fingers;
    std::set<size_t> registrations;
    std::map<fs::path, size_t> images;
    std::map<std::pair<int, int>, fs::path> identities;
    fs::path actualDatabase, originalDatabase;
    bool relocatedDatabase = false;
    auto addImage = [&](const std::string &value)
    {
        if (value.empty())
            throw std::runtime_error("CSV에 빈 이미지 경로가 있습니다.");
        auto path = fs::u8path(value);
        if (!path.is_absolute())
            path = plan.settings.database / path;
        if (relocatedDatabase && path.is_absolute() && path.parent_path() == originalDatabase)
            path = plan.settings.database / path.filename();
        auto image = csvImage(path);
        if (actualDatabase.empty())
            actualDatabase = image.path.parent_path();
        if (!fs::equivalent(actualDatabase, image.path.parent_path()))
            throw std::runtime_error("한 CSV에서는 같은 DB 폴더의 지문만 비교하세요.");
        if (databaseMetadata && !fs::equivalent(plan.settings.database, image.path.parent_path()))
            throw std::runtime_error("CSV의 DB 설정과 이미지 경로가 일치하지 않습니다.");
        const auto key = std::make_pair(image.finger, image.impression);
        auto existing = identities.find(key);
        if (existing != identities.end() && !fs::equivalent(existing->second, image.path))
            throw std::runtime_error("같은 손가락·촬영번호에 서로 다른 파일이 지정되어 있습니다.");
        identities[key] = image.path;
        auto existingImage = images.find(image.path);
        if (existingImage != images.end())
            return existingImage->second;
        size_t index = plan.images.size();
        images[image.path] = index;
        fingers.insert(image.finger);
        plan.images.push_back(std::move(image));
        return index;
    };
    while (csvRow(in, row))
    {
        if (row.size() == 1 && row[0].empty())
            continue;
        if (!header && !row.empty() && !row[0].empty() && row[0][0] == '#')
        {
            if (row[0] == "#fingerprint_demo" && (row.size() != 2 || row[1] != "1"))
                throw std::runtime_error("지원하지 않는 비교 목록 버전입니다.");
            if (row[0] == "#database")
            {
                if (row.size() != 2 || row[1].empty())
                    throw std::runtime_error("CSV의 DB 경로가 비어 있습니다.");
                auto path = fs::u8path(row[1]);
                originalDatabase = path;
                plan.settings.database = fs::weakly_canonical(
                    currentDatabasePath(path.is_absolute() ? path : file.parent_path() / path));
                if (!fs::is_directory(plan.settings.database))
                {
                    if (!fs::is_directory(fallback.database) ||
                        fallback.database.filename() != path.filename())
                        throw std::runtime_error(
                            "CSV의 DB를 찾을 수 없습니다. 먼저 같은 이름의 DB 폴더를 선택하세요.");
                    plan.settings.database = fs::canonical(fallback.database);
                    relocatedDatabase = true;
                }
                databaseMetadata = true;
            }
            if (row[0] == "#purpose")
            {
                if (row.size() != 2 || row[1] != "error-replay")
                    throw std::runtime_error("지원하지 않는 부분 평가 목록 유형입니다.");
                plan.errorSubset = true;
            }
            if (row[0] == "#reuse_features")
            {
                if (row.size() != 2)
                    throw std::runtime_error("CSV의 특징 재사용 설정을 확인하세요.");
                plan.settings.reuseFeatures = csvInteger(row[1], 0, 1) != 0;
            }
            if (row[0] == "#settings")
            {
                if (row.size() != 10)
                    throw std::runtime_error("CSV 설정 열의 개수가 올바르지 않습니다.");
                auto &s = plan.settings;
                s.registration = static_cast<RegistrationRule>(csvInteger(row[1], 0, 3));
                s.genuine = static_cast<ComparisonRule>(csvInteger(row[2], 0, 3));
                s.impostor = static_cast<ComparisonRule>(csvInteger(row[3], 0, 3));
                s.registrationIndex = csvInteger(row[4], 1, 9999);
                s.genuineIndex = csvInteger(row[5], 1, 9999);
                s.impostorIndex = csvInteger(row[6], 1, 9999);
                s.randomCount = csvInteger(row[7], 1, 100000);
                s.seed = static_cast<unsigned>(csvInteger(row[8], 0, 2147483647));
                s.parallelism = csvInteger(row[9], 1, 16);
            }
            continue;
        }
        if (!header)
        {
            if (row != std::vector<std::string>{"enroll", "attempt", "relation"})
                throw std::runtime_error(
                    "CSV 첫 데이터 행은 enroll,attempt,relation 이어야 합니다.");
            header = true;
            continue;
        }
        if (row.size() != 3 || (row[2] != "genuine" && row[2] != "impostor"))
            throw std::runtime_error(
                "CSV 행은 등록 경로, 비교 경로, genuine 또는 impostor 이어야 합니다.");
        size_t registration = addImage(row[0]), attempt = addImage(row[1]);
        if (registration == attempt ||
            fs::equivalent(plan.images[registration].path, plan.images[attempt].path))
            throw std::runtime_error("동일 이미지끼리의 비교는 허용하지 않습니다.");
        bool genuine = plan.images[registration].finger == plan.images[attempt].finger;
        if (genuine != (row[2] == "genuine"))
            throw std::runtime_error("CSV의 본인·타인 표기가 실제 손가락 번호와 다릅니다.");
        if (!seen.insert({registration, attempt}).second)
            throw std::runtime_error("CSV에 동일한 방향의 비교 쌍이 중복되어 있습니다.");
        if (plan.pairs.size() >= 1000000)
            throw std::runtime_error("CSV 비교 목록은 100만 쌍 이하로 작성하세요.");
        plan.pairs.push_back({registration, attempt, genuine});
        registrations.insert(registration);
    }
    if (plan.pairs.empty())
        throw std::runtime_error("CSV에 실행할 비교 쌍이 없습니다.");
    plan.settings.database = actualDatabase;
    plan.registrations = registrations.size();
    plan.fingers = fingers.size();
    return plan; // Do not shuffle or regenerate an imported list.
}

EvaluationIssue evaluationIssue(const Pair &pair, const Result &result, double threshold)
{
    switch (result.status)
    {
    case Status::Pending: case Status::Running: case Status::Cancelled: case Status::Aborted:
        return EvaluationIssue::None;
    case Status::Success:
        if (!std::isfinite(result.score)) return EvaluationIssue::ProcessingFailure;
        if ((result.score >= threshold) == pair.genuine) return EvaluationIssue::None;
        return pair.genuine ? EvaluationIssue::FalseNonMatch : EvaluationIssue::FalseMatch;
    default: return EvaluationIssue::ProcessingFailure;
    }
}
const wchar_t *issueLabel(EvaluationIssue issue)
{
    switch (issue)
    {
    case EvaluationIssue::FalseMatch: return L"다른 손가락 오인식";
    case EvaluationIssue::FalseNonMatch: return L"동일 손가락 미인식";
    case EvaluationIssue::ProcessingFailure: return L"처리 실패";
    default: return L"정상";
    }
}
Plan subsetPlan(const Plan &source, const std::vector<size_t> &rows)
{
    if (rows.empty()) throw std::runtime_error("재평가할 비교 쌍을 하나 이상 선택하세요.");
    Plan selected = source;
    selected.pairs.clear(); selected.sourceFile.clear();
    selected.singlePair = false; selected.errorSubset = true;
    std::set<size_t> registrations, seen;
    std::set<int> fingers;
    for (size_t index : rows)
    {
        if (index >= source.pairs.size() || !seen.insert(index).second)
            throw std::runtime_error("선택한 비교 쌍의 번호가 올바르지 않습니다.");
        const auto &pair = source.pairs[index];
        selected.pairs.push_back(pair);
        registrations.insert(pair.registration);
        fingers.insert(source.images.at(pair.registration).finger);
        fingers.insert(source.images.at(pair.attempt).finger);
    }
    selected.registrations = registrations.size(); selected.fingers = fingers.size();
    return selected;
}

Plan buildPairPlan(const Settings &settings, const fs::path &registration, const fs::path &attempt)
{
    auto enrolled = csvImage(registration), tested = csvImage(attempt);
    if (fs::equivalent(enrolled.path, tested.path))
        throw std::runtime_error("서로 다른 두 지문 이미지를 선택하세요.");
    if (!fs::equivalent(enrolled.path.parent_path(), tested.path.parent_path()))
        throw std::runtime_error("같은 DB 폴더의 두 이미지를 선택하세요.");
    if (enrolled.finger == tested.finger && enrolled.impression == tested.impression)
        throw std::runtime_error("같은 촬영본을 두 번 선택할 수 없습니다.");
    Plan plan;
    plan.settings = settings;
    plan.settings.database = enrolled.path.parent_path();
    plan.settings.parallelism = 1;
    plan.singlePair = true;
    const bool genuine = enrolled.finger == tested.finger;
    plan.images = {std::move(enrolled), std::move(tested)};
    plan.pairs.push_back({0, 1, genuine});
    plan.fingers = genuine ? 1 : 2;
    plan.registrations = 1;
    return plan;
}

namespace
{
// Versioned, pointer-free IPC shared only with an app-owned worker process.
constexpr DWORD workerMagic = 0x46505733;
constexpr size_t maxWorkerRows = 1000000;
struct alignas(8) SharedCall
{
    volatile LONG active;
    volatile LONG kind;
    volatile LONG row; // original pair index + 1, or 0 for loading/enrollment
    alignas(8) volatile LONG64 started;
};
struct SharedResult
{
    volatile LONG ready; // 0 pending, 1 started, 2 immutable result published
    LONG worker;
    LONG status;
    LONG flags;
    std::uint64_t order;
    double score, milliseconds, featureMilliseconds, matchMilliseconds;
    wchar_t detail[384];
};
struct SharedEvaluation
{
    DWORD magic, version;
    std::uint64_t count, imageCount;
    volatile LONG cancel, done, failed, outputErrors;
    alignas(8) volatile LONG64 started, matchingStarted;
    SharedCall calls[17];
    EvaluationTiming timing;
    wchar_t error[512];
};
static_assert(std::is_trivially_copyable<EvaluationTiming>::value, "IPC timing must stay pointer-free");
// Per-image registration journal, published before and after enrollment calls.
// 0 unused, 1 in flight, 2 OK, 3 FAIL, 4 timeout, 5 crash, 6 invalid output, 7 image error, 8 cancelled.
volatile LONG *registrationJournal(SharedEvaluation *shared)
{
    return reinterpret_cast<volatile LONG *>(reinterpret_cast<unsigned char *>(shared) +
        sizeof(SharedEvaluation) + static_cast<size_t>(shared->count) * sizeof(SharedResult));
}
SharedEvaluation *workerState = nullptr; // set only in hidden worker mode
thread_local int workerSlot = 0;
thread_local LONG workerRow = 0;
struct CallWatch
{
    SharedCall *call = nullptr;
    explicit CallWatch(LONG kind)
    {
        if (!workerState) return;
        call = &workerState->calls[workerSlot];
        InterlockedExchange(&call->active, 0);
        call->kind = kind;
        call->row = workerRow;
        InterlockedExchange64(&call->started, static_cast<LONG64>(GetTickCount64()));
        InterlockedExchange(&call->active, 1);
    }
    ~CallWatch() { if (call) InterlockedExchange(&call->active, 0); }
};
void checkpoint(const EvaluationTiming &timing)
{
    if (workerState) workerState->timing = timing;
}
struct NativeHandle
{
    HANDLE value = nullptr;
    NativeHandle() = default;
    explicit NativeHandle(HANDLE handle) : value(handle) {}
    NativeHandle(const NativeHandle &) = delete;
    NativeHandle &operator=(const NativeHandle &) = delete;
    ~NativeHandle() { if (value && value != INVALID_HANDLE_VALUE) CloseHandle(value); }
};
std::wstring mappingName(const fs::path &directory)
{
    return L"Local\\FingerprintLabWorker_" + directory.filename().wstring();
}
template<class T> void writePod(std::ofstream &out, const T &value)
{
    static_assert(std::is_trivially_copyable<T>::value, "binary field");
    out.write(reinterpret_cast<const char *>(&value), sizeof(value));
    if (!out) throw std::runtime_error("평가 작업 입력을 저장하지 못했습니다.");
}
template<class T> T readPod(std::ifstream &in)
{
    T value{};
    in.read(reinterpret_cast<char *>(&value), sizeof(value));
    if (!in) throw std::runtime_error("평가 작업 입력이 잘렸습니다.");
    return value;
}
void writeWorkerPath(std::ofstream &out, const fs::path &path)
{
    const auto value = fs::absolute(path).wstring();
    writePod(out, static_cast<std::uint32_t>(value.size()));
    out.write(reinterpret_cast<const char *>(value.data()), value.size() * sizeof(wchar_t));
    if (!out) throw std::runtime_error("평가 작업 경로 저장 실패");
}
fs::path readWorkerPath(std::ifstream &in)
{
    const auto length = readPod<std::uint32_t>(in);
    if (!length || length > 32768) throw std::runtime_error("평가 작업 경로 길이 오류");
    std::wstring path(length, L'\0');
    in.read(reinterpret_cast<char *>(path.data()), length * sizeof(wchar_t));
    if (!in || path.find(L'\0') != std::wstring::npos) throw std::runtime_error("평가 작업 경로 오류");
    return fs::path(path);
}
void writeWorkerPlan(const Plan &plan, const fs::path &file)
{
    std::ofstream out(file, std::ios::binary | std::ios::trunc);
    writePod(out, workerMagic);
    writeWorkerPath(out, plan.settings.database);
    writeWorkerPath(out, plan.settings.algorithm);
    writeWorkerPath(out, plan.settings.algorithmOutput);
    const auto &s = plan.settings;
    for (int value : {static_cast<int>(s.registration), static_cast<int>(s.genuine),
                     static_cast<int>(s.impostor), s.registrationIndex, s.genuineIndex,
                     s.impostorIndex, s.randomCount, s.parallelism, s.reuseFeatures ? 1 : 0})
        writePod(out, value);
    writePod(out, s.seed);
    writePod(out, static_cast<std::uint64_t>(plan.fingers));
    writePod(out, static_cast<std::uint64_t>(plan.registrations));
    writePod(out, static_cast<std::uint64_t>(plan.images.size()));
    for (const auto &image : plan.images)
    {
        writeWorkerPath(out, image.path);
        writePod(out, image.finger);
        writePod(out, image.impression);
    }
    writePod(out, static_cast<std::uint64_t>(plan.pairs.size()));
    for (const auto &pair : plan.pairs)
    {
        writePod(out, static_cast<std::uint64_t>(pair.registration));
        writePod(out, static_cast<std::uint64_t>(pair.attempt));
        writePod(out, static_cast<std::uint32_t>(pair.genuine));
    }
}
Plan readWorkerPlan(const fs::path &file)
{
    std::ifstream in(file, std::ios::binary);
    if (readPod<DWORD>(in) != workerMagic) throw std::runtime_error("평가 작업 버전 오류");
    Plan plan;
    auto &s = plan.settings;
    s.database = readWorkerPath(in);
    s.algorithm = readWorkerPath(in);
    s.algorithmOutput = readWorkerPath(in);
    const int registration = readPod<int>(in), genuine = readPod<int>(in), impostor = readPod<int>(in);
    if (registration < 0 || registration > 3 || genuine < 0 || genuine > 3 || impostor < 0 || impostor > 3)
        throw std::runtime_error("평가 선택 규칙 오류");
    s.registration = static_cast<RegistrationRule>(registration);
    s.genuine = static_cast<ComparisonRule>(genuine);
    s.impostor = static_cast<ComparisonRule>(impostor);
    s.registrationIndex = readPod<int>(in);
    s.genuineIndex = readPod<int>(in);
    s.impostorIndex = readPod<int>(in);
    s.randomCount = readPod<int>(in);
    s.parallelism = readPod<int>(in);
    s.reuseFeatures = readPod<int>(in) != 0;
    s.seed = readPod<unsigned>(in);
    plan.fingers = static_cast<size_t>(readPod<std::uint64_t>(in));
    plan.registrations = static_cast<size_t>(readPod<std::uint64_t>(in));
    const auto images = readPod<std::uint64_t>(in);
    if (!images || images > maxWorkerRows * 2) throw std::runtime_error("평가 이미지 개수 오류");
    for (std::uint64_t i = 0; i < images; ++i)
    {
        ImageFile image;
        image.path = readWorkerPath(in);
        image.finger = readPod<int>(in);
        image.impression = readPod<int>(in);
        plan.images.push_back(std::move(image));
    }
    const auto pairs = readPod<std::uint64_t>(in);
    if (!pairs || pairs > maxWorkerRows) throw std::runtime_error("평가 쌍 개수 오류");
    for (std::uint64_t i = 0; i < pairs; ++i)
    {
        const auto registrationIndex = readPod<std::uint64_t>(in), attempt = readPod<std::uint64_t>(in);
        const auto genuineFlag = readPod<std::uint32_t>(in);
        if (registrationIndex >= images || attempt >= images || genuineFlag > 1 || registrationIndex == attempt)
            throw std::runtime_error("평가 쌍 참조 오류");
        plan.pairs.push_back({static_cast<size_t>(registrationIndex), static_cast<size_t>(attempt), genuineFlag != 0});
    }
    return plan;
}
fs::path backendDirectory()
{
    std::wstring path(32768, L'\0');
    DWORD length = GetModuleFileNameW(nullptr, path.data(), static_cast<DWORD>(path.size()));
    if (!length || length >= path.size())
        throw std::runtime_error("실행 파일 위치를 확인할 수 없습니다.");
    path.resize(length);
    return fs::path(path).parent_path();
}
#ifdef FINGERPRINT_DYNAMIC_BACKEND
// Inspect the model resource without executing the DLL or reading its weights into a string.
bool hasEmbeddedDeepPrintModel(const fs::path &source)
{
    HMODULE module = LoadLibraryExW(source.c_str(), nullptr,
                                    LOAD_LIBRARY_AS_DATAFILE | LOAD_LIBRARY_AS_IMAGE_RESOURCE);
    if (!module)
        return false;
    bool found = FindResource(module, TEXT(DEEPPRINT_MODEL_RESOURCE_NAME), RT_RCDATA) != nullptr;
    FreeLibrary(module);
    return found;
}

fs::path prepareBackend(const fs::path &selected)
{
    const auto source = fs::weakly_canonical(selected);
    const auto originalFolder = source.parent_path();
    std::vector<fs::path> required{L"onnxruntime.dll"};
    if (!hasEmbeddedDeepPrintModel(source))
    {
        // Older DeepPrint DLLs reference a separate model by its ASCII or UTF-16 name.
        std::ifstream input(source, std::ios::binary);
        if (!input)
            throw std::runtime_error("선택한 DLL 파일을 읽을 수 없습니다.");
        const std::string contents((std::istreambuf_iterator<char>(input)), {});
        const std::wstring modelName = L"deepprint_texminu_512.onnx";
        const std::string wideMarker(reinterpret_cast<const char *>(modelName.data()),
                                     modelName.size() * sizeof(wchar_t));
        if (contents.find("deepprint_texminu_512.onnx") == std::string::npos &&
            contents.find(wideMarker) == std::string::npos)
            return source; // Other KISA algorithms keep their own dependency layout.
        required.emplace_back(modelName);
    }
    const auto appFolder = backendDirectory();
    std::vector<fs::path> assets;
    bool needsFallback = false;
    for (const auto &name : required)
    {
        auto asset = originalFolder / name;
        if (!fs::is_regular_file(asset))
        {
            asset = appFolder / name;
            needsFallback = true;
        }
        if (!fs::is_regular_file(asset))
            throw std::runtime_error("DeepPrint 실행에 필요한 파일을 DLL 또는 실행 파일 폴더에 준비하세요: " +
                                     name.u8string());
        assets.push_back(asset);
    }
    if (!needsFallback)
        return source;
    // Include adjacent DLL dependencies as well as the known model/runtime.
    for (const auto &entry : fs::directory_iterator(originalFolder))
    {
        auto extension = entry.path().extension().wstring();
        std::transform(extension.begin(), extension.end(), extension.begin(), ::towlower);
        if (entry.is_regular_file() && extension == L".dll" && entry.path() != source &&
            entry.path().filename() != L"onnxruntime.dll")
            assets.push_back(entry.path());
    }
    std::sort(assets.begin(), assets.end());
    unsigned long long hash = 14695981039346656037ull;
    auto append = [&](std::string_view value)
    {
        for (unsigned char c : value)
        {
            hash ^= c;
            hash *= 1099511628211ull;
        }
    };
    std::ifstream binary(source, std::ios::binary);
    std::array<char, 65536> block;
    while (binary) {
        binary.read(block.data(), block.size());
        append(std::string_view(block.data(), static_cast<std::size_t>(binary.gcount())));
    }
    if (!binary.eof())
        throw std::runtime_error("선택한 DLL 파일을 읽을 수 없습니다.");
    append(source.u8string());
    for (const auto &asset : assets)
    {
        append(asset.u8string());
        append(std::to_string(fs::file_size(asset)));
        append(std::to_string(fs::last_write_time(asset).time_since_epoch().count()));
    }
    std::ostringstream key;
    key << std::hex << hash;
    const auto directory =
        fs::temp_directory_path() / L"FingerprintLab" / L"backends" / fs::u8path(key.str());
    fs::create_directories(directory);
    auto copy = [&](const fs::path &from)
    {
        auto to = directory / from.filename();
        if (fs::is_regular_file(to) && fs::file_size(from) == fs::file_size(to))
            return;
        // Publish only complete copies; interrupted copies cannot become a valid cache entry.
        GUID id{};
        if (FAILED(CoCreateGuid(&id)))
            throw std::runtime_error("DLL 실행 폴더를 준비하지 못했습니다.");
        wchar_t token[40]{};
        StringFromGUID2(id, token, 40);
        auto temporary = directory / token;
        try
        {
            fs::copy_file(from, temporary);
            fs::rename(temporary, to);
        }
        catch (...)
        {
            std::error_code ignored;
            fs::remove(temporary, ignored);
            throw;
        }
    };
    for (const auto &asset : assets)
        copy(asset);
    copy(source);
    return directory / source.filename();
}
struct Backend
{
    HMODULE library = nullptr;
    decltype(&KISA_Enroll) enroll = nullptr;
    decltype(&KISA_Attempt) attempt = nullptr;
    decltype(&KISA_Compare) compare = nullptr;
    explicit Backend(const fs::path &selected)
    {
        CallWatch watch(1);
        if (selected.empty())
            throw std::runtime_error("먼저 알고리즘 DLL을 선택하세요.");
        const auto original = fs::absolute(selected);
        const auto dll = original;
        std::ifstream input(dll, std::ios::binary);
        IMAGE_DOS_HEADER dos{};
        input.read(reinterpret_cast<char *>(&dos), sizeof(dos));
        if (!input || dos.e_magic != IMAGE_DOS_SIGNATURE || dos.e_lfanew < sizeof(dos))
            throw std::runtime_error("올바른 Windows DLL 파일이 아닙니다.");
        input.seekg(dos.e_lfanew);
        DWORD signature = 0;
        IMAGE_FILE_HEADER header{};
        input.read(reinterpret_cast<char *>(&signature), sizeof(signature));
        input.read(reinterpret_cast<char *>(&header), sizeof(header));
        if (!input || signature != IMAGE_NT_SIGNATURE || !(header.Characteristics & IMAGE_FILE_DLL))
            throw std::runtime_error("올바른 Windows DLL 파일이 아닙니다.");
        if (header.Machine != IMAGE_FILE_MACHINE_AMD64)
            throw std::runtime_error(
                "이 앱은 x64 DLL이 필요합니다. 32비트 또는 다른 아키텍처 DLL입니다.");
        const auto loadPath = prepareBackend(original);
        library = LoadLibraryExW(loadPath.c_str(), nullptr,
                                 LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
        if (!library)
            throw std::runtime_error("선택한 DLL을 읽을 수 없습니다. DLL과 같은 폴더에 필요한 종속 "
                                     "DLL과 모델 파일을 준비하세요. "
                                     "Windows 오류: " +
                                     std::to_string(GetLastError()));
        enroll = reinterpret_cast<decltype(enroll)>(GetProcAddress(library, "KISA_Enroll"));
        attempt = reinterpret_cast<decltype(attempt)>(GetProcAddress(library, "KISA_Attempt"));
        compare = reinterpret_cast<decltype(compare)>(GetProcAddress(library, "KISA_Compare"));
        if (!enroll || !attempt || !compare)
        {
            FreeLibrary(library);
            library = nullptr;
            throw std::runtime_error("선택한 DLL에 KISA 등록·추출·비교 함수가 없습니다.");
        }
    }
    ~Backend()
    {
        CallWatch watch(5);
        if (library && !FreeLibrary(library) && workerState)
        {
            lstrcpynW(workerState->error, L"DLL 해제 실패", 512);
            InterlockedExchange(&workerState->failed, 1);
        }
    }
    Backend(const Backend &) = delete;
    Backend &operator=(const Backend &) = delete;
};
#endif
} // namespace
std::wstring recognitionBackendLabel(const fs::path &algorithm)
{
    return algorithm.empty() ? L"알고리즘 DLL 미선택" : algorithm.filename().wstring();
}
void validateAlgorithm(const fs::path &algorithm)
{
#ifdef FINGERPRINT_DYNAMIC_BACKEND
    std::ifstream in(algorithm, std::ios::binary | std::ios::ate);
    const auto length = in.tellg();
    if (length < static_cast<std::streamoff>(sizeof(IMAGE_DOS_HEADER)))
        throw std::runtime_error("올바른 DLL 파일이 아닙니다.");
    auto readAt = [&](std::uint64_t offset, void *target, size_t size)
    {
        if (offset > static_cast<std::uint64_t>(length) || size > static_cast<std::uint64_t>(length) - offset)
            throw std::runtime_error("DLL 헤더 범위 오류");
        in.seekg(static_cast<std::streamoff>(offset));
        in.read(static_cast<char *>(target), static_cast<std::streamsize>(size));
        if (!in) throw std::runtime_error("DLL 헤더 읽기 실패");
    };
    IMAGE_DOS_HEADER dos{};
    readAt(0, &dos, sizeof(dos));
    if (dos.e_magic != IMAGE_DOS_SIGNATURE || dos.e_lfanew < sizeof(dos))
        throw std::runtime_error("올바른 Windows DLL이 아닙니다.");
    DWORD signature{};
    IMAGE_FILE_HEADER header{};
    readAt(dos.e_lfanew, &signature, sizeof(signature));
    readAt(dos.e_lfanew + sizeof(signature), &header, sizeof(header));
    if (signature != IMAGE_NT_SIGNATURE || !(header.Characteristics & IMAGE_FILE_DLL) ||
        header.Machine != IMAGE_FILE_MACHINE_AMD64 || !header.NumberOfSections || header.NumberOfSections > 96 ||
        header.SizeOfOptionalHeader < sizeof(IMAGE_OPTIONAL_HEADER64))
        throw std::runtime_error("x64 Windows DLL을 선택하세요.");
    IMAGE_OPTIONAL_HEADER64 optional{};
    const auto optionalOffset = static_cast<std::uint64_t>(dos.e_lfanew) + sizeof(signature) + sizeof(header);
    readAt(optionalOffset, &optional, sizeof(optional));
    if (optional.Magic != IMAGE_NT_OPTIONAL_HDR64_MAGIC || !optional.NumberOfRvaAndSizes)
        throw std::runtime_error("DLL 선택 형식 오류");
    std::vector<IMAGE_SECTION_HEADER> sections(header.NumberOfSections);
    readAt(optionalOffset + header.SizeOfOptionalHeader, sections.data(), sections.size() * sizeof(sections[0]));
    auto fileOffset = [&](DWORD rva, size_t size) -> std::uint64_t
    {
        if (rva < optional.SizeOfHeaders && size <= optional.SizeOfHeaders - rva) return rva;
        for (const auto &section : sections)
            if (rva >= section.VirtualAddress && rva - section.VirtualAddress < section.SizeOfRawData &&
                size <= section.SizeOfRawData - (rva - section.VirtualAddress))
                return static_cast<std::uint64_t>(section.PointerToRawData) + rva - section.VirtualAddress;
        throw std::runtime_error("DLL 내보내기 함수 위치 오류");
    };
    const auto directory = optional.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXPORT];
    if (!directory.VirtualAddress) throw std::runtime_error("DLL 내보내기 함수가 없습니다.");
    IMAGE_EXPORT_DIRECTORY exports{};
    readAt(fileOffset(directory.VirtualAddress, sizeof(exports)), &exports, sizeof(exports));
    if (!exports.NumberOfNames || exports.NumberOfNames > 65536)
        throw std::runtime_error("DLL 내보내기 함수 목록 오류");
    bool enroll = false, attempt = false, compare = false;
    for (DWORD i = 0; i < exports.NumberOfNames; ++i)
    {
        DWORD nameRva{};
        readAt(fileOffset(exports.AddressOfNames, exports.NumberOfNames * sizeof(DWORD)) + i * sizeof(DWORD), &nameRva, sizeof(nameRva));
        std::string name;
        for (DWORD j = 0; j < 128; ++j)
        {
            char ch{};
            if (nameRva > MAXDWORD - j) throw std::runtime_error("DLL 함수 이름 위치 오류");
            readAt(fileOffset(nameRva + j, 1), &ch, 1);
            if (!ch) break;
            name += ch;
        }
        enroll = enroll || name == "KISA_Enroll";
        attempt = attempt || name == "KISA_Attempt";
        compare = compare || name == "KISA_Compare";
    }
    if (!enroll || !attempt || !compare)
        throw std::runtime_error("KISA_Enroll / KISA_Attempt / KISA_Compare 함수가 필요합니다.");
#else
    (void)algorithm;
#endif
}

namespace
{
// Phase-specific, sampled working set of the whole app, not isolated DLL allocations.
struct MemorySampler
{
    std::atomic<int> phase{0};
    std::atomic<size_t> enrollment{0}, matching{0};
    std::mutex mutex;
    std::condition_variable wake;
    bool done = false;
    std::thread thread;
    void sample()
    {
        using Query = BOOL(WINAPI *)(HANDLE, PPROCESS_MEMORY_COUNTERS, DWORD);
        static auto query = reinterpret_cast<Query>(
            GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "K32GetProcessMemoryInfo"));
        PROCESS_MEMORY_COUNTERS counters{};
        counters.cb = sizeof(counters);
        if (!query || !query(GetCurrentProcess(), &counters, sizeof(counters)))
            return;
        auto &peak = phase.load() == 0 ? enrollment : matching;
        size_t previous = peak.load();
        while (counters.WorkingSetSize > previous &&
               !peak.compare_exchange_weak(previous, counters.WorkingSetSize))
        {
        }
    }
    MemorySampler()
    {
        sample();
        try
        {
            thread = std::thread(
                [this]
                {
                    std::unique_lock<std::mutex> lock(mutex);
                    while (
                        !wake.wait_for(lock, std::chrono::milliseconds(5), [this] { return done; }))
                    {
                        lock.unlock();
                        sample();
                        lock.lock();
                    }
                });
        }
        catch (const std::system_error &)
        { /* Boundary samples are still available. */
        }
    }
    void stop()
    {
        sample();
        {
            std::lock_guard<std::mutex> lock(mutex);
            done = true;
        }
        wake.notify_all();
        if (thread.joinable())
            thread.join();
    }
    ~MemorySampler() { stop(); }
};
} // namespace

static EvaluationTiming evaluateLocal(const Plan &plan, std::atomic<bool> &cancel,
                          const std::function<void(size_t, const Result &)> &onResult,
                          const std::function<void(size_t, int)> &onStarted)
{
    using Clock = std::chrono::steady_clock;
    auto started = Clock::now();
    EvaluationTiming timing;
    auto elapsed = [](auto from, auto to)
    { return std::chrono::duration<double, std::milli>(to - from).count(); };
    if (plan.settings.parallelism < 1 || plan.settings.parallelism > 16)
        throw std::runtime_error("동시 실행 수는 1~16 사이여야 합니다.");
    if (cancel || plan.pairs.empty())
        return timing;
#ifdef FINGERPRINT_DYNAMIC_BACKEND
    Backend backend(plan.settings.algorithm);
    auto rawEnroll = backend.enroll;
    auto rawAttempt = backend.attempt;
    auto rawCompare = backend.compare;
#else
    auto rawEnroll = &KISA_Enroll;
    auto rawAttempt = &KISA_Attempt;
    auto rawCompare = &KISA_Compare;
#endif
    std::atomic<size_t> invalidOutputs{0}, artifactWriteErrors{0};
    auto saveTemplate = [&](const std::wstring &name, const std::vector<unsigned char> &data)
    {
        if (plan.settings.algorithmOutput.empty() || data.empty()) return;
        try
        {
            const auto directory = (workerState ? fs::current_path() : fs::absolute(plan.settings.algorithmOutput)) / L"gui-templates";
            fs::create_directories(directory);
            std::ofstream file(directory / name, std::ios::binary);
            file.write(reinterpret_cast<const char *>(data.data()), static_cast<std::streamsize>(data.size()));
            file.close();
            if (!file) ++artifactWriteErrors;
        }
        catch (...) { ++artifactWriteErrors; }
    };
    auto outputError = [&]
    {
        ++invalidOutputs;
        if (workerState) InterlockedIncrement(&workerState->outputErrors);
    };
    auto enrollCall = [&](int type, unsigned char *image, unsigned char *data, int *size, int *error, char *message)
    { CallWatch watch(2); return rawEnroll(type, image, data, size, error, message); };
    auto attemptCall = [&](int type, unsigned char *image, unsigned char *data, int *size, int *error, char *message)
    { CallWatch watch(3); return rawAttempt(type, image, data, size, error, message); };
    auto compareCall = [&](unsigned char *enrolled, unsigned char *attempted, double *score, int *error, char *message)
    { CallWatch watch(4); return rawCompare(enrolled, attempted, score, error, message); };
    HRESULT initialized = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    if (FAILED(initialized))
        throw std::runtime_error("이미지 읽기 구성 요소를 초기화하지 못했습니다.");
    struct Cleanup
    {
        ~Cleanup() { CoUninitialize(); }
    } cleanup;
    MemorySampler memory;
    auto collectMemory = [&]
    {
        memory.stop();
        timing.enrollmentWorkingSet = memory.enrollment;
        timing.matchingWorkingSet = memory.matching;
    };
    constexpr int capacity = 1000000;
    struct ImageState
    {
        FingerprintImage image;
        std::wstring error;
    };
    struct Template
    {
        std::vector<unsigned char> data;
        std::wstring error;
        bool invalidOutput = false;
    };
    struct CachedAttempt
    {
        std::once_flag once;
        Template value;
        double milliseconds = 0;
    };
    std::map<size_t, ImageState> images;
    std::map<size_t, Template> enrollments;
    std::map<size_t, std::unique_ptr<CachedAttempt>> attempts;
    for (const auto &pair : plan.pairs)
    {
        if (cancel)
        {
            collectMemory();
            timing.totalMilliseconds = timing.preparationMilliseconds =
                elapsed(started, Clock::now());
            return timing;
        }
        if (pair.registration >= plan.images.size() || pair.attempt >= plan.images.size() ||
            pair.registration == pair.attempt)
            throw std::runtime_error("비교 목록의 이미지 참조를 확인하세요.");
        for (size_t index : {pair.registration, pair.attempt})
        {
            auto [it, inserted] = images.try_emplace(index);
            if (inserted)
                loadFingerprintImage(plan.images[index].path.c_str(), it->second.image,
                                     it->second.error);
        }
        if (plan.settings.reuseFeatures && !attempts.count(pair.attempt))
            attempts.emplace(pair.attempt, std::make_unique<CachedAttempt>());
        auto [it, inserted] = enrollments.try_emplace(pair.registration);
        if (!inserted)
            continue;
        ++timing.registrationsProcessed;
        if (workerState) InterlockedExchange(&registrationJournal(workerState)[pair.registration], 1);
        checkpoint(timing);
        auto &registration = it->second;
        const auto &input = images.at(pair.registration);
        if (!input.error.empty())
            registration.error = input.error;
        else
        {
            auto pixels = input.image.pixels;
            registration.data.resize(capacity);
            int bytes = 0, error = 0;
            char message[256]{};
            auto begin = Clock::now();
            int success = enrollCall(input.image.type, pixels.data(), registration.data.data(),
                                     &bytes, &error, message);
            timing.enrollmentMilliseconds += elapsed(begin, Clock::now());
            ++timing.enrollmentCalls;
            if ((success != 0 && success != 1) || (success == 1 && error != 0))
            {
                registration.invalidOutput = true;
                registration.error = L"등록 반환값과 오류 코드가 규약과 일치하지 않습니다.";
            }
            else if (success != 1 || error != 0)
                registration.error = apiError(L"등록", error, message);
            else if (bytes <= 0 || bytes > capacity)
            {
                registration.invalidOutput = true;
                registration.error = L"DLL의 템플릿 크기가 올바르지 않습니다.";
            }
            else
            {
                registration.data.resize(bytes);
                ++timing.enrollmentTemplates;
                timing.templateBytes += bytes;
                timing.maxTemplateBytes =
                    (std::max)(timing.maxTemplateBytes, static_cast<size_t>(bytes));
            }
        }
        if (registration.invalidOutput) outputError();
        if (!registration.error.empty())
        {
            registration.data.clear();
            ++timing.registrationsRejected;
        }
        if (!registration.error.empty())
        {
            if (!input.error.empty()) ++timing.enrollmentImageErrors;
            else if (registration.invalidOutput) ++timing.enrollmentOutputErrors;
            else ++timing.enrollmentFailures;
        }
        if (workerState)
            InterlockedExchange(&registrationJournal(workerState)[pair.registration], registration.error.empty() ? 2 :
                !input.error.empty() ? 7 : registration.invalidOutput ? 6 : 3);
        if (registration.error.empty()) saveTemplate(plan.images[pair.registration].path.stem().wstring() + L".ebin", registration.data);
        timing.logWriteErrors = artifactWriteErrors.load();
        memory.sample();
        checkpoint(timing);
    }
    auto matchingStarted = Clock::now();
    timing.preparationMilliseconds = elapsed(started, matchingStarted);
    if (workerState) InterlockedExchange64(&workerState->matchingStarted, static_cast<LONG64>(GetTickCount64()));
    checkpoint(timing);
    memory.phase = 1;
    memory.sample();
    const auto &imageCache = images;
    const auto &templateCache = enrollments;
    const auto &attemptCache = attempts;
    auto extractAttempt = [&](size_t index, Template &output, double &milliseconds)
    {
        const auto &input = imageCache.at(index);
        auto pixels = input.image.pixels;
        output.data.resize(capacity);
        int bytes = 0, error = 0;
        char message[256]{};
        auto begin = Clock::now();
        int success = attemptCall(input.image.type, pixels.data(), output.data.data(), &bytes,
                                  &error, message);
        milliseconds = elapsed(begin, Clock::now());
        if ((success != 0 && success != 1) || (success == 1 && error != 0))
        {
            output.invalidOutput = true;
            output.error = L"특징 추출 반환값과 오류 코드가 규약과 일치하지 않습니다.";
        }
        else if (success != 1 || error != 0)
            output.error = apiError(L"비교 특징 추출", error, message);
        else if (bytes <= 0 || bytes > capacity)
        {
            output.invalidOutput = true;
            output.error = L"DLL의 비교 템플릿 크기가 올바르지 않습니다.";
        }
        else
            output.data.resize(bytes);
        if (output.invalidOutput) outputError();
        if (!output.error.empty())
            output.data.clear();
        else saveTemplate(plan.images[index].path.stem().wstring() + L"-pair-" + std::to_wstring(workerRow) + L".abin", output.data);
    };
    auto compare = [&](size_t row)
    {
        auto begin = Clock::now();
        Result result;
        auto finish = [&]
        {
            result.milliseconds = elapsed(begin, Clock::now());
            return result;
        };
        const auto &pair = plan.pairs[row];
        const auto &registration = templateCache.at(pair.registration);
        if (!registration.error.empty())
        {
            result.status = registration.invalidOutput ? Status::OutputError : Status::EnrollmentError;
            result.detail = registration.error;
            return finish();
        }
        if (!imageCache.at(pair.attempt).error.empty())
        {
            result.status = Status::ImageError;
            result.detail = imageCache.at(pair.attempt).error;
            return finish();
        }
        Template local;
        const Template *probe;
        if (plan.settings.reuseFeatures)
        {
            auto &cached = *attemptCache.at(pair.attempt);
            bool produced = false;
            std::call_once(cached.once,
                           [&]
                           {
                               extractAttempt(pair.attempt, cached.value, cached.milliseconds);
                               produced = true;
                           });
            result.featureCalled = produced;
            if (produced)
                result.featureMilliseconds = cached.milliseconds;
            result.cacheHit = !produced && cached.value.error.empty();
            probe = &cached.value;
        }
        else
        {
            result.featureCalled = true;
            extractAttempt(pair.attempt, local, result.featureMilliseconds);
            probe = &local;
        }
        if (!probe->error.empty())
        {
            result.status = probe->invalidOutput ? Status::OutputError : Status::AttemptError;
            result.detail = probe->error;
            return finish();
        }
        // Every mutable DLL call receives private copies, never cached template storage.
        auto enrolled = registration.data, attempted = probe->data;
        enrolled.resize(capacity);
        attempted.resize(capacity);
        int error = 0;
        char message[256]{};
        result.score = NAN;
        auto matchStarted = Clock::now();
        int success =
            compareCall(enrolled.data(), attempted.data(), &result.score, &error, message);
        result.matchMilliseconds = elapsed(matchStarted, Clock::now());
        if ((success != 0 && success != 1) || (success == 1 && error != 0))
        {
            outputError();
            result.status = Status::OutputError;
            result.detail = L"정합 반환값과 오류 코드가 규약과 일치하지 않습니다.";
        }
        else if (success != 1 || error != 0)
        {
            result.status = Status::CompareError;
            result.detail = apiError(L"정합", error, message);
        }
        else if (!std::isfinite(result.score) || result.score < 0 || result.score > 1)
        {
            outputError();
            result.status = Status::OutputError;
            result.detail = L"점수가 0~1 범위의 유한한 값이 아닙니다.";
        }
        else
            result.status = Status::Success;
        return finish();
    };
    std::atomic<size_t> next{0};
    std::atomic<bool> stop{false};
    std::mutex delivery;
    std::exception_ptr error;
    size_t completionOrder = 0;
    auto worker = [&](int slot)
    {
        workerSlot = slot;
        try
        {
            while (!cancel && !stop)
            {
                size_t row = next.fetch_add(1);
                if (row >= plan.pairs.size())
                    break;
                workerRow = static_cast<LONG>(row + 1);
                if (onStarted)
                {
                    std::lock_guard<std::mutex> guard(delivery);
                    onStarted(row, slot);
                }
                auto result = compare(row);
                std::lock_guard<std::mutex> guard(delivery);
                result.worker = slot;
                result.completionOrder = ++completionOrder;
                if (result.featureCalled)
                {
                    ++timing.attemptCalls;
                    timing.attemptMilliseconds += result.featureMilliseconds;
                }
                if (result.cacheHit)
                    ++timing.cacheHits;
                if (std::isfinite(result.matchMilliseconds))
                {
                    ++timing.compareCalls;
                    timing.compareMilliseconds += result.matchMilliseconds;
                }
                timing.invalidOutputCount = invalidOutputs.load();
                checkpoint(timing);
                onResult(row, result);
            }
        }
        catch (...)
        {
            std::lock_guard<std::mutex> guard(delivery);
            if (!error)
                error = std::current_exception();
            stop = true;
        }
    };
    std::vector<std::thread> workers;
    int count = static_cast<int>(
        (std::min)(plan.pairs.size(), static_cast<size_t>(plan.settings.parallelism)));
    try
    {
        for (int i = 0; i < count; ++i)
            workers.emplace_back(worker, i + 1);
    }
    catch (...)
    {
        stop = true;
        for (auto &thread : workers)
            thread.join();
        throw;
    }
    for (auto &thread : workers)
        thread.join();
    if (error)
        std::rethrow_exception(error);
    collectMemory();
    auto ended = Clock::now();
    timing.matchingMilliseconds = elapsed(matchingStarted, ended);
    timing.totalMilliseconds = elapsed(started, ended);
    timing.invalidOutputCount = invalidOutputs.load();
    timing.logWriteErrors = artifactWriteErrors.load();
    checkpoint(timing);
    return timing;
}

namespace
{
struct WorkerSession
{
    fs::path directory;
    NativeHandle mapping, process, job;
    SharedEvaluation *shared = nullptr;
    bool ownsDirectory = false;
    ~WorkerSession()
    {
        // Only this session's own child and private GUID directory are cleaned up.
        if (process.value && WaitForSingleObject(process.value, 0) == WAIT_TIMEOUT)
        {
            TerminateProcess(process.value, ERROR_CANCELLED);
            WaitForSingleObject(process.value, 5000);
        }
        if (shared) UnmapViewOfFile(shared);
        if (ownsDirectory)
        {
            std::error_code ignored;
            fs::remove_all(directory, ignored);
        }
    }
};
std::wstring operationName(LONG kind)
{
    switch (kind)
    {
    case 1: return L"DLL 로딩";
    case 2: return L"등록";
    case 3: return L"특징 추출";
    case 4: return L"정합";
    case 5: return L"DLL 종료";
    default: return L"DLL 호출";
    }
}
EvaluationTiming evaluateIsolated(const Plan &plan, std::atomic<bool> &cancel,
    const std::function<void(size_t, const Result &)> &onResult,
    const std::function<void(size_t, int)> &onStarted)
{
    if (cancel || plan.pairs.empty()) return {};
    if (plan.pairs.size() > maxWorkerRows || plan.settings.parallelism < 1 || plan.settings.parallelism > 16)
        throw std::runtime_error("평가 쌍 수 또는 동시 실행 수의 지원 범위를 확인하세요.");
    validateAlgorithm(plan.settings.algorithm);
    WorkerSession session;
    GUID guid{};
    if (FAILED(CoCreateGuid(&guid))) throw std::runtime_error("평가 작업 ID 생성 실패");
    wchar_t token[40]{};
    StringFromGUID2(guid, token, 40);
    const auto root = fs::temp_directory_path() / L"FingerprintLab" / L"workers";
    fs::create_directories(root);
    session.directory = root / token;
    if (!fs::create_directory(session.directory)) throw std::runtime_error("평가 작업 폴더 생성 실패");
    session.ownsDirectory = true;
    writeWorkerPlan(plan, session.directory / L"input.bin");
    const size_t bytes = sizeof(SharedEvaluation) + plan.pairs.size() * sizeof(SharedResult) + plan.images.size() * sizeof(LONG);
    session.mapping.value = CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE,
        static_cast<DWORD>(static_cast<std::uint64_t>(bytes) >> 32), static_cast<DWORD>(bytes),
        mappingName(session.directory).c_str());
    if (!session.mapping.value) throw std::runtime_error("평가 공유 메모리 생성 실패");
    session.shared = static_cast<SharedEvaluation *>(MapViewOfFile(session.mapping.value, FILE_MAP_ALL_ACCESS, 0, 0, bytes));
    if (!session.shared) throw std::runtime_error("평가 공유 메모리 연결 실패");
    auto *shared = new (session.shared) SharedEvaluation{};
    shared->magic = workerMagic;
    shared->version = 2;
    shared->count = plan.pairs.size();
    shared->imageCount = plan.images.size();
    auto *rows = reinterpret_cast<SharedResult *>(reinterpret_cast<unsigned char *>(shared) + sizeof(*shared));
    for (size_t i = 0; i < plan.pairs.size(); ++i) new (&rows[i]) SharedResult{};
    session.job.value = CreateJobObjectW(nullptr, nullptr);
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (!session.job.value || !SetInformationJobObject(session.job.value, JobObjectExtendedLimitInformation, &limits, sizeof(limits)))
        throw std::runtime_error("평가 프로세스 정리 핸들 생성 실패");
    std::wstring executable(32768, L'\0');
    const DWORD length = GetModuleFileNameW(nullptr, executable.data(), static_cast<DWORD>(executable.size()));
    if (!length || length >= executable.size()) throw std::runtime_error("평가 실행 파일 위치 오류");
    executable.resize(length);
    fs::path algorithmDirectory;
    if (!plan.settings.algorithmOutput.empty())
    {
        algorithmDirectory = fs::absolute(plan.settings.algorithmOutput) / token;
        fs::create_directories(algorithmDirectory);
    }
    std::wstring command = L"\"" + executable + L"\" --fingerprint-worker \"" + session.directory.wstring() + L"\"";
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    startup.dwFlags = STARTF_USESHOWWINDOW;
    startup.wShowWindow = SW_HIDE;
    PROCESS_INFORMATION process{};
    if (!CreateProcessW(executable.c_str(), command.data(), nullptr, nullptr, FALSE,
                        CREATE_NO_WINDOW | CREATE_SUSPENDED, nullptr, algorithmDirectory.empty() ? nullptr : algorithmDirectory.c_str(), &startup, &process))
        throw std::runtime_error("평가 프로세스 시작 실패: " + std::to_string(GetLastError()));
    session.process.value = process.hProcess;
    NativeHandle thread(process.hThread);
    if (!AssignProcessToJobObject(session.job.value, session.process.value) || ResumeThread(thread.value) == static_cast<DWORD>(-1))
        throw std::runtime_error("평가 프로세스 격리 설정 실패");
    const ULONGLONG launched = GetTickCount64();
    std::vector<unsigned char> seen(plan.pairs.size(), 0);
    std::vector<unsigned char> orders(plan.pairs.size() + 1, 0);
    std::vector<int> slots(plan.pairs.size(), 0);
    size_t maximumOrder = 0;
    enum class StopReason { None, Timeout, Crash, Protocol, Environment, Cancel } reason = StopReason::None;
    std::wstring failure;
    LONG timeoutRow = 0;
    ULONGLONG cancellationStarted = 0;
    auto drain = [&]
    {
        for (size_t i = 0; i < plan.pairs.size(); ++i)
        {
            const LONG ready = InterlockedCompareExchange(&rows[i].ready, 0, 0);
            if (!ready || seen[i] == 2) continue;
            const int slot = rows[i].worker;
            if (slot < 1 || slot > plan.settings.parallelism || ready < 1 || ready > 2)
                throw std::runtime_error("실행 프로세스의 작업 번호가 올바르지 않습니다.");
            slots[i] = slot;
            if (!seen[i])
            {
                seen[i] = 1;
                if (onStarted) onStarted(i, slot);
            }
            if (ready != 2) continue; // Only immutable published fields can be read below.
            const auto &wire = rows[i];
            const auto status = static_cast<Status>(wire.status);
            if ((status != Status::Success && status != Status::EnrollmentError && status != Status::AttemptError &&
                 status != Status::CompareError && status != Status::ImageError && status != Status::OutputError) ||
                !wire.order || wire.order > plan.pairs.size() || orders[static_cast<size_t>(wire.order)] ||
                wire.flags < 0 || wire.flags > 3 || !std::isfinite(wire.milliseconds) || wire.milliseconds < 0 ||
                (status == Status::Success && (!std::isfinite(wire.score) || wire.score < 0 || wire.score > 1)) ||
                (!std::isnan(wire.featureMilliseconds) && (!std::isfinite(wire.featureMilliseconds) || wire.featureMilliseconds < 0)) ||
                (!std::isnan(wire.matchMilliseconds) && (!std::isfinite(wire.matchMilliseconds) || wire.matchMilliseconds < 0)) ||
                ((wire.flags & 1) && !std::isfinite(wire.featureMilliseconds)) ||
                (status == Status::Success && !std::isfinite(wire.matchMilliseconds)))
                throw std::runtime_error("실행 프로세스의 결과 형식이 올바르지 않습니다.");
            Result result;
            result.status = status;
            result.worker = slot;
            result.score = wire.score;
            result.milliseconds = wire.milliseconds;
            result.featureMilliseconds = wire.featureMilliseconds;
            result.matchMilliseconds = wire.matchMilliseconds;
            result.featureCalled = (wire.flags & 1) != 0;
            result.cacheHit = (wire.flags & 2) != 0;
            result.completionOrder = static_cast<size_t>(wire.order);
            result.detail.assign(wire.detail, std::find(wire.detail, wire.detail + 384, L'\0'));
            orders[result.completionOrder] = 1;
            maximumOrder = (std::max)(maximumOrder, result.completionOrder);
            seen[i] = 2;
            onResult(i, result);
        }
    };
    while (true)
    {
        try { drain(); }
        catch (const std::exception &) { reason = StopReason::Protocol; failure = L"평가 프로세스의 출력 형식 오류"; break; }
        const DWORD wait = WaitForSingleObject(session.process.value, 20);
        if (wait == WAIT_OBJECT_0) break;
        if (wait == WAIT_FAILED) { reason = StopReason::Environment; failure = L"평가 프로세스 대기 오류"; break; }
        const ULONGLONG now = GetTickCount64();
        if (cancel)
        {
            InterlockedExchange(&shared->cancel, 1);
            if (!cancellationStarted) cancellationStarted = now;
            if (now - cancellationStarted >= 5000) { reason = StopReason::Cancel; failure = L"사용자 중지"; break; }
            continue;
        }
        for (auto &call : shared->calls)
        {
            if (!InterlockedCompareExchange(&call.active, 0, 0)) continue;
            const auto began = InterlockedCompareExchange64(&call.started, 0, 0);
            if (began > 0 && now >= static_cast<ULONGLONG>(began) &&
                now - static_cast<ULONGLONG>(began) >= algorithmCallTimeoutSeconds * 1000ull &&
                began == InterlockedCompareExchange64(&call.started, 0, 0) && InterlockedCompareExchange(&call.active, 0, 0))
            {
                reason = StopReason::Timeout;
                timeoutRow = call.row;
                failure = operationName(call.kind) + L" 호출 제한 " + std::to_wstring(algorithmCallTimeoutSeconds) + L"초 초과";
                break;
            }
        }
        if (reason != StopReason::None) break;
        // Bound worker startup too, before it can publish an API-call watch.
        if (!InterlockedCompareExchange64(&shared->started, 0, 0) && now - launched >= algorithmCallTimeoutSeconds * 1000ull)
        { reason = StopReason::Timeout; failure = L"평가 프로세스 초기화 시간 초과"; break; }
    }
    if (reason != StopReason::None)
    {
        TerminateProcess(session.process.value, reason == StopReason::Cancel ? ERROR_CANCELLED : ERROR_TIMEOUT);
        if (WaitForSingleObject(session.process.value, 5000) != WAIT_OBJECT_0)
            throw std::runtime_error("평가 프로세스 종료를 확인하지 못했습니다.");
    }
    try { drain(); }
    catch (const std::exception &) { reason = StopReason::Protocol; failure = L"평가 프로세스의 출력 형식 오류"; }
    DWORD exitCode = 0;
    GetExitCodeProcess(session.process.value, &exitCode);
    const bool published = InterlockedCompareExchange(&shared->done, 0, 0) != 0;
    if (reason == StopReason::None && (!published || exitCode != 0 || InterlockedCompareExchange(&shared->failed, 0, 0)))
    {
        if (published && InterlockedCompareExchange(&shared->failed, 0, 0))
        {
            reason = StopReason::Environment;
            failure.assign(shared->error, std::find(shared->error, shared->error + 512, L'\0'));
        }
        else if (exitCode == ERROR_DLL_INIT_FAILED)
        { reason = StopReason::Environment; failure = L"평가 프로세스의 Windows 구성 요소 초기화 실패"; }
        else { reason = StopReason::Crash; failure = L"DLL 실행 프로세스 비정상 종료 · 코드 " + std::to_wstring(exitCode); }
    }
    if (reason == StopReason::None && !cancel && std::count(seen.begin(), seen.end(), 2) != static_cast<std::ptrdiff_t>(plan.pairs.size()))
    { reason = StopReason::Protocol; failure = L"정상 종료를 보고했지만 일부 비교 결과가 누락되었습니다."; }
    EvaluationTiming timing = shared->timing; // child has exited: snapshot can no longer change
    timing.invalidOutputCount = static_cast<size_t>((std::max)(0L, InterlockedCompareExchange(&shared->outputErrors, 0, 0)));
    if (reason == StopReason::Timeout) ++timing.timeoutCount;
    if (reason == StopReason::Crash) ++timing.crashCount;
    if (reason == StopReason::Protocol) ++timing.invalidOutputCount;
    if (reason == StopReason::Environment) ++timing.environmentErrorCount;
    if (reason != StopReason::None)
    {
        const auto began = InterlockedCompareExchange64(&shared->started, 0, 0);
        const auto matching = InterlockedCompareExchange64(&shared->matchingStarted, 0, 0);
        const ULONGLONG base = began > 0 ? static_cast<ULONGLONG>(began) : launched;
        const ULONGLONG ended = GetTickCount64();
        timing.totalMilliseconds = static_cast<double>(ended - base);
        timing.preparationMilliseconds = matching > 0 ? static_cast<double>(static_cast<ULONGLONG>(matching) - base) : timing.totalMilliseconds;
        timing.matchingMilliseconds = matching > 0 ? static_cast<double>(ended - static_cast<ULONGLONG>(matching)) : 0.;
    }
    auto *registrations = registrationJournal(shared);
    timing.registrationsProcessed = timing.registrationsRejected = 0;
    timing.enrollmentFailures = timing.enrollmentTimeouts = timing.enrollmentCrashes = 0;
    timing.enrollmentOutputErrors = timing.enrollmentImageErrors = 0;
    for (size_t image = 0; image < plan.images.size(); ++image)
    {
        LONG state = registrations[image];
        if (state == 1)
        {
            // A user cancellation is not a DLL failure.
            state = cancel || reason == StopReason::Cancel ? 8 :
                reason == StopReason::Timeout ? 4 : reason == StopReason::Crash ? 5 : reason == StopReason::Protocol ? 6 : 3;
            InterlockedExchange(&registrations[image], state);
        }
        if (state < 2 || state == 8) continue;
        ++timing.registrationsProcessed;
        if (state == 2) continue;
        ++timing.registrationsRejected;
        if (state == 3) ++timing.enrollmentFailures;
        if (state == 4) ++timing.enrollmentTimeouts;
        if (state == 5) ++timing.enrollmentCrashes;
        if (state == 6) ++timing.enrollmentOutputErrors;
        if (state == 7) ++timing.enrollmentImageErrors;
    }
    for (size_t i = 0; i < seen.size(); ++i)
    {
        if (seen[i] == 2) continue;
        Result result;
        result.worker = slots[i];
        result.detail = failure;
        if (cancel || reason == StopReason::Cancel) result.status = Status::Cancelled;
        else if (registrations[plan.pairs[i].registration] >= 3 && registrations[plan.pairs[i].registration] <= 7)
        {
            result.status = Status::EnrollmentError;
            result.detail = L"등록 이미지의 템플릿 생성 실패 · 등록 오류 집계에 포함";
        }
        else if (reason == StopReason::Timeout && timeoutRow == static_cast<LONG>(i + 1)) result.status = Status::Timeout;
        else if (reason == StopReason::Crash && seen[i] == 1) result.status = Status::Crash;
        else if (reason == StopReason::Protocol && seen[i] == 1) result.status = Status::OutputError;
        else { result.status = Status::Aborted; ++timing.abortedPairs; }
        if (result.status != Status::Aborted && result.status != Status::Cancelled)
            result.completionOrder = ++maximumOrder;
        onResult(i, result);
    }
    if (!plan.settings.logFolder.empty())
    {
        try
        {
            fs::create_directories(plan.settings.logFolder);
            std::ofstream log(plan.settings.logFolder / (L"enrollment-" + session.directory.filename().wstring() + L".csv"), std::ios::binary);
            log << "\xEF\xBB\xBF" << "image,status\r\n";
            const char *names[]{"NOT_RUN", "RUNNING", "OK", "FAIL", "TIMEOUT", "CRASH", "INVALID_OUTPUT", "IMAGE_ERROR", "CANCELLED"};
            for (size_t image = 0; image < plan.images.size(); ++image)
                if (registrations[image]) log << csvField(plan.images[image].path.u8string()) << ',' << names[(std::clamp)(static_cast<int>(registrations[image]), 0, 8)] << "\r\n";
            log.close();
            if (!log) ++timing.logWriteErrors;
        }
        catch (...) { ++timing.logWriteErrors; }
    }
    return timing;
}
} // namespace

int runEvaluationWorker(const fs::path &directory)
{
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX);
    NativeHandle mapping(OpenFileMappingW(FILE_MAP_ALL_ACCESS, FALSE, mappingName(directory).c_str()));
    if (!mapping.value) return 2;
    auto *shared = static_cast<SharedEvaluation *>(MapViewOfFile(mapping.value, FILE_MAP_ALL_ACCESS, 0, 0, 0));
    if (!shared) return 2;
    struct ViewCleanup { void *view; ~ViewCleanup() { UnmapViewOfFile(view); } } view{shared};
    if (shared->magic != workerMagic || shared->version != 2 || shared->count > maxWorkerRows) return 2;
    workerState = shared;
    InterlockedExchange64(&shared->started, static_cast<LONG64>(GetTickCount64()));
    auto *rows = reinterpret_cast<SharedResult *>(reinterpret_cast<unsigned char *>(shared) + sizeof(*shared));
    std::atomic<bool> cancelled{false}, stopMonitor{false};
    std::thread monitor;
    int resultCode = 0;
    try
    {
        const auto plan = readWorkerPlan(directory / L"input.bin");
        if (plan.images.size() != shared->imageCount) throw std::runtime_error("평가 이미지 개수 불일치");
        if (plan.pairs.size() != shared->count) throw std::runtime_error("평가 쌍 개수 불일치");
        monitor = std::thread([&]
        {
            while (!stopMonitor)
            {
                if (InterlockedCompareExchange(&shared->cancel, 0, 0)) cancelled = true;
                Sleep(10);
            }
        });
        shared->timing = evaluateLocal(plan, cancelled,
            [&](size_t index, const Result &result)
            {
                auto &wire = rows[index];
                wire.status = static_cast<LONG>(result.status);
                wire.flags = (result.featureCalled ? 1 : 0) | (result.cacheHit ? 2 : 0);
                wire.order = result.completionOrder;
                wire.score = result.score;
                wire.milliseconds = result.milliseconds;
                wire.featureMilliseconds = result.featureMilliseconds;
                wire.matchMilliseconds = result.matchMilliseconds;
                lstrcpynW(wire.detail, result.detail.c_str(), 384);
                InterlockedExchange(&wire.ready, 2);
            },
            [&](size_t index, int slot)
            {
                rows[index].worker = slot;
                InterlockedExchange(&rows[index].ready, 1);
            });
    }
    catch (const std::exception &error)
    {
        const int length = MultiByteToWideChar(CP_UTF8, 0, error.what(), -1, nullptr, 0);
        std::wstring detail(length > 0 ? length : 1, L'\0');
        if (length > 0) MultiByteToWideChar(CP_UTF8, 0, error.what(), -1, detail.data(), length);
        lstrcpynW(shared->error, detail.c_str(), 512);
        InterlockedExchange(&shared->failed, 1);
        resultCode = 2;
    }
    catch (...)
    {
        lstrcpynW(shared->error, L"평가 프로세스에서 예외가 발생했습니다.", 512);
        InterlockedExchange(&shared->failed, 1);
        resultCode = 2;
    }
    stopMonitor = true;
    if (monitor.joinable()) monitor.join();
    workerState = nullptr;
    InterlockedExchange(&shared->done, 1);
    return resultCode;
}

EvaluationTiming evaluate(const Plan &plan, std::atomic<bool> &cancel,
    const std::function<void(size_t, const Result &)> &onResult,
    const std::function<void(size_t, int)> &onStarted)
{
#ifdef FINGERPRINT_DYNAMIC_BACKEND
    std::vector<unsigned char> delivered(plan.pairs.size());
    auto publish = [&](size_t row, const Result &result)
    {
        delivered.at(row) = 1;
        onResult(row, result);
    };
    try { return evaluateIsolated(plan, cancel, publish, onStarted); }
    catch (const std::exception &error)
    {
        EvaluationTiming timing;
        if (!cancel) timing.environmentErrorCount = 1;
        const int length = MultiByteToWideChar(CP_UTF8, 0, error.what(), -1, nullptr, 0);
        std::wstring detail(length > 0 ? length : 1, L'\0');
        if (length > 0) MultiByteToWideChar(CP_UTF8, 0, error.what(), -1, detail.data(), length);
        if (!detail.empty() && detail.back() == L'\0') detail.pop_back();
        for (size_t i = 0; i < plan.pairs.size(); ++i)
        {
            if (delivered[i]) continue;
            Result result;
            result.status = cancel ? Status::Cancelled : Status::Aborted;
            result.detail = detail;
            if (!cancel) ++timing.abortedPairs;
            onResult(i, result);
        }
        return timing;
    }
#else
    return evaluateLocal(plan, cancel, onResult, onStarted);
#endif
}

void saveEvaluationLog(const Plan &plan, const std::vector<Result> &results, const EvaluationTiming &timing)
{
    if (plan.settings.logFolder.empty()) return;
    fs::create_directories(plan.settings.logFolder);
    const auto name = L"evaluation-" + std::to_wstring(GetCurrentProcessId()) + L"-" + std::to_wstring(GetTickCount64()) + L".csv";
    std::ofstream out(plan.settings.logFolder / name, std::ios::binary);
    out.imbue(std::locale::classic());
    out << "\xEF\xBB\xBF" << "#algorithm," << csvField(plan.settings.algorithm.u8string()) << "\r\n"
        << "#enrollment_attempts," << timing.registrationsProcessed << "\r\n"
        << "#enrollment_failures," << timing.registrationsRejected << "\r\n"
        << "#enrollment_FAIL," << timing.enrollmentFailures << "\r\n"
        << "#enrollment_TIMEOUT," << timing.enrollmentTimeouts << "\r\n"
        << "#enrollment_CRASH," << timing.enrollmentCrashes << "\r\n"
        << "#timeout," << timing.timeoutCount << "\r\n#crash," << timing.crashCount
        << "\r\n#invalid_output," << timing.invalidOutputCount << "\r\n"
        << "enroll,attempt,relation,status,score,worker,milliseconds,detail\r\n";
    auto text = [](const std::wstring &value)
    {
        const int length = WideCharToMultiByte(CP_UTF8, 0, value.data(), static_cast<int>(value.size()), nullptr, 0, nullptr, nullptr);
        std::string encoded(length, '\0');
        if (length) WideCharToMultiByte(CP_UTF8, 0, value.data(), static_cast<int>(value.size()), encoded.data(), length, nullptr, nullptr);
        return encoded;
    };
    for (size_t i = 0; i < (std::min)(plan.pairs.size(), results.size()); ++i)
    {
        const auto &pair = plan.pairs[i]; const auto &result = results[i];
        const char *status = "NOT_RUN";
        switch (result.status)
        {
        case Status::Success: status = "OK"; break;
        case Status::EnrollmentError: status = "ENROLLMENT_FAIL"; break;
        case Status::AttemptError: status = "FEATURE_FAIL"; break;
        case Status::CompareError: status = "MATCH_FAIL"; break;
        case Status::ImageError: status = "IMAGE_ERROR"; break;
        case Status::Timeout: status = "TIMEOUT"; break;
        case Status::Crash: status = "CRASH"; break;
        case Status::OutputError: status = "INVALID_OUTPUT"; break;
        case Status::Cancelled: status = "CANCELLED"; break;
        default: break;
        }
        out << csvField(plan.images.at(pair.registration).path.u8string()) << ','
            << csvField(plan.images.at(pair.attempt).path.u8string()) << ',' << (pair.genuine ? "genuine" : "impostor") << ',' << status << ',';
        if (result.status == Status::Success) out << std::setprecision(17) << result.score;
        out << ',' << result.worker << ',' << result.milliseconds << ',' << csvField(text(result.detail)) << "\r\n";
    }
    out.close();
    if (!out) throw std::runtime_error("평가 로그를 저장하지 못했습니다.");
}

Statistics summarize(const Plan &plan, const std::vector<Result> &results, double threshold)
{
    Statistics s;
    size_t failedGenuine = 0, matchCount = 0, genuineMatchCount = 0, impostorMatchCount = 0;
    double matchSum = 0, genuineMatchSum = 0, impostorMatchSum = 0;
    for (size_t i = 0; i < (std::min)(plan.pairs.size(), results.size()); ++i)
    {
        const auto &r = results[i];
        bool genuine = plan.pairs[i].genuine;
        if (r.status == Status::Pending || r.status == Status::Running ||
            r.status == Status::Cancelled || r.status == Status::Aborted)
            continue;
        if (std::isfinite(r.matchMilliseconds))
        {
            ++matchCount;
            matchSum += r.matchMilliseconds;
            if (genuine)
            {
                ++genuineMatchCount;
                genuineMatchSum += r.matchMilliseconds;
            }
            else
            {
                ++impostorMatchCount;
                impostorMatchSum += r.matchMilliseconds;
            }
        }
        ++s.completed;
        ++(genuine ? s.genuine : s.impostor);
        if (r.status == Status::Success || r.status == Status::AttemptError ||
            r.status == Status::CompareError || r.status == Status::Timeout || r.status == Status::Crash ||
            (r.status == Status::OutputError && r.featureCalled))
        {
            ++(genuine ? s.genuineAttempted : s.impostorAttempted);
            if (r.status != Status::Success)
                ++(genuine ? s.genuineRejected : s.impostorRejected);
        }
        if (r.status != Status::Success)
        {
            ++s.failed;
            if (genuine)
                ++failedGenuine;
            continue;
        }
        (genuine ? s.genuineScores : s.impostorScores).push_back(r.score);
    }
    std::sort(s.genuineScores.begin(), s.genuineScores.end());
    std::sort(s.impostorScores.begin(), s.impostorScores.end());
    s.genuineOk = s.genuineScores.size();
    s.impostorOk = s.impostorScores.size();
    s.provisional = s.completed != plan.pairs.size();
    if (matchCount)
        s.matchMean = matchSum / matchCount;
    if (genuineMatchCount)
        s.genuineMatchMean = genuineMatchSum / genuineMatchCount;
    if (impostorMatchCount)
        s.impostorMatchMean = impostorMatchSum / impostorMatchCount;
    double sumG = 0, sumI = 0;
    for (double value : s.genuineScores)
        sumG += value;
    for (double value : s.impostorScores)
        sumI += value;
    if (s.genuineOk)
        s.genuineMean = sumG / s.genuineOk;
    if (s.impostorOk)
        s.impostorMean = sumI / s.impostorOk;
    auto point = [&](double t) -> Statistics::Point
    {
        size_t accepted = s.impostorScores.end() -
                          std::lower_bound(s.impostorScores.begin(), s.impostorScores.end(), t);
        size_t rejected = std::lower_bound(s.genuineScores.begin(), s.genuineScores.end(), t) -
                          s.genuineScores.begin();
        return {t, ratio(accepted, s.impostor), ratio(rejected + failedGenuine, s.genuine)};
    };
    auto current = point(threshold);
    s.fmr = current.fmr;
    s.fnmr = current.fnmr;
    std::set<double> thresholds{0, std::nextafter(1., 2.)};
    for (const auto &scores : {s.genuineScores, s.impostorScores})
        for (double value : scores)
        {
            thresholds.insert(value);
            thresholds.insert(std::nextafter(value, 2.));
        }
    for (double t : thresholds)
        s.curve.push_back(point(t));
    auto equalError = [](const std::vector<Statistics::Point> &curve) -> Statistics::Point
    {
        for (size_t i = 0; i < curve.size(); ++i)
        {
            const auto &p = curve[i];
            if (!std::isfinite(p.fmr) || !std::isfinite(p.fnmr))
                continue;
            if (std::abs(p.fmr - p.fnmr) < 1e-12)
                return p;
            if (i && curve[i - 1].fnmr <= curve[i - 1].fmr && p.fnmr >= p.fmr)
            {
                const auto &previous = curve[i - 1];
                return previous.fmr + previous.fnmr <= p.fmr + p.fnmr ? previous : p;
            }
        }
        return {};
    };
    s.eerPoint = equalError(s.curve);
    s.eer = (s.eerPoint.fmr + s.eerPoint.fnmr) / 2;
    std::vector<Statistics::Point> successfulCurve;
    for (const auto &p : s.curve)
    {
        size_t accepted =
            s.impostorScores.end() -
            std::lower_bound(s.impostorScores.begin(), s.impostorScores.end(), p.threshold);
        size_t rejected =
            std::lower_bound(s.genuineScores.begin(), s.genuineScores.end(), p.threshold) -
            s.genuineScores.begin();
        successfulCurve.push_back(
            {p.threshold, ratio(accepted, s.impostorOk), ratio(rejected, s.genuineOk)});
        if (!std::isfinite(p.fmr) || !std::isfinite(p.fnmr))
            continue;
        auto keepMinimum = [&](double &value, Statistics::Point &selected, double candidate)
        {
            if (!std::isfinite(value) || candidate < value)
            {
                value = candidate;
                selected = p;
            }
        };
        if (p.fmr <= .01 + 1e-12)
            keepMinimum(s.fmr100, s.fmr100Point, p.fnmr);
        if (p.fmr <= .001 + 1e-12)
            keepMinimum(s.fmr1000, s.fmr1000Point, p.fnmr);
        if (p.fmr == 0)
            keepMinimum(s.zeroFmr, s.zeroFmrPoint, p.fnmr);
        if (p.fnmr == 0)
            keepMinimum(s.zeroFnmr, s.zeroFnmrPoint, p.fmr);
    }
    s.eerWithoutFailuresPoint = equalError(successfulCurve);
    s.eerWithoutFailures = (s.eerWithoutFailuresPoint.fmr + s.eerWithoutFailuresPoint.fnmr) / 2;
    return s;
}
std::vector<EvaluationMetric> evaluationMetrics(const Statistics &s, const EvaluationTiming &t)
{
    auto fmt = [](double v, int digits, const wchar_t *unit)
    {
        if (!std::isfinite(v))
            return std::wstring(L"—");
        std::wostringstream out;
        out << std::fixed << std::setprecision(digits) << v << unit;
        return out.str();
    };
    auto pct = [&](double v)
    { return std::isfinite(v) && v > 0 && v * 100. < .005 ? std::wstring(L"<0.01%") : fmt(v * 100., 2, L"%"); };
    auto avg = [](double sum, size_t count) { return count ? sum / count : NAN; };
    std::vector<EvaluationMetric> out;
    auto add =
        [&](const wchar_t *group, const wchar_t *title, std::wstring value, std::wstring note)
    { out.push_back({group, title, std::move(value), std::move(note)}); };
    auto eerNote = [&](const Statistics::Point &point, const std::wstring &basis)
    {
        if (!std::isfinite(point.threshold))
            return basis;
        return basis + (std::abs(point.fmr - point.fnmr) < 1e-12 ? L" · 임계값 " : L" · 추정 임계값 ") +
               fmt(point.threshold, 6, L"");
    };
    add(L"인식 성능", L"등오류율 · EER", pct(s.eer), eerNote(s.eerPoint, L"처리 실패 포함"));
    add(L"인식 성능", L"등오류율 · EER*", pct(s.eerWithoutFailures),
        eerNote(s.eerWithoutFailuresPoint, L"성공한 비교만"));
    add(L"인식 성능", L"FMR100", pct(s.fmr100), L"FMR ≤ 1%에서 가장 낮은 FNMR");
    add(L"인식 성능", L"FMR1000", pct(s.fmr1000), L"FMR ≤ 0.1%에서 가장 낮은 FNMR");
    add(L"인식 성능", L"ZeroFMR", pct(s.zeroFmr), L"FMR = 0에서 가장 낮은 FNMR");
    add(L"인식 성능", L"ZeroFNMR",
        std::isfinite(s.zeroFnmr) ? pct(s.zeroFnmr)
        : s.genuine > s.genuineOk ? L"도달 불가"
                                  : L"—",
        L"FNMR = 0에서 가장 낮은 FMR");
    auto rejection = [&](const wchar_t *title, size_t n, size_t total)
    {
        add(L"처리 실패", title, pct(avg(static_cast<double>(n), total)) + L" · " + std::to_wstring(total) + L"건 중 " + std::to_wstring(n) + L"건 실패",
            std::to_wstring(n) + L" / " + std::to_wstring(total));
    };
    rejection(L"등록 실패율 · FTE", t.registrationsRejected, t.registrationsProcessed);
    rejection(L"동일 비교 처리 실패율 · REJgenuine", s.genuineRejected, s.genuineAttempted);
    rejection(L"타인 비교 처리 실패율 · REJimpostor", s.impostorRejected, s.impostorAttempted);
    add(L"처리 시간", L"평균 등록 시간",
        fmt(avg(t.enrollmentMilliseconds, t.enrollmentCalls), 3, L" ms"), L"KISA_Enroll 호출 평균");
    add(L"처리 시간", L"평균 테스트 특징 추출 시간",
        fmt(avg(t.attemptMilliseconds, t.attemptCalls), 3, L" ms"), L"KISA_Attempt 실제 호출 평균");
    add(L"처리 시간", L"평균 정합 시간", fmt(s.matchMean, 3, L" ms"),
        L"KISA_Compare 호출 평균 · 특징 추출 제외");
    add(L"처리 시간", L"본인 비교 평균 정합 시간", fmt(s.genuineMatchMean, 3, L" ms"),
        L"같은 손가락 정합 API 평균");
    add(L"처리 시간", L"타인 비교 평균 정합 시간", fmt(s.impostorMatchMean, 3, L" ms"),
        L"다른 손가락 정합 API 평균");
    add(L"템플릿 · 메모리", L"평균 템플릿 크기",
        fmt(avg(static_cast<double>(t.templateBytes), t.enrollmentTemplates), 0, L" B"),
        L"성공한 등록 템플릿 평균");
    add(L"템플릿 · 메모리", L"최대 템플릿 크기",
        t.maxTemplateBytes ? fmt(static_cast<double>(t.maxTemplateBytes), 0, L" B") : L"—",
        L"성공한 등록 템플릿 최대");
    add(L"템플릿 · 메모리", L"등록 단계 실행 프로세스 RAM 최대",
        t.enrollmentWorkingSet ? fmt(t.enrollmentWorkingSet / (1024. * 1024.), 1, L" MiB") : L"—",
        L"DLL 실행 프로세스 Working Set · 5ms 간격 관측");
    add(L"템플릿 · 메모리", L"비교 단계 실행 프로세스 RAM 최대",
        t.matchingWorkingSet ? fmt(t.matchingWorkingSet / (1024. * 1024.), 1, L" MiB") : L"—",
        L"DLL 실행 프로세스 Working Set · 5ms 간격 관측");
    add(L"알고리즘 오류", L"처리 시간 초과 · Timeout", std::to_wstring(t.timeoutCount) + L"건",
        L"호출 1회당 제한 " + std::to_wstring(algorithmCallTimeoutSeconds) + L"초");
    add(L"알고리즘 오류", L"비정상 종료 · Crash", std::to_wstring(t.crashCount) + L"건", L"실행 중인 평가 프로세스의 예기치 않은 종료");
    add(L"알고리즘 오류", L"출력 규약 위반", std::to_wstring(t.invalidOutputCount) + L"건", L"반환값·오류 코드 불일치, 템플릿 크기, 점수 또는 결과 형식 이상");
    add(L"알고리즘 오류", L"기타 실행 오류", std::to_wstring(t.environmentErrorCount) + L"건", L"DLL 종속성·프로세스 시작·평가 환경 오류");
    add(L"알고리즘 오류", L"중단으로 미실행", std::to_wstring(t.abortedPairs) + L"쌍", L"완료되지 않은 비교는 인식 오류율 계산에서 제외");
    return out;
}

} // namespace demo
