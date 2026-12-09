# Fingerprint Recognition

고급 객체지향 프로그래밍(SME3007) 팀 프로젝트입니다. Windows용 C++17 DLL이 두 지문을 비교해 0~1의 정합 점수를 반환합니다. 평가 GUI에서는 본인·타인 쌍의 점수와 오류율, 처리 시간을 확인하고 HTML·RTF 보고서를 저장할 수 있습니다.

<a id="최종-시연-구성"></a>

## Windows 설치 및 첫 실행

**FVC2026 참가자 GUI · Windows x64 v1.1.0** — 설치 파일은 `dist\installer\FingerprintLab-Setup-x64.exe`입니다. [설치 파일 빌드 및 검증](docs/evaluation.md#windows-설치-및-첫-실행) · [이전 공개 설치본 v1.0.0](https://github.com/hajaemingood/Fingerprint_Recognition/releases/tag/windows-v1.0.0)

Windows 10/11 x64용 설치 파일에는 GUI, 인식 DLL과 런타임, 오프라인 대회 등록 데모, 샘플 지문 3장과 비교 목록이 들어 있습니다. 현재 사용자 권한으로 설치할 수 있습니다.

1. 설치 파일을 실행합니다. 첫 설치의 기본 폴더는 `%LOCALAPPDATA%\Programs\FingerprintLab`입니다. **대상 위치 선택 → 찾아보기**에서 설치·재설치할 폴더를 지정합니다.
2. 시작 메뉴에서 **Fingerprint Lab**을 열고 **단일 DLL 성능 평가 시작**을 누릅니다.
3. **DB 폴더 선택**에서 설치 폴더의 `samples\FVC2004_DB1_B`를, **알고리즘 DLL 선택…**에서 `IndustryAlgorithm.dll`을 선택합니다.
4. **비교·실행 설정 → 비교 목록 불러오기**에서 `samples\sample-pairs.csv`를 열고 **비교 목록 확인 → 비교 실행**을 누릅니다.
5. 기본 임계값 0.850에서 아래 두 점수를 확인하고 **보고서 구성 → 보고서 저장**에서 HTML 또는 RTF를 선택합니다.

| FVC2004 DB1_B 설치 검증 쌍 | 관계 | 기대 점수 | 기대 판정 |
|---|---|---:|---|
| `101_1.tif` ↔ `101_2.tif` | 본인 | 0.922 | 수락 |
| `101_1.tif` ↔ `102_1.tif` | 타인 | 0.712 | 거부 |

배포 GUI는 `69392b9`에서 빌드했습니다. **내 DLL 순위 비교**에서는 같은 쌍으로 채점한 DLL의 EER 순위를 확인하고, **대회 사이트에서 등록**에서는 기본값으로 로컬 제출 데모를 엽니다. v1.1.0 설치 파일에서 꺼낸 GUI로 위 두 점수와 HTML·RTF 보고서를 확인했습니다. [지정 GUI 커밋](https://github.com/hajaemingood/Fingerprint_Recognition/commit/69392b9c89875df78313e134b6c1e37363e57bee) · [패키지 파일별 해시](reports/windows-installer/payload-v1.1.0.csv)

<a id="fvc-데이터"></a>

## 최종 배포 DLL의 전체 10-ID EER

각 DB의 손가락 101~110을 8회씩 촬영한 **전체 원본 240장**으로 평가했습니다. 각 DB·조건·시드에서 서로 다른 촬영본 3,160쌍(본인 280, 타인 2,880)을 비교했습니다. 아래 값은 EER(%)이며 낮을수록 좋습니다. [DB별 영상 규격과 FVC2002 폴더 표기](docs/repository.md#fvc-데이터)

| DB · EER (%) | 원본 | 가우시안 σ=5 | σ=20 | σ=40 | 흑백 점 | 스페클 | 혼합 | 양측 노이즈 평균 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| FVC2000 DB3_B | 0.8259 | 0.9137 | 1.7356 | 0.8433 | 1.1746 | 1.0903 | 2.1166 | 1.3123 |
| FVC2002 DB2_B (저장소 표기) | 0.3348 | 0.5382 | 2.1329 | 7.1632 | 0.4816 | 1.4380 | 3.9955 | 2.6249 |
| FVC2004 DB1_B | 1.4087 | 1.6964 | 2.0417 | 3.0486 | 2.1617 | 2.7946 | 2.7034 | 2.4077 |
| **세 DB 동일 가중 평균** | **0.8565** | **1.0494** | **1.9701** | **3.6850** | **1.2727** | **1.7743** | **2.9385** | **2.1150** |

양측 노이즈는 등록과 인증 영상 모두에 적용합니다. 흑백 점은 검정·흰색 각 2%, 스페클은 곱셈 잡음 표준편차 0.15, 혼합은 촬영본마다 앞의 다섯 변형 중 하나입니다. 원본 3셀과 양측 6조건 × 5시드 × 3개 DB를 합쳐 **93셀·293,880쌍**입니다. 셀별 EER을 구한 뒤 시드 → 조건 → DB 순으로 동일 가중 평균했습니다. [93개 셀 실측](log/fvc-lr-refinement/deployment/cells.csv) · [DB·조건별 집계](reports/final-course-refactor/deployment-conditions.csv)

세 DB 평균은 원본 목표 0.5%까지 **0.3565%p**, 양측 노이즈 목표 1.5%까지 **0.6150%p** 남았습니다. FVC2004 원본은 목표 1%까지 **0.4087%p** 남았습니다. 원본 240장은 백본 미세조정에도 쓰였고 센서 보정에 사용한 손가락도 평가에 포함됩니다. 이 수치는 저장소 세 DB에서의 성능입니다.

## 인식 방법과 채택한 변경

DeepPrint가 지문 한 장에서 질감과 특징점 벡터를 각각 256차원으로 추출합니다. 같은 센서의 두 템플릿을 비교할 때 센서별 보정기를 적용하고 두 분기의 코사인 유사도를 결합합니다. [알고리즘 기술 문서](src/README.md)

| DB | 배포 DLL에서 사용하는 방법 |
| --- | --- |
| FVC2000 DB3_B | 전체 영상을 사용하고 질감과 특징점 점수를 50:50으로 결합합니다. |
| FVC2002 DB2_B | 중값 처리 후 잡음이 강한 블록에 방향성 필터를 적용합니다. 두 분기를 22:78로 결합하며 최종 보정기는 고정 학습률 0.0015로 60스텝 학습했습니다. |
| FVC2004 DB1_B | 지문 전경을 중심 정렬하고 흑백 점 복원 전후의 점수를 대조합니다. 원래 방향과 좌우 반전 방향에서 각각 두 분기를 22:78로 비교하고 두 방향의 점수를 결합합니다. |

마지막 배포에서 FVC2002 원본 EER은 0.6870%에서 0.3348%로, 양측 노이즈 평균은 3.0705%에서 2.6249%로 낮아졌습니다. 다른 두 DB는 195,920쌍의 점수가 일치했습니다. 이후 FVC2004 후보는 개발 운영점에서 오거부가 333건에서 352건으로 늘어 제외했습니다. [배포 단계별 성능과 탈락 근거](docs/experiments.md#실험에서-배포본까지) · [57개 실험 색인](reports/final-course-refactor/experiments.csv)

## 평가 기능과 수업 시연

| 평가 항목 | 시연 또는 확인 방법 |
| --- | --- |
| GUI와 시험 환경 설정 | GUI에서 DB·DLL·등록 규칙·동시 비교 수를 선택합니다. [화면별 사용법](docs/evaluation.md#평가-앱-사용) |
| 성능 평가와 지표 정확성 | 임계값에 따른 FMR·FNMR, EER, DET 곡선, 처리량과 지연을 확인합니다. [지표 해석](docs/evaluation.md#지표-읽기) · [C++ 지표 계산](tools/evaluation/verification_metrics.cpp) |
| 공정성·재현성 | 같은 촬영본 쌍과 시드로 DLL을 대조합니다. 공식 검증기는 순서별 점수와 템플릿 해시를 확인합니다. [전체 데이터셋 검증](docs/course.md#전체-데이터셋-검증) |
| 병렬·부분 평가 | 동시 비교 수를 1~16으로 지정하고 저장한 CSV에서 선택한 쌍만 다시 실행합니다. [부분 평가 예시](docs/evaluation.md#비교-목록으로-부분-평가하기) |
| 오류 감지와 안정성 | DLL을 별도 프로세스에서 호출하고 시간 초과, 실패, 중지 상태를 기록합니다. [실행 환경](docs/evaluation.md#보고서와-실행-환경) |
| 성능 보고서 | HTML·RTF에서 인식률, 처리 성능, 오류 쌍과 그래프를 확인합니다. [샘플 검증 결과](reports/windows-installer/verification.csv) |
| 객체지향 설계 | 현재 C++ 소스에서 `EvaluationSession`이 실행·중지와 결과 수집을 관리하고 HTML·RTF 작성기가 `ReportWriter` 인터페이스를 구현합니다. [설계와 회귀 테스트](docs/repository.md#평가-gui의-객체지향-설계) |
| 설치·배포 | v1.1.0의 파일 20개를 원본과 대조하고 한글·공백 경로 지정과 패키지의 GUI를 검증했습니다. [파일별 검증](reports/windows-installer/payload-v1.1.0.csv) |

## 빌드 및 검증

배포 DLL의 SHA-256은 `979ea897c96dfde6bfd03dad1d1189c7dc4bdb2d08b04f179d337d56164467e5`입니다. 소스 빌드는 MSYS2 UCRT64의 MinGW, CMake, 모델과 ONNX Runtime을 준비한 뒤 저장소 루트의 Windows 명령 프롬프트에서 실행합니다. 수업 제출용 소스 패키지에는 모델과 SDK가 포함됩니다. [새 클론 준비 및 컴파일러별 빌드](docs/course.md)

```cmd
powershell -NoProfile -ExecutionPolicy Bypass -File tools\build-release.ps1
build\local-demo\verify_fvc.exe build\local-demo\IndustryAlgorithm.dll build\full-fvc-results
```

검증기는 새 결과 폴더에 `cells.csv`, `summary.csv`, `package.csv`를 저장합니다. 독립 제출본 검증에서 위 성능표와 293,880개 점수가 재현됐고 추출·비교 실패는 0건이었습니다. [검증 결과](reports/final-course-refactor/summary.csv) · [배포 DLL 및 빌드 해시](reports/final-course-refactor/assets.csv) · [파일 구조와 KISA 인터페이스](docs/repository.md)
