#include "report_data.h"
#include <windows.h>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <set>
#include <sstream>

namespace demo::report {
std::wstring reportTerm(std::wstring value)
{
    for (const auto &[from,to]:std::array<std::pair<std::wstring,std::wstring>,3>{{
            {L"본인",L"동일 손가락"},{L"타인",L"다른 손가락"},{L"같은 손가락",L"동일 손가락"}}})
    {
        size_t pos=0;
        while ((pos=value.find(from,pos))!=std::wstring::npos) {value.replace(pos,from.size(),to);pos+=to.size();}
    }
    return value;
}
std::wstring fmt(double value, int digits)
{
    if (!std::isfinite(value))
        return std::wstring(L"—");
    std::wostringstream out;
    out.imbue(std::locale::classic());
    out << std::fixed << std::setprecision(digits) << value;
    return out.str();
}
std::wstring pct(double v)
{
    if (!std::isfinite(v)) return std::wstring(L"—");
    return v > 0 && v * 100. < .005 ? std::wstring(L"<0.01%") : fmt(v * 100, 2) + L"%";
}

bool ReportData::metricAllowed(size_t index) const
{
    return options.includes(index) && !(index == 0 && options.eer == ReportEer::SuccessfulOnly) &&
        !(index == 1 && options.eer == ReportEer::AllComparisons);
}

ErrorRow ReportData::error(size_t index) const {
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
    return {registration, attempt, score, margin, relation, reportTerm(label), detail};
}

ComparisonRow ReportData::comparison(size_t i) const {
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
    return {plan.images.at(p.registration).path.filename().wstring(), plan.images.at(p.attempt).path.filename().wstring(),
            p.genuine ? L"동일 손가락" : L"다른 손가락", r.status == Status::Success ? fmt(r.score) : L"—",
            status, r.status == Status::Pending || r.status == Status::Cancelled || r.status == Status::Aborted
                ? L"—" : fmt(r.milliseconds), r, warning};
}

ReportData::ReportData(const Plan& source, const std::vector<Result>& scores, const EvaluationTiming& timing,
                       double operatingThreshold, double elapsedMilliseconds, bool interrupted,
                       const ReportOptions& selection)
    : plan(source), results(scores), options(selection), threshold(operatingThreshold) {
    if (results.size() != plan.pairs.size())
        throw std::runtime_error("비교 결과와 목록의 크기가 다릅니다.");
    stats = summarize(plan, results, threshold);
    if (!stats.completed && !timing.timeoutCount && !timing.crashCount && !timing.invalidOutputCount && !timing.environmentErrorCount)
        throw std::runtime_error("보고서로 저장할 비교 결과 또는 오류 진단이 없습니다.");
    metrics = evaluationMetrics(stats, timing);
    auto heading = [&](std::wstring title) { sections.push_back({std::move(title), {}}); };
    auto paragraph = [&](std::wstring text) { sections.back().blocks.emplace_back(std::move(text)); };
    auto row = [&](std::wstring title, std::wstring value, bool numeric = false) {
        std::get<Table>(sections.back().blocks.back()).rows.push_back({std::move(title), std::move(value), numeric});
    };
    heading(L"서론");
    paragraph(L"본 보고서는 선택한 지문 인식 알고리즘을 1:1 비교 방식으로 평가하여, 동일 손가락을 구별하는 인식 성능과 실행 과정의 안정성 및 자원 사용 특성을 확인하기 위해 작성하였다. "
              L"등록 이미지와 비교 이미지로 구성한 동일 손가락·다른 손가락 비교 쌍을 대상으로 정합 점수, 오류율, 처리 시간 및 메모리 사용량을 분석한다.");
    paragraph(L"동일 비교는 동일 손가락의 서로 다른 촬영본, 다른 손가락 비교는 서로 다른 손가락의 촬영본을 사용한다. "
              L"결과는 본 보고서에 포함된 데이터와 비교 규칙에 대한 측정값이며, 정합 점수는 동일인일 확률을 의미하지 않는다.");
    if (interrupted || stats.provisional)
        paragraph(L"평가가 중단되었거나 아직 진행 중이므로, 본 보고서는 완료된 비교만으로 산출한 잠정 결과를 다룬다. 미실행 비교는 인식 오류율 계산에서 제외하였다.");
    recognitionVisible = options.recognition && (metricAllowed(23) || metricAllowed(24));
    for (size_t i = 0; i < 6; ++i) recognitionVisible |= options.recognition && metricAllowed(i);
    if (recognitionVisible)
    {
        heading(L"핵심 결과 요약");
        paragraph(L"판정 임계값에 따른 오류율 곡선과 주요 인식 지표를 함께 제시하였다. FMR은 다른 손가락을 일치로 판정한 비율, FNMR은 동일 손가락을 불일치로 판정한 비율이며, EER은 두 오류율이 균형을 이루는 지점의 오류율이다.");
        sections.back().blocks.emplace_back(Recognition{});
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
    if (options.experiment)
    {
        heading(L"실험 구성 및 비교 방법");
        paragraph(plan.singlePair ?
            L"본 결과는 사용자가 직접 선택한 등록 이미지 한 장과 비교 이미지 한 장을 대상으로 한 1:1 확인이다. 이 결과만으로 전체 데이터베이스의 인식 오류율이나 알고리즘의 일반화 성능을 평가할 수는 없다." :
            L"다음은 평가에 사용한 알고리즘, 데이터베이스 및 비교 목록의 구성이다. 등록 규칙으로 기준 이미지를 정하고, 동일 손가락·다른 손가락 비교 규칙에 따라 평가 쌍을 구성하였다.");
        sections.back().blocks.emplace_back(Table{false, {}});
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
    }
    if (options.processing)
    {
        heading(L"실행 단계별 시간");
        paragraph(L"준비 단계는 이미지 읽기와 등록 템플릿 생성을, 비교 단계는 테스트 특징 추출과 정합을 포함한다. 생성물 파일을 저장하는 시간도 해당 단계의 경과 시간에 포함된다. 전체 경과 시간은 실제 평가에 걸린 시간이며, 성공 처리량은 이 시간당 성공한 비교 수를 나타낸다.");
        sections.back().blocks.emplace_back(Table{false, {}});
        row(L"전체 경과 시간 · Total elapsed time", fmt(elapsedMilliseconds / 1000.) + L" 초", true);
        row(L"준비 시간 · Preparation time", fmt(timing.preparationMilliseconds / 1000.) + L" 초", true);
        row(L"비교 시간 · Comparison time", fmt(timing.matchingMilliseconds / 1000.) + L" 초", true);
        row(L"성공 처리량", (elapsedMilliseconds > 0
            ? fmt((stats.genuineOk + stats.impostorOk) * 1000. / elapsedMilliseconds, 2) : L"—") + L" 쌍/초", true);
        row(L"API 호출 수", L"등록 " + std::to_wstring(timing.enrollmentCalls) +
            L" · 특징 추출 " + std::to_wstring(timing.attemptCalls) + L" · 정합 " + std::to_wstring(timing.compareCalls));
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
        Table table{true, {}};
        for (size_t index = 0; index < metrics.size(); ++index)
            if (metrics[index].group == group && metricAllowed(index))
            {
                const auto &m = metrics[index];
                auto title = reportTerm(m.title);
                if (title == L"평균 등록 시간") title = L"평균 등록 시간 (Enrollment time)";
                else if (title == L"평균 정합 시간") title = L"전체 비교 평균 정합 시간";
                else if (title == L"동일 손가락 비교 평균 정합 시간") title = L"동일 손가락 비교 평균 정합 시간";
                else if (title == L"다른 손가락 비교 평균 정합 시간") title = L"다른 손가락 비교 평균 정합 시간";
                else if (title == L"등록 단계 실행 프로세스 RAM 최대") title = L"등록 단계 최대 메모리";
                else if (title == L"비교 단계 실행 프로세스 RAM 최대") title = L"비교 단계 최대 메모리";
                const bool warn=(name==L"처리 실패" || name==L"알고리즘 오류") &&
                    (index==6?timing.registrationsRejected>0:index==7?stats.genuineRejected>0:index==8?stats.impostorRejected>0:
                     index==18?timing.timeoutCount>0:index==19?timing.crashCount>0:index==20?timing.invalidOutputCount>0:
                     index==21?timing.environmentErrorCount>0:index==22?timing.abortedPairs>0:false);
                table.rows.push_back({std::move(title), m.value, true, warn});
            }
        sections.back().blocks.emplace_back(std::move(table));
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
    if (options.charts) {
            heading(L"점수 분리와 오류 분석");
        sections.back().blocks.emplace_back(ChartGallery{});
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
        auto errorList = [&](const wchar_t* title, const std::vector<size_t>& indices) {
            if (!indices.empty()) sections.back().blocks.emplace_back(ErrorList{title, indices});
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
        sections.back().blocks.emplace_back(Comparisons{showWorker, showDetail});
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
}

} // namespace demo::report

namespace demo {
void saveEvaluationReport(const Plan& plan, const std::vector<Result>& results, const EvaluationTiming& timing,
                          double threshold, double elapsedMilliseconds, bool interrupted, const fs::path& file,
                          const ReportOptions& options) {
    const report::ReportData data(plan, results, timing, threshold, elapsedMilliseconds, interrupted, options);
    report::HtmlReportWriter html;
    report::RtfReportWriter rtf;
    const bool word = CompareStringOrdinal(file.extension().c_str(), -1, L".rtf", -1, TRUE) == CSTR_EQUAL;
    const report::ReportWriter& writer = word ? static_cast<const report::ReportWriter&>(rtf) : html;
    const std::string document = writer.write(data);
    auto writeFile = [](const fs::path &path, const std::string &data)
    {
        std::ofstream out(path, std::ios::binary);
        out.write(data.data(), static_cast<std::streamsize>(data.size()));
        out.close();
        if (!out)
            throw std::runtime_error("보고서 파일을 저장하지 못했습니다.");
    };
    fs::path graphFolder;
    constexpr auto graphPdfName = L"evaluation-graphs.pdf";
    try
    {
        if (options.charts)
        {
            const auto base = file.filename().wstring() + L"-graphs";
            auto candidate = file.parent_path() / base;
            for (unsigned suffix = 2; !fs::create_directory(candidate); ++suffix)
                candidate = file.parent_path() / (base + L"-" + std::to_wstring(suffix));
            graphFolder = std::move(candidate);
            writeFile(graphFolder / graphPdfName, report::evaluationGraphsPdf(data.stats, options));
        }
        writeFile(file, document);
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
