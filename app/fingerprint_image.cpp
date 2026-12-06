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

namespace
{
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
} // namespace

void saveEvaluationReport(const Plan &plan, const std::vector<Result> &results,
                          const EvaluationTiming &timing, double threshold,
                          double elapsedMilliseconds, bool interrupted, const fs::path &file,
                          const ReportOptions &options)
{
    if (results.size() != plan.pairs.size())
        throw std::runtime_error("비교 결과와 목록의 크기가 다릅니다.");
    const auto stats = summarize(plan, results, threshold);
    if (!stats.completed && !timing.timeoutCount && !timing.crashCount && !timing.invalidOutputCount && !timing.environmentErrorCount)
        throw std::runtime_error("보고서로 저장할 비교 결과 또는 오류 진단이 없습니다.");
    auto escape = [](const std::wstring &value)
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
    };
    auto reportTerm=[](std::wstring value)
    {
        for (const auto &[from,to]:std::array<std::pair<std::wstring,std::wstring>,3>{{
                {L"본인",L"동일 손가락"},{L"타인",L"다른 손가락"},{L"같은 손가락",L"동일 손가락"}}})
        {
            size_t pos=0;
            while ((pos=value.find(from,pos))!=std::wstring::npos) {value.replace(pos,from.size(),to);pos+=to.size();}
        }
        return value;
    };
    auto fmt = [](double value, int digits = 3)
    {
        if (!std::isfinite(value))
            return std::wstring(L"—");
        std::wostringstream out;
        out.imbue(std::locale::classic());
        out << std::fixed << std::setprecision(digits) << value;
        return out.str();
    };
    auto pct = [&](double v)
    {
        if (!std::isfinite(v)) return std::wstring(L"—");
        return v > 0 && v * 100. < .005 ? std::wstring(L"<0.01%") : fmt(v * 100, 2) + L"%";
    };
    const bool word = CompareStringOrdinal(file.extension().c_str(), -1, L".rtf", -1, TRUE) ==
                      CSTR_EQUAL;
    std::ostringstream rtf;
    rtf << "{\\rtf1\\ansi\\uc1\\deff0{\\fonttbl{\\f0 NanumSquare Neo Regular;}{\\f1 NanumSquare Neo ExtraBold;}}"
           "{\\colortbl;\\red30\\green58\\blue95;\\red230\\green237\\blue245;"
           "\\red226\\green232\\blue240;\\red100\\green116\\blue139;}"
           "\\paperw11906\\paperh16838\\margl900\\margr900\\margt900\\margb900\\f0\\fs20\n";
    auto rtfText = [](const std::wstring &value)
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
    };
    auto wordLine = [&](const std::wstring &value, bool heading = false)
    {
        if (!word) return;
        rtf << "\\pard\\ql\\cf1\\sa180" << (heading ? "\\sb780\\keepn\\f1\\b0\\fs24 " : "\\f0\\b0\\fs20 ")
            << rtfText(value) << "\\f0\\b0\\fs20\\par\n";
    };
    auto wordCells = [&](const std::vector<std::wstring> &cells, const std::vector<int> &widths,
                         bool header = false, int numericColumn = -1)
    {
        if (!word) return;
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
    };
    auto writeFile = [](const fs::path &path, const std::string &data)
    {
        std::ofstream out(path, std::ios::binary);
        out.write(data.data(), static_cast<std::streamsize>(data.size()));
        out.close();
        if (!out)
            throw std::runtime_error("보고서 파일을 저장하지 못했습니다.");
    };
    auto utf8 = [](const std::wstring &wide)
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
    };
    wordLine(L"지문 인식 평가 보고서", true);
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
    wordLine(L"지문 인식 평가 보고서", true);
    std::vector<std::wstring> contents;
    auto heading = [&](const std::wstring &title)
    {
        contents.push_back(title);
        const auto number = std::to_wstring(contents.size());
        html << L"<h2 id='section-" << number << L"'>" << number << L". " << escape(title) << L"</h2>";
        wordLine(number + L". " + title, true);
    };
    auto paragraph = [&](const std::wstring &text)
    {
        html << L"<p class=report-text>" << escape(text) << L"</p>";
        wordLine(text);
    };
    html << L"<!--REPORT_CONTENTS-->";
    rtf << "REPORT_CONTENTS";
    heading(L"서론");
    paragraph(L"본 보고서는 선택한 지문 인식 알고리즘을 1:1 비교 방식으로 평가하여, 동일 손가락을 구별하는 인식 성능과 실행 과정의 안정성 및 자원 사용 특성을 확인하기 위해 작성하였다. "
              L"등록 이미지와 비교 이미지로 구성한 동일 손가락·다른 손가락 비교 쌍을 대상으로 정합 점수, 오류율, 처리 시간 및 메모리 사용량을 분석한다.");
    paragraph(L"동일 비교는 동일 손가락의 서로 다른 촬영본, 다른 손가락 비교는 서로 다른 손가락의 촬영본을 사용한다. "
              L"결과는 본 보고서에 포함된 데이터와 비교 규칙에 대한 측정값이며, 정합 점수는 동일인일 확률을 의미하지 않는다.");
    if (interrupted || stats.provisional)
        paragraph(L"평가가 중단되었거나 아직 진행 중이므로, 본 보고서는 완료된 비교만으로 산출한 잠정 결과를 다룬다. 미실행 비교는 인식 오류율 계산에서 제외하였다.");
    const auto metrics = evaluationMetrics(stats, timing);
    auto metricAllowed = [&](size_t index)
    {
        return options.includes(index) && !(index == 0 && options.eer == ReportEer::SuccessfulOnly) &&
            !(index == 1 && options.eer == ReportEer::AllComparisons);
    };
    const auto &displayEerPoint = metricAllowed(0) ? stats.eerPoint : stats.eerWithoutFailuresPoint;
    const double displayEer = metricAllowed(0) ? stats.eer : stats.eerWithoutFailures;
    const std::wstring eerName = metricAllowed(0) ? L"EER" : L"EER*";
    bool recognitionVisible = options.recognition && (metricAllowed(23) || metricAllowed(24));
    for (size_t i = 0; i < 6; ++i) recognitionVisible |= options.recognition && metricAllowed(i);
    if (recognitionVisible)
    {
        heading(L"핵심 결과 요약");
        paragraph(L"판정 임계값에 따른 오류율 곡선과 주요 인식 지표를 함께 제시하였다. FMR은 다른 손가락을 일치로 판정한 비율, FNMR은 동일 손가락을 불일치로 판정한 비율이며, EER은 두 오류율이 균형을 이루는 지점의 오류율이다.");
        html << L"<div class=recognition><div class=recognition-figure><h3>판정 기준에 따른 오류율</h3><!--RECOGNITION_CHART-->"
                L"<p class=figure-caption>가로: 판정 임계값 t · 세로: 오류율<br>주황: FMR · 초록: FNMR · 번호: 오른쪽 지표의 측정 위치</p></div><div class=metric-list>";
        rtf << "RECOGNITION_LAYOUT";
        for (size_t i = 0; i < 6; ++i)
        {
            if (!metricAllowed(i)) continue;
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
        if (metricAllowed(23)) html << L"<div class=metric-row><div class=metric-line><span>FMR (t = " << fmt(threshold) << L"에서)</span><strong>" << escape(pct(stats.fmr)) << L"</strong></div></div>";
        if (metricAllowed(24)) html << L"<div class=metric-row><div class=metric-line><span>FNMR (t = " << fmt(threshold) << L"에서)</span><strong>" << escape(pct(stats.fnmr)) << L"</strong></div></div>";
        html << L"</div></div>";
        paragraph(L"운영 판정 임계값은 t = "+fmt(threshold)+L"이며, FMR·FNMR과 오류 쌍은 이 기준으로 계산하였다. EER 임계값은 오류율 곡선에서 구한 별도의 비교 지점이다.");
        paragraph(L"다른 손가락 비교 "+std::to_wstring(stats.impostor)+L"쌍의 1건 오류율 해상도는 "+
            pct(stats.impostor?1./stats.impostor:NAN)+L"이다. 목표 FMR이 이보다 작으면 측정값은 이 표본에서의 경험적 결과로 해석해야 한다.");
        paragraph(L"EER은 처리 실패를 포함하며 EER*는 성공한 비교만을 사용한다. FMR100과 FMR1000은 FMR을 각각 1%와 0.1% 이하로 제한할 때의 최저 FNMR이며, ZeroFMR과 ZeroFNMR은 한 오류율이 0일 때 가능한 다른 오류율의 최솟값이다.");
        if (!stats.genuineScores.empty() && !stats.impostorScores.empty())
        {
            paragraph(L"성공한 동일 손가락 비교는 " + std::to_wstring(stats.genuineOk) +
                      L"쌍, 다른 손가락 비교는 " + std::to_wstring(stats.impostorOk) +
                      L"쌍이다. 동일 비교의 최저 점수는 " + fmt(stats.genuineScores.front()) +
                      L", 다른 손가락 비교의 최고 점수는 " + fmt(stats.impostorScores.back()) + L"이다.");
            if (metricAllowed(0) && metricAllowed(1) && metricAllowed(2) && metricAllowed(3) && metricAllowed(4) && metricAllowed(5) &&
                stats.eer == 0 && stats.eerWithoutFailures == 0 && stats.fmr100 == 0 &&
                stats.fmr1000 == 0 && stats.zeroFmr == 0 && stats.zeroFnmr == 0 &&
                stats.genuineScores.front() > stats.impostorScores.back())
                paragraph(L"이번 평가 표본에서는 두 집단의 점수가 완전히 분리되어 위 여섯 지표가 모두 0.00%로 산출되었다. 이는 이 비교 목록에서 관측된 결과이며, 다른 데이터에서도 오류가 없음을 의미하지 않는다.");
        }
    }
    auto row = [&](const std::wstring &key, const std::wstring &value, bool numeric = false)
    {
        html << (numeric ? L"<tr class=numeric><th>" : L"<tr><th>") << escape(key)
             << L"</th><td class=path>" << escape(value) << L"</td></tr>";
        wordCells({key, value}, {3000, 7000});
    };
    auto beginTable = [&](const wchar_t *style)
    {
        html << L"<table class='" << style << L"'>";
    };
    if (options.experiment)
    {
        heading(L"실험 구성 및 비교 방법");
        paragraph(plan.singlePair ?
            L"본 결과는 사용자가 직접 선택한 등록 이미지 한 장과 비교 이미지 한 장을 대상으로 한 1:1 확인이다. 이 결과만으로 전체 데이터베이스의 인식 오류율이나 알고리즘의 일반화 성능을 평가할 수는 없다." :
            L"다음은 평가에 사용한 알고리즘, 데이터베이스 및 비교 목록의 구성이다. 등록 규칙으로 기준 이미지를 정하고, 동일 손가락·다른 손가락 비교 규칙에 따라 평가 쌍을 구성하였다.");
        beginTable(L"info");
        row(L"알고리즘 DLL", plan.settings.algorithm.wstring());
        row(L"테스트 DB", plan.settings.database.wstring());
        if (!plan.sourceFile.empty()) row(L"비교 목록 파일", plan.sourceFile.wstring());
        if (plan.errorSubset) row(L"평가 범위", L"이전 오류 쌍을 선택하여 구성한 부분 재평가");
        row(L"목록 구성", L"이미지 " + std::to_wstring(plan.images.size()) + L"장 · 손가락 " +
                              std::to_wstring(plan.fingers) + L"개 · 등록 " +
                              std::to_wstring(plan.registrations) + L"장");
        const wchar_t *registration[]{L"첫 번째 촬영본", L"무작위 1장", L"촬영번호 지정",
                                      L"모든 촬영본 각각"};
        const wchar_t *comparison[]{L"모든 후보", L"첫 후보 1장", L"무작위 N개", L"촬영번호 지정"};
        auto rule = [](const wchar_t *const *names, int index)
        { return index >= 0 && index < 4 ? std::wstring(names[index]) : std::wstring(L"알 수 없음"); };
        auto selection = [&](const wchar_t *const *names, int selected, int index, bool registrationRule)
        {
            auto value = rule(names, selected);
            if ((registrationRule && selected == static_cast<int>(RegistrationRule::Impression)) ||
                (!registrationRule && selected == static_cast<int>(ComparisonRule::Impression)))
                value += L" · 촬영번호 " + std::to_wstring(index);
            if (!registrationRule && selected == static_cast<int>(ComparisonRule::Random))
                value += L" · N=" + std::to_wstring(plan.settings.randomCount);
            return value;
        };
        if (plan.singlePair)
        {
            row(L"평가 방식", L"빠른 1:1 비교");
            row(L"등록 이미지", plan.images.at(plan.pairs.at(0).registration).path.filename().wstring());
            row(L"비교 이미지", plan.images.at(plan.pairs.at(0).attempt).path.filename().wstring());
        }
        else row(L"등록·비교 규칙",
            L"등록: " + selection(registration, static_cast<int>(plan.settings.registration), plan.settings.registrationIndex, true) +
            L"\n동일 손가락 비교: " + selection(comparison, static_cast<int>(plan.settings.genuine), plan.settings.genuineIndex, false) +
            L"\n다른 손가락 비교: " + selection(comparison, static_cast<int>(plan.settings.impostor), plan.settings.impostorIndex, false));
        row(L"동시 비교 수", std::to_wstring(plan.settings.parallelism) + L"개");
        if (!plan.settings.algorithmOutput.empty()) row(L"알고리즘 생성물 폴더", plan.settings.algorithmOutput.wstring());
        if (!plan.settings.logFolder.empty()) row(L"평가 로그 폴더", plan.settings.logFolder.wstring());
        html << L"</table>";
    }
    if (options.processing)
    {
        heading(L"실행 단계별 시간");
        paragraph(L"준비 단계는 이미지 읽기와 등록 템플릿 생성을, 비교 단계는 테스트 특징 추출과 정합을 포함한다. 생성물 파일을 저장하는 시간도 해당 단계의 경과 시간에 포함된다. 전체 경과 시간은 실제 평가에 걸린 시간이며, 성공 처리량은 이 시간당 성공한 비교 수를 나타낸다.");
        beginTable(L"info");
        row(L"전체 경과 시간 · Total elapsed time", fmt(elapsedMilliseconds / 1000.) + L" 초", true);
        row(L"준비 시간 · Preparation time", fmt(timing.preparationMilliseconds / 1000.) + L" 초", true);
        row(L"비교 시간 · Comparison time", fmt(timing.matchingMilliseconds / 1000.) + L" 초", true);
        row(L"성공 처리량", (elapsedMilliseconds > 0
            ? fmt((stats.genuineOk + stats.impostorOk) * 1000. / elapsedMilliseconds, 2) : L"—") + L" 쌍/초", true);
        row(L"API 호출 수", L"등록 " + std::to_wstring(timing.enrollmentCalls) +
            L" · 특징 추출 " + std::to_wstring(timing.attemptCalls) + L" · 정합 " + std::to_wstring(timing.compareCalls));
        html << L"</table>";
    }
    for (const auto *group : {L"처리 실패", L"알고리즘 오류", L"처리 시간", L"템플릿 · 메모리"})
    {
        const std::wstring name = group;
        if (((name == L"처리 실패" || name == L"알고리즘 오류") && !options.failures) ||
            (name == L"처리 시간" && !options.processing) ||
            (name == L"템플릿 · 메모리" && !options.resources))
            continue;
        bool selected = false;
        for (size_t i = 6; i < metrics.size(); ++i)
            if (metrics[i].group == name && metricAllowed(i)) selected = true;
        if (!selected) continue;
        heading(name);
        if (name == L"처리 실패")
            paragraph(L"등록 실패율은 등록 시도 중 템플릿을 만들지 못한 비율이다. 동일 손가락·다른 손가락 매칭 실패율은 각각의 실제 비교 시도에서 처리에 실패한 비율로, 일치 여부를 잘못 판정한 인식 오류율과 구분한다.");
        else if (name == L"알고리즘 오류")
            paragraph(L"호출 시간 초과, 평가 프로세스의 비정상 종료 및 반환값·출력 형식의 규약 위반을 별도로 집계하였다. 중단으로 실행하지 못한 쌍은 완료된 비교의 오류와 구분하여 표시한다.");
        else if (name == L"처리 시간")
            paragraph(L"평균 등록 시간(Enrollment time)은 등록 호출의 평균이다. 평균 정합 시간(Matching time)은 전체·동일 손가락·다른 손가락 비교로 구분한다. 모두 함수 1회 호출 기준이며, 정합 시간에는 테스트 특징 추출 시간이 포함되지 않는다.");
        else
            paragraph(L"템플릿 크기는 성공한 등록 결과를 기준으로 산출하였다. 메모리는 DLL 실행 프로세스의 Working Set을 5ms 간격으로 관측한 최댓값으로, 관측 사이의 순간적인 최대 사용량은 포함되지 않을 수 있다.");
        beginTable(L"metrics");
        html << L"<thead><tr><th>지표</th><th>측정값</th></tr></thead><tbody>";
        wordCells({L"지표", L"측정값"}, {6500, 3500}, true);
        for (size_t index = 0; index < metrics.size(); ++index)
            if (metrics[index].group == group && metricAllowed(index))
            {
                const auto &m = metrics[index];
                auto title = reportTerm(m.title);
                if (title == L"평균 등록 시간") title = L"평균 등록 시간 (Enrollment time)";
                else if (title == L"평균 테스트 특징 추출 시간") title = L"평균 테스트 특징 추출 시간";
                else if (title == L"평균 정합 시간") title = L"전체 비교 평균 정합 시간";
                else if (title == L"동일 손가락 비교 평균 정합 시간") title = L"동일 손가락 비교 평균 정합 시간";
                else if (title == L"다른 손가락 비교 평균 정합 시간") title = L"다른 손가락 비교 평균 정합 시간";
                else if (title == L"평균 템플릿 크기") title = L"평균 템플릿 크기";
                else if (title == L"최대 템플릿 크기") title = L"최대 템플릿 크기";
                else if (title == L"등록 단계 실행 프로세스 RAM 최대") title = L"등록 단계 최대 메모리";
                else if (title == L"비교 단계 실행 프로세스 RAM 최대") title = L"비교 단계 최대 메모리";
                const bool warn=(name==L"처리 실패" || name==L"알고리즘 오류") &&
                    (index==6?timing.registrationsRejected>0:index==7?stats.genuineRejected>0:index==8?stats.impostorRejected>0:
                     index==18?timing.timeoutCount>0:index==19?timing.crashCount>0:index==20?timing.invalidOutputCount>0:
                     index==21?timing.environmentErrorCount>0:index==22?timing.abortedPairs>0:false);
                html << (warn?L"<tr class=warning-row><td>":L"<tr><td>") << escape(title) << L"</td><td>" << escape(m.value)
                     << L"</td></tr>";
                wordCells({title, m.value}, {6500, 3500}, false, 1);
            }
        html << L"</tbody></table>";
        if (name == L"처리 실패" && metricAllowed(6))
            paragraph(L"등록 실패의 원인별 횟수는 일반 실패 " + std::to_wstring(timing.enrollmentFailures) +
                L"건, 처리 시간 초과 " + std::to_wstring(timing.enrollmentTimeouts) + L"건, 비정상 종료 " +
                std::to_wstring(timing.enrollmentCrashes) + L"건, 출력 규약 위반 " + std::to_wstring(timing.enrollmentOutputErrors) +
                L"건, 이미지 읽기 실패 " + std::to_wstring(timing.enrollmentImageErrors) + L"건이다. 하나의 등록 실패로 여러 비교를 수행하지 못하더라도 등록 실패는 한 건으로 집계하였다.");
        if (name == L"처리 시간")
            paragraph(L"전체·준비·비교 시간은 실제 경과 시간인 반면, 위 표는 API 호출 평균이다. 병렬 실행 시 여러 호출이 겹치므로, 평균 API 시간에 비교 수를 곱한 값은 전체 경과 시간과 일치하지 않을 수 있다.");
        if (name == L"알고리즘 오류")
            paragraph(L"처리 시간 초과의 기준은 DLL 함수 호출당 " + std::to_wstring(algorithmCallTimeoutSeconds) +
                L"초이다. 비정상 종료는 DLL 실행 프로세스가 예기치 않게 종료된 경우를 말하며, 사용자의 중지 요청은 알고리즘 오류로 집계하지 않았다.");
    }
    std::array<std::wstring, 3> graphs;
    std::array<std::string, 3> graphPictures;
    const wchar_t *graphPdfName = L"evaluation-graphs.pdf";
    const std::array<const wchar_t *, 3> graphTitles{
        L"점수 분포", L"FMR(t) / FNMR(t)", L"DET · FMR / FNMR (로그축)"};
    fs::path graphFolder;
    if (options.charts || recognitionVisible)
    {
        if (options.charts)
        {
            heading(L"점수 분리와 오류 분석");
            html << L"<p class=analysis-intro>다음 그래프는 동일 손가락과 다른 손가락의 점수 분리 및 두 오류율 사이의 관계를 나타낸다.</p><div class=charts>";
            wordLine(L"점수 분포는 두 집단의 분리 정도를, DET 곡선은 두 오류율의 관계를 나타낸다.");
        }
        auto releaseGraphFont=[](HFONT font) { if (font) DeleteObject(font); };
        std::unique_ptr<std::remove_pointer_t<HFONT>,decltype(releaseGraphFont)> graphTypeface(
            word?CreateFontW(-12,0,0,0,FW_NORMAL,FALSE,FALSE,FALSE,DEFAULT_CHARSET,
                OUT_DEFAULT_PRECIS,CLIP_DEFAULT_PRECIS,CLEARTYPE_QUALITY,DEFAULT_PITCH|FF_SWISS,L"NanumSquare Neo Regular"):nullptr,
            releaseGraphFont);
        for (int chart = 0; chart < 3; ++chart)
        {
            if (!options.charts && chart != 1) continue;
            const bool analysisFigure = options.charts && !(recognitionVisible && chart == 1);
            const RECT frame{0, 0, 9525, 7144};
            HDC emf = word ? CreateEnhMetaFileW(nullptr, nullptr, &frame, nullptr) : nullptr;
            if (word && !emf)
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
            if(chart==1 && options.recognition && (metricAllowed(0)||metricAllowed(1)) && std::isfinite(displayEerPoint.threshold))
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
                    if(!metricAllowed(i)||!std::isfinite(points[i].threshold))continue;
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
            graphs[chart] = svg.str();
            if (analysisFigure)
            {
                html << L"<section class=panel><h3>" << (chart == 0 ? L"점수 분포 · 집단 간 분리" : graphTitles[chart])
                     << L"</h3>" << graphs[chart];
                wordLine(graphTitles[chart], true);
            }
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
                graphPictures[chart] = picture.str();
                if (analysisFigure) rtf << graphPictures[chart] << "\\par\n";
            }
            if (analysisFigure)
            {
                const auto caption = chart == 0
                    ? L"각 집단의 성공 비교 수로 정규화한 점수 빈도. 두 분포가 겹치는 구간에서 판정 오류가 발생할 수 있습니다."
                    : chart == 1 ? L"임계값을 높이면 FMR은 감소하고 FNMR은 증가합니다. 점은 개별 성능 지표의 측정 위치입니다."
                                 : L"가로 FMR · 세로 FNMR의 로그축. 왼쪽 아래에 가까울수록 두 오류율이 함께 낮습니다. 0은 표시 하한 0.01%에 배치합니다.";
                html << L"<p class=figure-caption>" << caption;
                if (chart == 0)
                    html << L"<br>동일 비교 평균 <b>" << fmt(stats.genuineMean)
                         << L"</b> · 다른 손가락 비교 평균 <b>" << fmt(stats.impostorMean) << L"</b>";
                html << L"</p></section>";
                wordLine(caption);
            }
        }
        if (options.charts)
        {
            html << L"</div><p class=muted>그래프 PDF: evaluation-graphs.pdf · 3페이지</p>";
            wordLine(L"그래프 PDF: evaluation-graphs.pdf · 3페이지");
        }
    }
    if (options.errorPairs)
    {
        heading(L"오류 쌍과 부분 재평가");
        paragraph(L"점수 − t는 운영 임계값 t = "+fmt(threshold)+L"와의 차이이며, 양수·0은 일치 판정 영역, 음수는 불일치 판정 영역이다. 표시값은 소수 셋째 자리로 반올림하지만 판정은 반올림 전 점수를 사용한다. 처리 실패로 점수가 없으면 차이도 표시하지 않는다.");
        if (!plan.errorSubset) paragraph(L"이 절에는 오류 사례와 선택한 재평가 대상 목록을 제시하며, 별도의 부분 재평가 실행 결과는 포함하지 않았다.");
        std::vector<size_t> falseMatches, falseNonMatches, processingFailures, selected;
        for (size_t i=0;i<plan.pairs.size();++i)
        {
            switch (evaluationIssue(plan.pairs[i],results[i],threshold))
            {
            case EvaluationIssue::FalseMatch: falseMatches.push_back(i);break;
            case EvaluationIssue::FalseNonMatch: falseNonMatches.push_back(i);break;
            case EvaluationIssue::ProcessingFailure: processingFailures.push_back(i);break;
            default: break;
            }
        }
        std::set<size_t> seen;
        for (size_t index:options.replaySelection)
            if (index<plan.pairs.size() && seen.insert(index).second &&
                evaluationIssue(plan.pairs[index],results[index],threshold)!=EvaluationIssue::None) selected.push_back(index);
        paragraph(L"동일 손가락 미인식 "+std::to_wstring(falseNonMatches.size())+L"쌍, 다른 손가락 오인식 "+
            std::to_wstring(falseMatches.size())+L"쌍, 처리 실패 "+std::to_wstring(processingFailures.size())+L"쌍을 별도로 분류하였다. 미실행·취소된 쌍은 오류 쌍에 포함하지 않았다.");
        paragraph(L"판정 오류가 발생한 쌍은 인식이 어려운 사례를 분석하는 데 사용할 수 있다. 처리 실패는 이미지 입력이나 DLL 실행 문제도 원인이 될 수 있으므로 구분하여 검토해야 한다. 선택한 쌍만으로 수행한 재평가 결과는 전체 DB의 대표 성능과 구분한다.");
        auto errorList=[&](const std::wstring &title,const std::vector<size_t> &rows)
        {
            if (rows.empty()) return;
            html << L"<h3>" << escape(title) << L" · " << rows.size()
                 << L"쌍</h3><div class=scroll><table class='pairs error-pairs'><thead><tr>"
                    L"<th>등록 파일</th><th>비교 파일</th><th>점수</th><th>점수 − t</th><th>오류 내용</th></tr></thead><tbody>";
            wordLine(title+L" · "+std::to_wstring(rows.size())+L"쌍",true);
            wordCells({L"등록",L"비교",L"점수",L"점수 − t",L"오류 내용"},{1800,1800,1000,1200,4200},true);
            for (size_t index:rows)
            {
                const auto &pair=plan.pairs[index];const auto &result=results[index];
                const auto issue=evaluationIssue(pair,result,threshold);
                const std::wstring label=issueLabel(issue);
                auto detail=result.detail;
                if (detail.empty())
                    detail=issue==EvaluationIssue::FalseMatch?L"다른 손가락을 일치로 판정":
                        issue==EvaluationIssue::FalseNonMatch?L"동일 손가락을 불일치로 판정":L"정상적인 정합 점수를 얻지 못함";
                const auto registration=plan.images.at(pair.registration).path.filename().wstring();
                const auto attempt=plan.images.at(pair.attempt).path.filename().wstring();
                const auto relation=pair.genuine?L"동일 손가락":L"다른 손가락";
                const auto score=result.status==Status::Success?fmt(result.score):std::wstring(L"—");
                const auto margin=result.status==Status::Success && std::isfinite(result.score)?
                    (result.score-threshold>=0?L"+":L"")+fmt(result.score-threshold):std::wstring(L"—");
                html << L"<tr class=warning-row><td>" << escape(registration) << L"</td><td>" << escape(attempt)
                     << L"</td><td>" << score << L"</td><td>" << margin
                     << L"</td><td><span class=status-badge>" << escape(reportTerm(label)) << L"</span><small>" << relation
                     << L" · " << escape(detail) << L"</small></td></tr>";
                wordCells({registration,attempt,score,margin,std::wstring(relation)+L" · "+reportTerm(label)+L"\n"+detail},
                          {1800,1800,1000,1200,4200},false,2);
            }
            html << L"</tbody></table></div>";
        };
        if (!selected.empty())
        {
            if (!options.replayFile.empty()) paragraph(L"선택한 부분 평가 목록: "+options.replayFile.filename().wstring());
            errorList(L"부분 재평가 대상으로 선택한 쌍",selected);
        }
        errorList(L"동일 손가락 미인식",falseNonMatches);
        errorList(L"다른 손가락 오인식",falseMatches);
        errorList(L"처리 실패",processingFailures);
        if (falseMatches.empty() && falseNonMatches.empty() && processingFailures.empty()) paragraph(L"이번 평가에서 완료된 비교 중 오류 쌍은 관측되지 않았다.");
        if (plan.errorSubset) paragraph(L"이번 실행은 이전에 저장한 오류 쌍 CSV에 나열된 비교만 수행한 부분 평가이다. 목록의 실제 쌍과 순서를 유지하여 다른 DLL이나 수정된 알고리즘으로 같은 사례를 다시 확인할 수 있다.");
    }
    if (options.comparisons)
    {
        heading(L"비교별 결과 목록");
        const bool showWorker=!results.empty() && std::any_of(results.begin(),results.end(),
            [&](const Result &value){return value.worker!=results.front().worker;});
        const bool showDetail=std::any_of(results.begin(),results.end(),[](const Result &value){return !value.detail.empty();});
        html << L"<p class=muted>원래 실행 목록 순서입니다. 처리 실패와 "
                L"미완료 행도 보존합니다.</p><details><summary>전체 "
             << plan.pairs.size()
             << L"쌍 보기</summary><div class=scroll><table class=pairs><thead><tr><th>#</th><th>등록 "
                L"파일</th><th>비교 파일</th><th>실제 관계</th><th>점수</th><th>판정 / 처리 "
                L"상태</th><th>지연(ms)</th>";
        if(showWorker)html << L"<th class=numeric>작업</th>";
        if(showDetail)html << L"<th>상세</th>";
        html << L"</tr></thead><tbody>";
        wordCells({L"#", L"등록", L"비교", L"관계", L"점수", L"상태", L"ms", L"작업", L"상세"},
                  {400, 1000, 1000, 900, 800, 1800, 900, 600, 2600}, true);
        for (size_t i = 0; i < plan.pairs.size(); ++i)
        {
            const auto &p = plan.pairs[i];
            const auto &r = results[i];
            std::wstring status;
            switch (r.status)
            {
            case Status::Success:
                status = r.score >= threshold ? (p.genuine ? L"동일 지문 인식" : L"다른 지문 오인식")
                                              : (p.genuine ? L"동일 지문 미인식" : L"다른 지문 구분");
                break;
            case Status::EnrollmentError:
                status = L"등록 실패";
                break;
            case Status::AttemptError:
                status = L"특징 추출 실패";
                break;
            case Status::CompareError:
                status = L"정합 실패";
                break;
            case Status::ImageError:
                status = L"이미지 읽기 실패";
                break;
            case Status::Timeout:
                status = L"처리 시간 초과";
                break;
            case Status::Crash:
                status = L"비정상 종료로 중단";
                break;
            case Status::OutputError:
                status = L"출력 규약 위반";
                break;
            case Status::Aborted:
                status = L"미실행 · 평가 중단";
                break;
            case Status::Cancelled:
                status = L"취소";
                break;
            default:
                status = L"미완료";
            }
            const bool warning=evaluationIssue(p,r,threshold)!=EvaluationIssue::None;
            html << (warning?L"<tr class=warning-row><td>":L"<tr><td>") << i + 1 << L"</td><td>"
                 << escape(plan.images.at(p.registration).path.filename().wstring()) << L"</td><td>"
                 << escape(plan.images.at(p.attempt).path.filename().wstring()) << L"</td><td>"
                 << (p.genuine ? L"동일 손가락" : L"다른 손가락") << L"</td><td>"
                 << (r.status == Status::Success ? fmt(r.score) : L"—") << L"</td><td><span class=status-badge>" << escape(status)
                 << L"</span></td><td>"
                 << (r.status == Status::Pending || r.status == Status::Cancelled || r.status == Status::Aborted ? L"—"
                                                                                  : fmt(r.milliseconds))
                 << L"</td>";
            if(showWorker)html << L"<td class=numeric>" << r.worker << L"</td>";
            if(showDetail)html << L"<td class=detail>" << escape(r.detail) << L"</td>";
            html << L"</tr>";
            wordCells({std::to_wstring(i + 1), plan.images.at(p.registration).path.filename().wstring(),
                plan.images.at(p.attempt).path.filename().wstring(), p.genuine ? L"동일 손가락" : L"다른 손가락",
                r.status == Status::Success ? fmt(r.score) : L"—", status,
                r.status == Status::Pending || r.status == Status::Cancelled || r.status == Status::Aborted ? L"—" : fmt(r.milliseconds),
                r.worker ? std::to_wstring(r.worker) : L"—", r.detail},
                {400, 1000, 1000, 900, 800, 1800, 900, 600, 2600}, false, 4);
        }
        html << L"</tbody></table></div></details>";
    }
    heading(L"결론");
    if (timing.logWriteErrors)
        paragraph(L"생성물 또는 평가 로그 저장 중 오류가 발생하여 일부 파일을 남기지 못하였다. 측정 결과와 별개로 로그 저장 폴더의 접근 권한과 디스크 공간을 확인해야 한다.");
    paragraph(L"본 평가에서는 계획한 " + std::to_wstring(plan.pairs.size()) + L"쌍 중 " +
              std::to_wstring(stats.completed) + L"쌍의 비교 결과를 확보하였다. 분석은 이 측정 범위에 한정하며, 다른 데이터베이스나 실행 환경에 동일하게 적용되는 성능을 보장하지 않는다.");
    if (options.recognition && metricAllowed(0))
    {
        if (std::isfinite(stats.eer))
            paragraph(L"인식 성능의 요약값인 EER은 " + pct(stats.eer) +
                      L"로 측정되었다. 실제 적용 시에는 두 오류가 갖는 영향과 데이터의 특성을 함께 고려해야 한다.");
        else
            paragraph(L"동일 손가락·다른 손가락 비교의 유효한 측정값이 충분하지 않아 EER을 산출하지 못하였다. 인식 성능을 판단하려면 두 종류의 비교 결과를 함께 확보해야 한다.");
    }
    if (options.failures)
        paragraph(L"인식 오류는 일치 여부를 잘못 판정한 경우이고, 처리 실패는 정상적인 정합 점수를 얻지 못한 경우이다. 알고리즘의 인식 성능과 실행 안정성은 구분하여 판단해야 한다.");
    if (options.processing)
        paragraph(L"전체 경과 시간은 " + fmt(elapsedMilliseconds / 1000.) +
                  L"초였다. 단계별 경과 시간과 API 평균 시간은 측정 범위가 다르므로, 알고리즘 간 속도를 비교할 때는 같은 데이터와 동시 실행 조건을 사용해야 한다.");
    paragraph(L"알고리즘 간 우열이나 일반화 성능을 판단하려면 비교 목록과 실행 환경을 일치시키고, 별도의 데이터에 대한 반복 평가를 수행할 필요가 있다.");
    if(html.str().find(L"—")!=std::wstring::npos)
    {
        html << L"<footer><p>측정값이 없는 항목은 —로 표시하였다.</p></footer>";
        wordLine(L"측정값이 없는 항목은 —로 표시하였다.");
    }
    html << LR"PRINT(</main><script>
(()=>{let states=[];
addEventListener('beforeprint',()=>{if(states.length)return;states=Array.from(document.querySelectorAll('details'),node=>[node,node.open]);for(const [node] of states)node.open=true;});
addEventListener('afterprint',()=>{for(const [node,open] of states)node.open=open;states=[];});
})();
</script></html>)PRINT";
    rtf << '}';
    std::wstring htmlDocument = html.str();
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
    if(!word)
    {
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
    }
    const std::wstring faceToken=L"/*REPORT_FONT_FACES*/";
    const auto faceAt=htmlDocument.find(faceToken);
    if(faceAt!=std::wstring::npos)htmlDocument.replace(faceAt,faceToken.size(),fontFaces);
    std::string wordDocument = rtf.str();
    std::wostringstream contentsHtml;
    std::ostringstream contentsWord;
    contentsHtml << L"<nav class=toc aria-label='목차'><h2>목차</h2><ol>";
    contentsWord << "\\pard\\ql\\cf1\\b\\fs24 " << rtfText(L"목차") << "\\b0\\fs20\\par\n";
    for (size_t i = 0; i < contents.size(); ++i)
    {
        contentsHtml << L"<li><a href='#section-" << i + 1 << L"'>" << escape(contents[i]) << L"</a></li>";
        contentsWord << "\\pard\\ql " << i + 1 << ". " << rtfText(contents[i]) << "\\par\n";
    }
    contentsHtml << L"</ol></nav>";
    const std::wstring contentsToken = L"<!--REPORT_CONTENTS-->";
    const auto htmlContentsAt = htmlDocument.find(contentsToken);
    if (htmlContentsAt != std::wstring::npos) htmlDocument.replace(htmlContentsAt, contentsToken.size(), contentsHtml.str());
    const std::string wordContentsToken = "REPORT_CONTENTS";
    const auto wordContentsAt = wordDocument.find(wordContentsToken);
    if (wordContentsAt != std::string::npos) wordDocument.replace(wordContentsAt, wordContentsToken.size(), contentsWord.str());
    if (recognitionVisible)
    {
        const std::wstring token = L"<!--RECOGNITION_CHART-->";
        const auto pos = htmlDocument.find(token);
        if (pos != std::wstring::npos) htmlDocument.replace(pos, token.size(), graphs[1]);
        auto recognitionPicture = graphPictures[1];
        const std::string oldSize = "\\picwgoal5400\\pichgoal4050";
        const auto sizeAt = recognitionPicture.find(oldSize);
        if (sizeAt != std::string::npos)
            recognitionPicture.replace(sizeAt, oldSize.size(), "\\picwgoal6300\\pichgoal4725");
        std::ostringstream layout;
        layout << "\\trowd\\trgaph140\\trleft0\\clvertalc\\cellx7000\\clvertalc\\cellx10000\n"
               << "\\pard\\intbl " << recognitionPicture << "\\cell\n\\pard\\intbl\\cf1 ";
        for (size_t i = 0; i < 6; ++i)
        {
            if (!metricAllowed(i)) continue;
            layout << "\\fs18\\b0 " << i + 1 << " . " << rtfText(reportTerm(metrics[i].title))
                   << "\\line\\fs21 " << rtfText(metrics[i].value)
                   << "\\b0\\fs20\\par\\pard\\intbl\\sa140 ";
        }
        if (metricAllowed(23)) layout << "\\fs19 " << rtfText(L"FMR (t = "+fmt(threshold)+L"에서) " + pct(stats.fmr)) << "\\par\\pard\\intbl ";
        if (metricAllowed(24)) layout << "\\fs19 " << rtfText(L"FNMR (t = "+fmt(threshold)+L"에서) " + pct(stats.fnmr)) << "\\par\\pard\\intbl ";
        layout << "\\cell\\row\\pard\\par\n";
        const std::string marker = "RECOGNITION_LAYOUT";
        const auto at = wordDocument.find(marker);
        if (at != std::string::npos) wordDocument.replace(at, marker.size(), layout.str());
    }
    try
    {
        if (options.charts)
        {
            const auto base = file.filename().wstring() + L"-graphs";
            auto candidate = file.parent_path() / base;
            for (unsigned suffix = 2; !fs::create_directory(candidate); ++suffix)
                candidate = file.parent_path() / (base + L"-" + std::to_wstring(suffix));
            graphFolder = std::move(candidate);
            writeFile(graphFolder / graphPdfName, evaluationGraphsPdf(stats, options));
        }
        writeFile(file, word ? wordDocument : utf8(htmlDocument));
    }
    catch (...)
    {
        if (!graphFolder.empty())
        {
            std::error_code ignored;
            fs::remove(graphFolder / graphPdfName, ignored);
            fs::remove(graphFolder, ignored);
        }
        throw;
    }
}

} // namespace demo
