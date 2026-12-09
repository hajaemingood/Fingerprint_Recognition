# 배포 GUI 설치와 평가

Windows x64 설치본 v1.1.0은 `69392b9`의 FVC2026 참가자 GUI를 사용합니다. 시작 메뉴의 **Fingerprint Lab**에서 **단일 DLL 성능 평가 시작**을 누르면 샘플을 비교할 수 있습니다. [GUI 소스 커밋](https://github.com/hajaemingood/Fingerprint_Recognition/commit/69392b9c89875df78313e134b6c1e37363e57bee) · [전체 10-ID 공식 성능](../README.md#최종-배포-dll의-전체-10-id-eer)

## Windows 설치 및 첫 실행

**[Windows x64 설치 파일 다운로드 · FVC2026 GUI v1.1.0](https://github.com/hajaemingood/Fingerprint_Recognition/releases/download/windows-v1.1.0/FingerprintLab-Setup-x64.exe)** · [릴리스 정보](https://github.com/hajaemingood/Fingerprint_Recognition/releases/tag/windows-v1.1.0)

위 링크에서 `FingerprintLab-Setup-x64.exe`를 내려받아 Windows 10/11 x64 PC에서 실행합니다. GUI·인식 DLL·런타임·글꼴·오프라인 제출 페이지·샘플 지문 3장과 비교 목록이 포함됩니다.

1. **설치** — EXE를 실행합니다. **대상 위치 선택**에서 경로를 직접 입력하거나 **찾아보기**로 폴더를 고른 뒤 **다음**을 누릅니다. **설치 준비 완료**에서 경로를 확인하고 **설치**를 누릅니다. 첫 설치의 기본값은 `%LOCALAPPDATA%\Programs\FingerprintLab`입니다. 현재 사용자가 쓸 수 있는 폴더를 선택하세요.
2. **실행** — 시작 메뉴에서 **Fingerprint Lab → Fingerprint Lab**을 열고 **단일 DLL 성능 평가 시작**을 누릅니다. 시작 메뉴의 **Fingerprint Lab Quick Start**에서도 아래 절차를 볼 수 있습니다.
3. **샘플 불러오기** — **DB 폴더 선택**에서 설치 폴더의 `samples\FVC2004_DB1_B`를 선택합니다. 다음 화면에서 **알고리즘 DLL 선택…**을 눌러 설치 폴더의 `IndustryAlgorithm.dll`을 지정합니다. **비교·실행 설정 → 비교 목록 불러오기**에서 `samples\sample-pairs.csv`를 엽니다.
4. **결과 확인** — **비교 목록 확인 → 비교 실행**을 누르고 두 행이 모두 성공하는지 확인합니다. 기본 임계값 0.850에서 기대하는 점수와 판정은 아래와 같습니다.
5. **보고서 저장** — **보고서 구성 → 보고서 저장**에서 HTML 또는 Word 호환 RTF를 선택합니다. 저장한 파일을 열어 두 점수와 그래프를 확인합니다. 기본 보고서 위치는 `%LOCALAPPDATA%\FingerprintLab\Outputs\reports`입니다.
6. **제거·재설치** — 앱을 닫고 Windows **설정 → 앱 → 설치된 앱 → Fingerprint Lab → 제거**를 선택합니다. 설치 폴더 밖에 저장한 보고서는 보존됩니다. 같은 EXE로 재설치한 뒤 2~4단계를 반복합니다.

| FVC2004 DB1_B 설치 검증 쌍 | 관계 | 기대 점수 | 기대 판정 |
|---|---|---:|---|
| `101_1.tif` ↔ `101_2.tif` | 본인 | 0.922 | 수락 |
| `101_1.tif` ↔ `102_1.tif` | 타인 | 0.712 | 거부 |

**파일 확인** — 수업용 설치 파일은 코드 서명 없이 생성했습니다. 이번 설치 파일의 SHA-256은 `bf30917f69f0019b6bbc2e22fbd3a0135e7c4a9edee060645d42b3461fc46a5d`입니다. 설치 파일이 있는 폴더에서 다음 명령을 실행해 대조할 수 있습니다.

```cmd
certutil -hashfile FingerprintLab-Setup-x64.exe SHA256
```

**v1.1.0 검증** — 설치 마법사에서 한글·공백이 들어간 경로를 입력하고 설치 준비 화면에서 확인했습니다. 최종 EXE에서 패키지 파일 20개를 추출해 원본과 SHA-256을 대조했습니다. 이 GUI에서 샘플 본인 0.922·타인 0.712, HTML·RTF 보고서의 점수와 그래프를 확인했습니다. 동일 DLL을 두 경로로 등록해 비교를 완료하고 **03 EER 순위** 화면으로 이동했습니다. 동봉한 등록 HTML은 Edge에서 로컬 제출 폼으로 열렸습니다. [패키지 파일별 해시](../reports/windows-installer/payload-v1.1.0.csv)

**이전 공개 버전 v1.0.0 설치·제거 기록** — Windows 11 Education x64 빌드 26300.9974에서 관리자 권한 없이 설치하고 시작 메뉴로 실행했습니다. 설치된 19개 파일의 해시가 원본과 일치했습니다. 첫 설치와 재설치 모두 본인 0.922·타인 0.712였고 처리 실패는 0건이었습니다. HTML은 Edge에서 렌더링하고 RTF는 Windows RichEdit로 다시 열어 확인했습니다. 제거 후 앱·바로가기·제거 항목이 사라졌고 사용자 보고서 2개와 그래프 PDF 2개의 해시는 유지됐습니다. [검증 항목별 결과](../reports/windows-installer/verification.csv) · [실측 점수](../reports/windows-installer/sample-scores.csv) · [설치 파일별 해시](../reports/windows-installer/installed-files.csv)

**별도 노트북 검증은 아직 남아 있습니다.** 개발 도구가 없는 Windows x64 노트북에 같은 EXE를 복사하고 네트워크를 끊은 뒤 1~6단계를 수행합니다. Windows 버전, 두 실측 점수, 보고서 저장·제거·재설치 결과를 기록합니다. 설치부터 보고서를 여는 장면까지 녹화하면 해당 노트북에서의 실사용 증빙이 됩니다. 전체 DB의 인식 성능은 프로젝트 README의 10-ID EER 표를 참조합니다.

**설치 위치 변경(v1.0.1)** — 저장소에서 빌드한 v1.0.1은 기존 설치가 있어도 **대상 위치 선택** 화면을 표시합니다. 이전 설치 경로가 있으면 그 경로를 기본값으로 제안합니다. 기존 설치를 다른 위치로 옮길 때는 앱을 닫고 Windows 설정에서 이전 설치를 제거한 다음 원하는 폴더에 설치하세요. v1.0.1 설치 마법사에서 한글과 공백을 포함한 경로를 입력하고 **설치 준비 완료**에 같은 경로가 표시되는 것을 확인했습니다.

**설치본 재생성** — Git, MSYS2 UCRT64의 g++와 `mingw32-make`, CMake, Inno Setup 6, Microsoft의 x64 재배포 CRT가 필요합니다. 저장소 루트에서 첫 명령은 지정한 Git 커밋의 GUI만 빌드해 `dist`에 EXE·HTML·글꼴을 복사합니다. 두 번째 명령은 확정 GUI·HTML·인식 DLL·런타임의 해시와 CRT를 확인한 뒤 설치 파일을 생성합니다. 이 패키지는 MSYS2 UCRT64 GCC 16.2.0과 Inno Setup 6.7.4로 제작했습니다. 재빌드한 설치 파일은 배포 전에 해시를 기록합니다. [GUI 빌드](../packaging/windows/build-gui.ps1) · [패키징 스크립트](../packaging/windows/build.ps1) · [설치 설정](../packaging/windows/FingerprintLab.iss)

```cmd
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\windows\build-gui.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\windows\build.ps1 -Compiler "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" -CrtDir "C:\path\to\x64\Microsoft.VC143.CRT"
```

## 저장소의 배포본 실행

`dist\fingerprint_compare.exe`를 열고 같은 폴더의 `IndustryAlgorithm.dll`을 선택합니다. 제출 데모는 GUI와 같은 폴더의 `fvc2026-submission.html`을 사용합니다. `FVC2026_REGISTRATION_URL`에 HTTPS 주소를 지정하면 그 주소가 우선합니다. 외부 x64 KISA 평가기에는 `IndustryAlgorithm.dll`과 `onnxruntime.dll`을 함께 전달합니다. `main`의 수업용 소스에는 이후 추가한 평가 세션과 보고서 작성기도 들어 있습니다. [배포 DLL 해시](../log/fvc-lr-refinement/deployment/package.csv) · [수업용 소스 빌드](course.md)

## 평가 앱 사용

점수 분포는 집단별 합계가 100%가 되도록 정규화합니다. **분포 확대 보기 / 전체 0~1 보기**와
**20·40·60개 구간**을 선택할 수 있고, 겹치는 부분은 보라색으로 표시합니다.
보라 점선은 EER 기준, 회색선은 현재 개별 판정 기준입니다. 분포 확대나 구간 수를 바꿔도
원래 점수·EER 계산은 바뀌지 않습니다. 평균 점수 카드에는 표준편차를 함께 표시합니다.
보고서의 분포 그래프는 기존 20개 구간 전체 범위 형식을 유지합니다.


| 단계 | 조작과 결과 | 평가에서의 의미 |
| --- | --- | --- |
| **01 실험 설정** | DB와 x64 DLL을 지정합니다. 등록·본인·타인 규칙과 동시 비교 수(1~16)를 설정하고 **새 비교 목록 만들기**를 누릅니다. 저장한 목록은 **불러오기**로 재사용할 수 있습니다. | 비교 대상과 정답을 먼저 확정합니다. 같은 손가락의 다른 촬영본은 본인, 다른 손가락의 촬영본은 타인 비교입니다. 동일 이미지의 자기 비교는 제외합니다. |
| **02 비교 실행 · 결과** | **비교 실행**을 누르면 앱이 `Enroll → Attempt → Compare` 순서로 KISA 함수를 호출합니다. 비교별로 실제 관계, 점수, 판정·처리 상태와 시간을 확인합니다. **전체 저장**은 비교 쌍과 실행 순서를 CSV로 저장합니다. | 어떤 파일에서 오인식·미인식 또는 처리 실패가 나왔는지 추적할 수 있는 쌍별 기록입니다. |
| **03 인식 성능** | 본인·타인 점수 분포, 임계값별 오류율, DET 곡선을 확인합니다. **개별 비교 판정 기준** 슬라이더로 기준을 바꾸면 현재 FMR·FNMR이 갱신됩니다. | 본인과 타인의 점수를 얼마나 잘 구분하는지 봅니다. EER과 그 추정 임계값은 앱이 전체 점수에서 자동 계산합니다. |
| **04 처리 성능** | 전체 경과 시간, 성공 처리량, 평균·P95 비교 지연, 이미지 읽기·등록 준비와 비교에 걸린 시간, 병렬 작업 현황을 확인합니다. | 인식률과 별도로 실행 비용을 측정합니다. P95는 성공 비교의 약 95%가 그 시간 이내에 끝났음을 뜻합니다. 전체 경과 시간에는 준비 단계도 포함됩니다. |
| **05 평가 요약** | **핵심 결과 / 상세 지표 / 그래프**에서 오류율, 실패 건수, API 호출 시간, 템플릿 크기와 메모리를 확인하고 **보고서 저장**을 누릅니다. | 동일한 실행의 정확도와 처리 성능을 비교 가능한 문서로 남깁니다. 임계값 그래프에서 EER·FMR100·FMR1000·ZeroFMR·ZeroFNMR을 실제 측정 지점에 연결해 표시합니다. |
| **06 보고서 구성** | 문서에 넣을 항목을 선택하고 HTML 또는 RTF로 저장합니다. | 설치 검증에서 같은 두 샘플의 점수와 그래프를 두 형식으로 확인했습니다. |

### 비교 목록으로 부분 평가하기

**비교 목록 저장**으로 CSV를 내보낸 뒤, 평가할 쌍의 행만 남깁니다. **비교 목록 불러오기**로 편집한 CSV를 열고 DLL을 선택해 **비교 실행**을 누르면 파일에 나열된 쌍만 실행합니다. 예를 들어 DB를 먼저 선택한 뒤 아래 CSV를 불러오면 두 쌍의 점수와 판정을 확인할 수 있습니다.

```csv
enroll,attempt,relation
101_1.tif,101_2.tif,genuine
101_1.tif,102_1.tif,impostor
```

`genuine`은 같은 손가락, `impostor`는 다른 손가락입니다. FMR·FNMR·EER을 함께 확인하려면 본인과 타인 쌍을 모두 포함합니다. 전체 평가를 그대로 다시 실행하려면 저장한 CSV를 편집 없이 불러옵니다.

### 지표 읽기

- **FMR**은 타인 비교를 본인으로 받아들인 비율, **FNMR**은 본인 비교를 거부한 비율이며 GUI의 기본 집계에는 본인 비교의 처리 실패도 포함합니다. 앱 시작 시 개별 판정 임계값은 **0.850**입니다. 본인·타인 쌍 모두 같은 임계값을 적용하며 점수가 정확히 0.850이면 수락합니다.
- **EER**은 FMR과 FNMR이 같아지는 지점의 오류율입니다. GUI는 완료된 쌍의 관측 점수들을 임계값으로 살펴봅니다. 정확히 같아지는 지점이 없으면 교차 전후 두 점 중 평균 오류율이 낮은 쪽을 선택합니다. 슬라이더를 움직이면 개별 판정과 현재 FMR·FNMR이 바뀌고, 동일한 비교 목록과 점수의 EER은 유지됩니다. **EER\***은 성공한 비교만 집계합니다. [GUI 지표 계산](../app/fingerprint_image.cpp)
- **FMR100 / FMR1000**은 FMR이 각각 `1% / 0.1%` 이하일 때 가장 낮은 FNMR입니다. **ZeroFMR**은 FMR이 0일 때 가장 낮은 FNMR, **ZeroFNMR**은 FNMR이 0일 때 가장 낮은 FMR입니다.
- **FTE**는 등록 단계의 실패율입니다. **REJgenuine / REJimpostor**는 실제 본인·타인 매칭 시도에서의 실패율입니다. 상세 지표의 `KISA_Compare` 시간은 특징 추출 시간을 제외하며, RAM은 앱·모델·캐시 전체의 Working Set 관측값입니다.

### 보고서와 실행 환경

보고서에 넣을 항목을 선택하고 EER 집계 방식을 **처리 실패 포함 / 성공한 비교만 / 두 방식 모두** 중에서 고릅니다. 문서 형식은 UTF-8 HTML 또는 Microsoft Word에서 열 수 있는 RTF입니다. 그래프를 포함하면 문서 옆의 `<문서 파일명>-graphs/`에 세 그래프를 담은 `evaluation-graphs.pdf`도 저장합니다. 브라우저의 인쇄 명령(Ctrl+P)으로 전체 문서를 PDF로 저장할 수 있습니다.

앱에서 **DB 폴더**와 **알고리즘 DLL**을 직접 선택합니다. DLL은 x64이며 공통 KISA
`KISA_Enroll`, `KISA_Attempt`, `KISA_Compare` C ABI와 `__cdecl` 호출 규약을 따라야 합니다.
템플릿은 최대 1,000,000바이트의 불투명 데이터로 취급하며 정합 점수는 높을수록 유사한 0~1 값입니다.
현재 DeepPrint DLL은 내장 모델을 메모리에서 읽고 같은 폴더의 `onnxruntime.dll`로 추론합니다.
우리 GUI는 선택한 DLL 폴더에 런타임이 없으면 GUI 실행 폴더에서 찾아 임시 실행용 복사본을 준비합니다.
외부 ONNX를 사용하는 이전 DeepPrint DLL을 선택할 때는 해당 버전의 `deepprint_texminu_512.onnx`도 준비합니다. 다른 KISA DLL은 각 알고리즘의 종속 파일 구성을 따릅니다.
기존 배포 폴더에서 DLL만 직접 교체할 때는 앱을 종료한 뒤 교체하고 다시 실행합니다.
처음에는 동시 비교 수 1로 실행하고 DLL의 병렬 호출 지원을 확인한 뒤 늘립니다.
DB는 한 폴더의 `손가락번호_촬영번호.tif` 또는 `.tiff` 파일을 사용합니다.

앱은 매 비교마다 테스트 이미지의 특징을 추출합니다. CSV의 원래 DB 경로를 찾을 수 없으면 같은 이름의 DB 폴더를 먼저 선택한 뒤 불러옵니다. 평가할 DLL은 UI에서 따로 선택합니다.

진행 중이거나 중단된 평가에는 완료 쌍 기준의 잠정 지표를 표시합니다. 보고서는 처리 실패와 미완료 행을 보존합니다. GUI는 별도 작업 프로세스에서 알고리즘 DLL을 실행합니다. API 호출이 120초를 넘으면 해당 프로세스를 종료합니다. **비교 중지**를 눌러도 작업이 5초 안에 응답하지 않으면 작업 프로세스를 종료하고 결과를 회수합니다.

## 평가 보고서

평가 앱의 **보고서 저장**은 실행한 DB, 비교 규칙, 완료 쌍 수와 지표를 함께 기록합니다. FVC2002 전체 원본 3,160쌍에서 11월 26일 구버전의 EER은 6.48%, 현재 배포 DLL은 0.3348%입니다. [이전 GUI 보고서의 점수 분포](../reports/fingerprint-report-20261126-153655.html-graphs/score-distribution.svg) · [현재 배포 DLL의 셀별 실측](../log/fvc-lr-refinement/deployment/cells.csv)

DB별 전처리를 갱신하기 전 평가 그래프도 보관하고 있습니다. [이전 평가의 DET 곡선](../reports/assets/det-curves.svg)
