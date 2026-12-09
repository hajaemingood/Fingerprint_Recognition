# Fingerprint Recognition

고급 객체지향 프로그래밍(SME3007) 팀 프로젝트입니다. Windows용 C++17 DLL은 지문 템플릿을 만들고 정합 점수를 반환합니다. 평가 GUI는 FVC 영상으로 DLL을 실행해 인식 성능과 처리 성능을 측정하고 보고서를 생성합니다.

현재 배포 DLL은 DeepPrint TexMinu(`ft-ordinary-gate`)를 ONNX Runtime CPU에서 실행합니다. 등록·인증 영상마다 질감과 특징점 임베딩을 추출하고, FVC2004에서는 원래 방향과 좌우 반전 방향의 정합 점수를 결합합니다. FVC2002에는 고정 학습률 0.0015로 60스텝 학습한 보정기를 적용합니다. [알고리즘 기술 문서](src/README.md) · [학습 및 배포 검증](log/fvc-lr-refinement/README.md)

## Windows 설치 및 첫 실행

**[Windows x64 설치 파일 다운로드 (v1.0.0 · 242.0 MiB)](https://github.com/hajaemingood/Fingerprint_Recognition/releases/download/windows-v1.0.0/FingerprintLab-Setup-x64.exe)**

Windows 10/11 x64 노트북에서 위 링크를 눌러 `FingerprintLab-Setup-x64.exe`를 내려받습니다. 설치 파일 하나에 배포 GUI, 인식 DLL, ONNX·Visual C++ 런타임, 글꼴, 검증용 지문 3장과 비교 목록이 들어 있습니다. 다운로드 후에는 오프라인으로 설치하고 실행할 수 있습니다. [v1.0.0 릴리스 정보](https://github.com/hajaemingood/Fingerprint_Recognition/releases/tag/windows-v1.0.0)

1. **설치** — EXE를 실행하고 언어와 설치 위치를 확인합니다. 기본 위치는 `%LOCALAPPDATA%\Programs\FingerprintLab`이며 현재 사용자 권한으로 설치됩니다.
2. **실행** — 시작 메뉴에서 **Fingerprint Lab → Fingerprint Lab**을 열고 **성능 분석 시작**을 누릅니다. 시작 메뉴의 **Fingerprint Lab Quick Start**에서도 아래 절차를 볼 수 있습니다.
3. **샘플 불러오기** — **DB 폴더 선택**에서 설치 폴더의 `samples\FVC2004_DB1_B`를 선택합니다. 다음 화면에서 **알고리즘 DLL 선택…**을 눌러 설치 폴더의 `IndustryAlgorithm.dll`을 지정합니다. **비교·실행 설정 → 비교 목록 불러오기**에서 `samples\sample-pairs.csv`를 엽니다.
4. **결과 확인** — **비교 목록 확인 → 비교 실행**을 누르고 두 행이 모두 성공하는지 확인합니다. 기본 임계값 0.850에서 기대하는 점수와 판정은 아래와 같습니다.
5. **보고서 저장** — **보고서 구성 → 보고서 저장**에서 HTML 또는 Word 호환 RTF를 선택합니다. 저장한 파일을 열어 두 점수와 그래프를 확인합니다. 기본 보고서 위치는 `%LOCALAPPDATA%\FingerprintLab\Outputs\reports`입니다.
6. **제거·재설치** — 앱을 닫고 Windows **설정 → 앱 → 설치된 앱 → Fingerprint Lab → 제거**를 선택합니다. 설치 폴더 밖에 저장한 보고서는 보존됩니다. 같은 EXE로 재설치한 뒤 2~4단계를 반복합니다.

| FVC2004 DB1_B 설치 검증 쌍 | 관계 | 기대 점수 | 기대 판정 |
|---|---|---:|---|
| `101_1.tif` ↔ `101_2.tif` | 본인 | 0.922 | 수락 |
| `101_1.tif` ↔ `102_1.tif` | 타인 | 0.712 | 거부 |

**파일 확인** — 수업용 설치 파일은 코드 서명 없이 생성했습니다. 이번 설치 파일의 SHA-256은 `c416a345b3ab27c8fdf185d7520eaf8f86b528cb14cc2061d924a153372bfc27`입니다. 설치 파일이 있는 폴더에서 다음 명령을 실행해 대조할 수 있습니다.

```cmd
certutil -hashfile FingerprintLab-Setup-x64.exe SHA256
```

**실측 결과** — Windows 11 Education x64 빌드 26300.9974에서 관리자 권한 없이 설치하고 시작 메뉴로 실행했습니다. 설치된 19개 파일의 해시가 원본과 일치했습니다. 첫 설치와 재설치 모두 본인 0.922·타인 0.712였고 처리 실패는 0건이었습니다. HTML은 Edge에서 렌더링하고 RTF는 Windows RichEdit로 다시 열어 확인했습니다. 제거 후 앱·바로가기·제거 항목이 사라졌고 사용자 보고서 2개와 그래프 PDF 2개의 해시는 유지됐습니다. [검증 항목별 결과](reports/windows-installer/verification.csv) · [실측 점수](reports/windows-installer/sample-scores.csv) · [설치 파일별 해시](reports/windows-installer/installed-files.csv)

**별도 노트북 검증은 아직 남아 있습니다.** 개발 도구가 없는 Windows x64 노트북에 같은 EXE를 복사하고 네트워크를 끊은 뒤 1~6단계를 수행합니다. Windows 버전, 두 실측 점수, 보고서 저장·제거·재설치 결과를 기록합니다. 설치부터 보고서를 여는 장면까지 녹화하면 해당 노트북에서의 실사용 증빙이 됩니다. 전체 DB의 인식 성능은 아래의 10-ID EER 표를 참조합니다.

**설치본 재생성** — 제작 PC에서 Inno Setup 6과 Microsoft의 재배포용 x64 CRT 폴더를 준비합니다. 저장소 루트에서 아래 두 경로를 실제 위치로 지정해 실행합니다. 스크립트가 기존 `dist` 세 파일의 해시와 CRT의 아키텍처·서명을 확인한 뒤 `dist\installer`에 EXE를 만듭니다. 새로 만든 설치 파일은 전달 전에 해시를 다시 기록합니다. [패키징 스크립트](packaging/windows/build.ps1) · [Inno Setup 설정](packaging/windows/FingerprintLab.iss) · [Microsoft 런타임 배포 안내](https://learn.microsoft.com/en-us/cpp/windows/choosing-a-deployment-method?view=msvc-170)

```cmd
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\windows\build.ps1 -Compiler "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" -CrtDir "C:\path\to\x64\Microsoft.VC143.CRT"
```

## 최종 시연 구성

저장소 루트에서 `.\dist\fingerprint_compare.exe`를 실행한 뒤 **01 실험 설정 → 알고리즘 DLL 선택…**에서 같은 폴더의 `IndustryAlgorithm.dll`을 선택합니다. 외부 Windows x64 KISA 평가기에는 `dist/`의 `IndustryAlgorithm.dll`과 `onnxruntime.dll` 두 파일을 함께 전달합니다.

배포 `IndustryAlgorithm.dll`의 SHA-256은 `979ea897c96dfde6bfd03dad1d1189c7dc4bdb2d08b04f179d337d56164467e5`입니다. PowerShell에서 `Get-FileHash .\dist\IndustryAlgorithm.dll, .\dist\onnxruntime.dll`로 두 파일을 확인할 수 있습니다. VS Code의 **Ctrl+Shift+B**는 확정된 C++ 소스를 빌드·테스트해 `build/local-demo/`에 설치하고, **F5**는 이곳의 GUI를 실행합니다. 배포본 시연에는 `dist/`의 GUI를 사용할 수 있습니다. [설치된 DLL·런타임 해시](log/fvc-lr-refinement/deployment/package.csv) · [배포 계수와 빌드 해시](log/fvc-lr-refinement/build-02-fixed150.json)

### 최종 배포 DLL의 전체 10-ID EER

세 DB 각각의 손가락 101~110을 8회씩 촬영한 **전체 원본 240장**이 기준입니다. 노이즈는 등록·인증 양쪽에 적용했습니다. 각 셀은 서로 다른 촬영본 3,160쌍이며, 원본 3셀과 노이즈 90셀에서 총 **293,880쌍**을 비교했습니다. 아래 노이즈별 값은 공식 시드 5개의 EER을 동일 가중 평균한 백분율입니다. [배포본 93개 셀](log/fvc-lr-refinement/deployment/cells.csv) · [DB별 집계](log/fvc-lr-refinement/deployment/summary.csv)

| DB · EER (%) | 원본 | 가우시안 σ=5 | σ=20 | σ=40 | 흑백 점 | 스페클 | 혼합 | 양측 노이즈 평균 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| FVC2000 DB3_B | 0.8259 | 0.9137 | 1.7356 | 0.8433 | 1.1746 | 1.0903 | 2.1166 | 1.3123 |
| FVC2002 DB2_B (저장소 표기) | 0.3348 | 0.5382 | 2.1329 | 7.1632 | 0.4816 | 1.4380 | 3.9955 | 2.6249 |
| FVC2004 DB1_B | 1.4087 | 1.6964 | 2.0417 | 3.0486 | 2.1617 | 2.7946 | 2.7034 | 2.4077 |
| **세 DB 동일 가중 평균** | **0.8565** | **1.0494** | **1.9701** | **3.6850** | **1.2727** | **1.7743** | **2.9385** | **2.1150** |

세 DB 평균은 원본 목표선 0.5%까지 **0.3565%p**, 양측 노이즈 목표선 1.5%까지 **0.6150%p**가 남았습니다. 직전 배포본 대비 FVC2002 원본 EER은 0.6870%에서 0.3348%로, 양측 노이즈 EER은 3.0705%에서 2.6249%로 낮아졌습니다. 운영 임계값 0.743에서 오수락은 4,207건에서 3,663건으로, 오거부는 175건에서 167건으로 줄었습니다. 양측 σ=40에서는 오거부가 59건에서 66건으로 늘었습니다. FVC2000·2004의 195,920쌍은 모두 직전 배포본과 점수가 같았습니다. [조건별 변화](log/fvc-lr-refinement/official/conditions.csv) · [쌍별 검증](log/fvc-lr-refinement/official/verification.json)

FVC2004 원본 EER은 1.4087%로 이 DB의 목표선 1%까지 **0.4087%p**가 남았습니다. 가장 어려운 단일 노이즈 조건은 FVC2002의 양측 가우시안 σ=40으로, 5개 시드 평균 EER은 7.1632%였습니다. [조건별 원자료](log/fvc-lr-refinement/deployment/cells.csv)

### 실험에서 배포본까지

아래의 두 EER 열은 각 단계에 배포한 DLL을 **세 DB 전체 10-ID**에서 측정한 값입니다. 첫 행은 센서별 보정 도입 당시 기록의 표시 정밀도를 따릅니다. 초기 미세조정부터 마지막 오거부 실험까지 57개 연구 기록을 찾아볼 수 있습니다. [전체 실험 색인](reports/final-course-refactor/experiments.csv)

| 배포에 반영한 변경 | 세 DB 원본 EER | 세 DB 양측 노이즈 EER | 해당 단계에서 확인한 효과 |
| --- | ---: | ---: | --- |
| 센서별 저랭크 보정기와 분기 가중치 | 1.032% | 2.480% | 세 DB의 원본 평균이 직전 2.252%에서 낮아졌습니다. [센서별 학습·비교](log/fvc-benchmark-adapters/RESULTS.md) |
| FVC2002의 조건부 방향성 필터 | 1.0317% | 2.3928% | FVC2002 노이즈 평균이 3.3325%에서 3.0705%로 낮아졌습니다. [배포 전후 전체 10-ID 행](log/fvc-dist-study/final/summary.csv) |
| FVC2004 흑백 점 복원과 단측 점수 교차 확인 | 1.0317% | 2.3445% | FVC2004 원본은 1.5823%였고 노이즈는 2.7956%에서 2.6506%로 낮아졌습니다. [교체 검증](log/fvc2004-repair-crosscheck-deployment/README.md) |
| FVC2004 원본 방향·좌우 반전 점수 결합 | 0.9739% | 2.2635% | FVC2004 원본이 1.4087%, 노이즈가 2.4077%로 낮아졌습니다. [설치된 DLL의 집계](log/fvc2004-reflection-deployment/summary.csv) |
| **최종 배포** · FVC2002 보정기 고정 학습률 0.0015, 60스텝 | **0.8565%** | **2.1150%** | FVC2002 원본과 노이즈가 모두 낮아지고, 다른 두 DB의 195,920쌍은 점수가 일치했습니다. [학습률 대조와 배포 검증](log/fvc-lr-refinement/README.md) |

| 실험 계열 | 확인한 결과와 채택 판단 |
| --- | --- |
| 공통 백본과 데이터 증강 | 질감·특징점 분기, 미세조정할 층과 스텝 수, 원본·증강 혼합, 구분이 어려운 타인 쌍을 비교했습니다. 최종 공통 백본은 두 투영층을 20스텝 미세조정한 `ft-ordinary-gate`입니다. [초기 증강 실험](log/fvc-augmentation-tuning-20261126/conclusion.txt) · [백본 선정](log/gate-finetune/RESULTS.md) |
| 전처리·정합 | ROI·중심 정렬, 공간적으로 분포한 대응점, 질감·특징점 가중치, 강한 잡음 필터를 시험했습니다. 정합·점수 결합 18개 후보 중 개발 승격은 0개였습니다. FVC2002의 패치 유사도 필터는 개발 σ=40 EER과 오수락을 늘렸고, FVC2004 국소 융선 이동은 타인 쌍과 구분할 근거가 부족했습니다. [18개 후보](log/fvc-large-study/README.md) · [위치·방향 실험](log/fvc-view-tensor/README.md) · [전체 10-ID 실험](log/fvc-full-nlm-ridges/README.md) |
| FVC2004 잡음·특징점 | 전체 영상 또는 전경만으로 켜는 중값 필터는 두 개발 시드 모두 노이즈 EER이 올랐습니다. 약한 노이즈에서 재검출되는 점만 사용한 정합은 원본 EER과 오거부를 늘렸고, 스페클의 대비 손실은 보류한 개발 손가락에서 일관되게 재현되지 않았습니다. [조건부 중값 필터](log/fvc2004-conditional-median/README.md) · [가우시안·스페클](log/fvc2004-gaussian-speckle/README.md) · [특징점 반복성](log/fvc2004-point-repeatability/README.md) |
| 학습률과 스케줄 | FVC2004 후보 DLL 8개를 세 DB 전체에서 다시 비교했습니다. 코사인 감쇠율 0.003→0.0003은 FVC2004 원본·노이즈 EER을 모두 낮췄지만, 운영점 0.855에서 오거부가 824건에서 924건으로 늘어 제외했습니다. [후보별 공식 비교](log/fvc-lr-all-db-review/README.md) |
| 마지막 오거부 보존 실험 | 분기별 학습률을 달리한 후보에 본인 쌍 보조 손실을 추가했습니다. 선택한 60쌍에서 추가 손실이 모두 0이어서 직전 후보와 개발 41,080쌍의 점수가 같았습니다. 배포본 대비 오거부가 333건에서 352건으로 늘어 개발에서 종료했고, 위 최종 배포본을 확정했습니다. [학습률 순서·분기 실험](log/fvc-lr-order-branches/README.md) · [최종 판정과 촬영본별 기록](log/fvc2004-final-fr-guard/README.md) |

### 특징 추출과 정합

1. **공통 모델과 학습.** 세 DB 원본 240장과 그 증강 데이터를 사용해 사전학습 DeepPrint의 마지막 두 투영층을 20스텝 추가 학습했습니다. 등록과 인증은 같은 모델로 질감 256차원과 특징점 256차원을 추출합니다. 같은 센서의 두 템플릿을 비교할 때는 센서별 저랭크 보정기를 적용한 뒤 분기별 코사인 점수를 결합합니다. 센서 보정기 학습은 공통 모델을 고정해 FVC2000·2004는 각각 20스텝, FVC2002는 60스텝 수행했습니다. [공통 모델 학습](log/gate-finetune/RESULTS.md) · [센서 보정 학습](log/fvc-benchmark-adapters/RESULTS.md)
2. **FVC2000·FVC2002.** FVC2000은 전체 영상으로 추출하고 질감·특징점 점수를 50:50으로 결합합니다. FVC2002는 3×3 중값 필터를 적용한 뒤, 원본과 필터 영상의 평균 절대 차이가 21.09145 이상이면 16×16 블록의 잡음량과 융선 방향 일관성을 확인해 해당 블록을 융선 방향으로 평활화합니다. 분기 비율은 22:78입니다. [FVC2002 방향성 필터 검증](log/fvc-dist-study/README.md) · [고정한 빌드 설정](log/fvc2004-reflection-typicality/frozen.json)
3. **FVC2004 전처리와 복원.** 지문 전경에 20% 여백을 둔 영역을 299×299 입력에 맞추고 전경 중심을 영상 중앙 쪽으로 보정합니다. 고립된 흑백 점을 복원하면서 픽셀이 바뀐 경우 원 영상과 복원 영상의 특징을 함께 저장합니다. 양측 복원 후 점수가 낮아지면 그 값을 사용합니다. 점수가 높아질 때는 등록만 복원한 비교와 인증만 복원한 비교가 모두 원래 점수를 넘을 때만 상승분을 허용합니다. 각 비교의 질감·특징점 비율은 22:78입니다. [복원 및 교차 확인 구현](log/fvc2004-repair-crosscheck-validation/frozen-api.cpp)
4. **FVC2004 반전 결합.** 등록·인증 각각의 입력을 원래 방향과 좌우 반전 방향으로 추출합니다. 같은 방향끼리 비교한 두 점수를 0~1,000점 정수로 환산해 원래 방향 점수에 보정을 더합니다. 보정값은 `floor((반전 점수 − 원래 점수) / 4 + 7 + 0.5)`이며 ±30점으로 제한합니다. 최종 점수는 0~1,000점으로 제한한 뒤 1,000으로 나누어 반환합니다. 반전 오프셋 +7은 개발 손가락 다섯 개의 원본에서 정했습니다. [배포 구현](log/fvc2004-reflection-typicality/reflection.inc) · [선정 기준](log/fvc2004-reflection-typicality/protocol.json)

이번 변경은 FVC2002 비교 계수에만 적용되므로 직전 배포본에서 등록한 템플릿을 그대로 사용할 수 있습니다. FVC2004의 반전 결합은 양쪽 모두 반전 정보를 포함한 템플릿일 때 작동하며, 이전 형식이 포함된 쌍은 원래 방향으로 비교합니다. 반전 기능을 처음 도입했을 때 FVC2004 개발 원본 10장의 추출 시간 중앙값은 251.2ms에서 516.8ms로, 템플릿 크기 중앙값은 2,064바이트에서 4,136바이트로 늘었습니다. [기존 템플릿 대조](log/fvc-lr-refinement/deployment/cells.csv) · [반전 도입 당시 실측](log/fvc2004-reflection-typicality/benchmark.csv)

### EER 측정과 재현

- **비교 쌍.** DB마다 손가락 101~110의 원본 80장에서 가능한 서로 다른 촬영본 조합을 한 번씩 비교합니다. 각 DB·조건·시드당 3,160쌍으로, 같은 손가락의 본인 쌍이 280개, 서로 다른 손가락의 타인 쌍이 2,880개입니다. 같은 촬영본에서 나온 원본·증강본끼리의 비교는 제외합니다.
- **평가 범위.** 배포 설정을 고정하고 원본 1조건과 양측 노이즈 6조건 × 5개 시드(10501·10513·10529·10531·10559)를 평가했습니다. 원본 240장은 공통 모델의 미세조정에도 쓰였고, 배포 센서 계수와 반전 결합을 정할 때 사용한 손가락도 전체 평가에 포함됩니다. 결과는 저장소의 세 DB와 해당 배포 계수에서 측정한 성능입니다. [학습 및 설정 기록](log/fvc2004-reflection-typicality/README.md)
- **양측 노이즈.** 등록·인증 양쪽에 가우시안 σ=5·20·40, 흑백 점(검정 2%·흰색 2%), 스페클(곱셈 잡음 표준편차 0.15), 혼합의 6조건을 적용합니다. 혼합은 촬영본마다 앞선 다섯 변형 중 하나를 선택합니다. DB·조건·시드별 EER을 먼저 계산한 뒤 시드 → 조건 → DB 순으로 동일 가중 평균합니다. 원본은 DB만 평균합니다. 고정점 오수락·오거부를 셀별 EER과 따로 계산하며, 배포 평가의 고정 임계값은 FVC2000·2002·2004 순으로 0.833·0.743·0.855입니다. [조건·시드별 EER과 운영점](log/fvc-lr-refinement/deployment/cells.csv)

공식 전체 평가기는 C++17 실행 파일 `verify_fvc.exe`입니다. 원본 9,480쌍과 양측 노이즈 284,400쌍의 순서·정수 점수, 셀별 EER·운영점과 템플릿을 동결 당시의 기록과 대조합니다. 선택한 출력 폴더에 `cells.csv`, `summary.csv`, `package.csv`를 기록합니다. [수업 제출본 사용법](docs/course.md) · [설치본 검증 결과](log/fvc-lr-refinement/deployment/summary.csv) · [공식 기준](tests/fixtures/full-fvc/reference-lr150.csv)

수업 제출본은 C++17로 DLL·GUI·평가기·테스트를 빌드합니다. 공개 KISA 함수는 등록·인증·비교를 연결하고, 센서별 보정과 분기 결합은 `sensor_matcher`, FVC2004 복원·반전 템플릿 해석은 `fvc2004_template`에서 담당합니다. 제출본에는 확정 모델과 계수, 원본 TIFF 240장, 검증 기준 벡터, GUI 보고서와 글꼴을 함께 넣습니다. 과거 학습 코드와 후보 파일은 연구 기록에서 찾을 수 있습니다. [제출 파일 목록](reports/final-course-refactor/files.csv) · [정리한 링크 중간 파일](reports/final-course-refactor/cleanup.csv) · [GUI 촬영본 쌍 검증](reports/final-course-refactor/gui.csv)

리팩토링 후 독립 제출본에서 공식 노이즈를 다시 생성하고 새 DLL로 93셀·293,880쌍을 직접 채점했습니다. 모든 셀의 템플릿·순서별 점수 해시가 배포 기록과 일치했고 추출·비교 실패는 0건이었습니다. 배포본과 리팩토링 빌드의 DLL 해시는 서로 다르며, 위 EER 표는 두 빌드에서 동일하게 재현됐습니다. [새 빌드 실측 93셀](reports/final-course-refactor/cells.csv) · [DB별 결과](reports/final-course-refactor/summary.csv) · [배포본·새 빌드 해시](reports/final-course-refactor/assets.csv) · [배포본 6조건 재집계](reports/final-course-refactor/deployment-conditions.csv)

저장소 루트의 Windows 명령 프롬프트에서 실행합니다. 세 번째 명령은 모델·계수·SDK·원본 240장과 빌드에 필요한 C++ 소스만 선별한 제출용 폴더를 만듭니다. 평가 결과와 제출본에는 새 출력 경로를 사용합니다.

```cmd
powershell -NoProfile -ExecutionPolicy Bypass -File tools\build-release.ps1
build\local-demo\verify_fvc.exe build\local-demo\IndustryAlgorithm.dll build\full-fvc-results
build\dependencies\cmake\bin\cmake.exe -P cmake\ExportCourse.cmake
```

### 센서별 보정 도입 당시의 검증 결과

세 DB 평균 EER은 원본에서 **2.252% → 1.032%**, 양쪽에 노이즈를 적용했을 때 **3.449% → 2.480%**로 낮아졌습니다. 아래 표는 FVC2002에만 20스텝 보정을 적용한 이전 배포본과 당시의 센서별 보정 DLL을 같은 쌍으로 비교한 결과입니다. [원본·노이즈 실측](log/fvc-benchmark-adapters/summary.csv)

| DB | 원본 EER · 보정 도입 전 → 당시 후보 | 양쪽 노이즈 평균 EER · 보정 도입 전 → 당시 후보 |
| --- | ---: | ---: |
| FVC2000 | 1.409% → **0.826%** | 1.602% → **1.312%** |
| FVC2002 | 3.522% → **0.687%** | 5.298% → **3.333%** |
| FVC2004 | 1.825% → **1.582%** | 3.446% → **2.796%** |

DB마다 보정 학습에 사용한 원본 80장으로 본인 280쌍과 타인 2,880쌍을 비교했습니다. 노이즈 EER은 등록·인증 양쪽에 잡음을 적용한 6조건 × 5시드의 평균입니다. 당시 발표 DLL과 실험 DLL은 원본 9,480쌍에서 모두 같은 점수를 반환했습니다. [당시 발표 빌드 쌍별 대조](log/fvc-benchmark-adapters/release-parity.csv)

발표 모델은 동일한 원본 3개 DB에서 확인된 평균 EER을 기준으로 선택했습니다. 비교한 `sensor-hard-gate`는 2.504%, 가우시안 타인 쌍 재배정 후보는 2.445%였습니다. 양측 노이즈 결과는 `sensor-hard-gate`의 3.771%와 동일한 5개 시드에서 비교한 값입니다. [추가 학습](log/gate-finetune/RESULTS.md) · [타인 쌍 재배정](log/gaussian-mining/RESULTS.md)

후속 실험에서는 새로운 노이즈 시드 5개로 이전 발표본 ID-B와 혼동하기 쉬운 타인 쌍을 학습한 후보를 다시 비교했습니다. 이 시드에서 세 DB 평균 EER은 4.74% → 3.97%였고, FVC2000에서는 2.18% → 2.43%였습니다. [후속 실험의 DB별 결과](log/id-b-refinement/RESULTS.md)

다음 실험에서는 FVC2000의 질감 비중을 50%로 높이고 FVC2002의 전경을 융선 방향으로 보정했습니다. 새 시드 5개에서 직전 실험 DLL과 같은 쌍으로 비교한 결과, 양쪽 노이즈 평균 EER은 4.07% → 3.82%였습니다. [센서별 변경과 당시 DLL 검증](log/sensor-positive/RESULTS.md)

GUI 기본 규칙은 DB당 160쌍(본인 70·타인 90)입니다. 원본 EER을 재현하려면 해당 DB의 3,160쌍 CSV를 **불러오기**로 연 뒤 발표 DLL을 선택하고 비교를 실행합니다. [목록 생성과 배포 검증](log/id-b-release/README.md)

### 11월 26일 기준 모델과 당시 미세조정 실험

C++에서 A(두 투영층), B(질감 마지막 Inception C와 투영층), C(특징점 마지막 Conv와 투영층)를 각각 12스텝 학습했습니다. DB마다 손가락 ID를 **학습 4개·검증 3개·최종 확인 3개**로 나눴습니다. 검증에서 선택된 조합은 **A의 4스텝 체크포인트, 질감·특징점 0:100**입니다. 아래 수치는 모두 같은 세 DB에서 측정한 EER입니다. [분할 목록](log/fvc-branch-tuning-20261126/split.csv) · [후보 선택](log/cpp-port-verification/branch-selection.csv) · [후보 KISA 결과](log/cpp-port-verification/branch-kisa-parity.csv)

| 모델과 평가 범위 | DB당 비교 수 | FVC2000 | FVC2002 | FVC2004 |
| --- | ---: | ---: | ---: | ---: |
| 시연 모델 22:78 · 전체 원본 | 3,160쌍 | 2.64% | 6.48% | 4.78% |
| 후보 A 0:100 · 전체 원본 | 3,160쌍 | 3.66% | 6.30% | 5.65% |

전체 원본에서 후보 A는 FVC2002의 EER을 낮췄지만 FVC2000·FVC2004에서는 오류가 늘었습니다. 당시 시연에는 **사전학습 모델과 22:78**을 채택했습니다. 별도의 증강 실험은 원본과 변형을 섞어 학습하고 원본으로 최종 확인했습니다. [학습과 비율 변경을 분리한 4조건 비교](src/README.md#12-experimental-results-and-limitations) · [증강 실험 기록](log/fvc-augmentation-tuning-20261126/conclusion.txt)

## 새 PC에서 처음부터 실행 (Visual Studio 2022·2026 공통)

현재 배포본을 그대로 실행하려면 검증된 `dist/` 패키지를 사용합니다. 아래 절차는 새 클론에서 **기본 Release 구성**을 빌드해 `build/local-demo/`에 설치합니다. 정식 C++ 빌드에는 배포본의 FVC2004 흑백 점 복원과 좌우 반전 정합이 포함됩니다. [공식 평가기](tools/evaluation/full_fvc.cpp) · [고정된 빌드 옵션](log/fvc2004-reflection-typicality/frozen.json)

`ui-*`, `deepprint-release` 프리셋은 Visual Studio 버전 이름에 묶이지 않는 Ninja + MSVC 구성입니다.
기존 `vs2022-*` 프리셋은 VS 2022 전용으로 그대로 유지합니다.

**필요한 것:** Visual Studio 2022 이상의 **C++를 사용한 데스크톱 개발** 워크로드(Windows용 C++ CMake 도구 포함), CMake 3.20 이상, Ninja

1. **모델과 ONNX Runtime 준비** — x64 Developer PowerShell에서 저장소 루트로 이동해 [DeepPrint 최초 빌드 준비](#deepprint-최초-빌드-준비)의 명령을 그대로 실행합니다.
   완료되면 사전학습 ONNX와 `build/dependencies/onnxruntime/`가 생깁니다. 다음 단계의 CMake 구성이 `models/release/deepprint_ft_ordinary_gate.onnx`를 복원합니다.
2. **DLL과 UI 빌드** — Visual Studio에서 **로컬 폴더 열기**로 저장소 루트를 열고, 상단 구성에서 `deepprint-release`를 선택한 뒤
   **빌드 → 모두 빌드**를 실행합니다. 명령줄에서는 아래처럼 x64 개발자 셸에서 실행합니다.

   ```powershell
   # Developer PowerShell for VS는 기본이 x86이므로 x64로 전환합니다.
   & "$env:VSINSTALLDIR\Common7\Tools\Launch-VsDevShell.ps1" -Arch amd64 -HostArch amd64
   cd <저장소 경로>
   cmake --preset deepprint-release
   cmake --build --preset deepprint-release
   ctest --preset deepprint-release   # 통과 후 설치
   cmake --install build/deepprint-release --prefix build/local-demo
   ```

3. **실행** — `build/local-demo/`에 `fingerprint_compare.exe`, `IndustryAlgorithm.dll`,
   `onnxruntime.dll`이 함께 생성됩니다. 앱을 실행하고 **알고리즘 DLL 선택**에서
   같은 폴더의 `IndustryAlgorithm.dll`을 선택합니다.

UI만 수정할 때는 `ui-release`(또는 `ui-debug`)를 선택합니다. 출력은 `build/ui-release/fingerprint_compare.exe`이며,
이후 알고리즘을 교체할 때는 전달받은 두 DLL을 같은 폴더에 두고 새 `IndustryAlgorithm.dll`을 선택합니다.
MSYS2 MinGW g++ 환경에서는 `ui-release-mingw`를 사용하며 `g++`, `mingw32-make`가 PATH에 있어야 합니다.

| 프리셋 | 컴파일러 | 빌드 대상 | 출력 폴더 |
| --- | --- | --- | --- |
| `ui-release` / `ui-debug` | MSVC (VS 2022·2026) | UI | `build/ui-release`, `build/ui-debug` |
| `ui-release-mingw` | MSYS2 g++ | UI | `build/ui-release-mingw` |
| `deepprint-release` | MSVC (VS 2022·2026) | DeepPrint DLL + UI + 테스트 | `build/deepprint-release` |

**문제 해결**

- `cmake`를 찾을 수 없음: 일반 PowerShell이 아니라 Developer PowerShell(또는 VS 터미널)에서 실행합니다.
- `CMakeLists.txt:37`의 "DeepPrint requires a Windows x64 build": x86 셸에서 구성된 경우입니다. 위의 x64 전환 후
  `cmake --preset deepprint-release --fresh`를 실행하거나, VS에서 **프로젝트 → CMake 캐시 삭제 및 다시 구성**을 실행합니다.
- 빌드 직후 VS 테스트 메뉴에서 "Process not started"가 나오면 잠시 후 `ctest --preset deepprint-release`로 다시 확인합니다.

### 기존 VS 2022 전용 프리셋

VS 2022에서는 기존 `vs2022-*` 프리셋도 그대로 사용할 수 있습니다. UI만 개발하고 받은 DLL을 연결할 때는 다음 설정을 사용합니다.

```powershell
cmake --preset vs2022-ui-only
cmake --build --preset vs2022-ui-release
```

Visual Studio에서 F5로 실행할 때는 저장소 루트 폴더를 열고 다음을 설정합니다.

1. 상단 구성을 `vs2022-ui-release`로 선택하고 CMake 생성 완료를 기다립니다.
2. 상단 **시작 항목 선택**에서 `fingerprint_compare.exe (Release\fingerprint_compare.exe)`를 선택합니다. `(설치)` 항목은 선택하지 않습니다.
3. 시작 항목이 보이지 않으면 솔루션 탐색기의 **솔루션과 사용 가능한 보기 간 전환 → CMake 대상 뷰**로 전환합니다.
4. **F5**를 누르면 Visual Studio가 UI를 빌드하고 디버깅을 시작합니다.

시작 항목 선택은 PC별 Visual Studio 설정입니다. 새로 클론한 팀원도 처음 한 번 설정해야 합니다.

출력은 `build/vs2022-ui/Release/fingerprint_compare.exe`입니다. 앱 화면은 DLL이 없어도 열립니다.
평가 시 알고리즘 팀에서 받은 x64 DLL과 필요한 모델·런타임을 준비하고 앱에서 DLL과 DB를 선택합니다.
현재 DeepPrint의 모델은 알고리즘 DLL에 내장되며, GUI는 선택 DLL 폴더 또는 실행 파일 폴더에서 런타임을 찾습니다.
저장소의 `build/`, `dist/`, `.vs/`를 다른 PC의 빌드 캐시로 재사용하지 않습니다.
배포 폴더를 옮겨 실행하는 것과 저장소를 새로 클론해 컴파일하는 것은 별도 절차입니다.

Visual Studio에서 `vs2022-debug`를 선택하고 시작 항목을 `fingerprint_compare.exe`로 지정합니다.
기본 `vs2022-x64` 구성은 **DeepPrint DLL과 UI를 함께 빌드**합니다.
명령줄에서는 `cmake --preset vs2022-x64` 후 `cmake --build --preset vs2022-debug`를 실행합니다.
출력 위치는 `build/vs2022-deepprint/Debug/`입니다.

실행 폴더에는 `fingerprint_compare.exe`, `IndustryAlgorithm.dll`, `onnxruntime.dll`이 함께 있어야 합니다.
빌드 시 `models/release/`의 ONNX를 알고리즘 DLL 리소스에 포함하고, `build/dependencies/onnxruntime/`의 런타임 DLL을 실행 폴더로 복사합니다. 새 PC에서 저장소를 내려받을 경우 이 파일들은
Git에 포함되어 있지 않으므로 아래 최초 빌드 준비 절차를 먼저 수행해야 합니다.
모델 기준 벡터는 `tests/fixtures/deepprint/`에 저장하고 CTest로 실제 C++ 추론과 대조합니다.

## 평가 앱 사용

점수 분포는 집단별 합계가 100%가 되도록 정규화합니다. **분포 확대 보기 / 전체 0~1 보기**와
**20·40·60개 구간**을 선택할 수 있고, 겹치는 부분은 보라색으로 표시합니다.
보라 점선은 EER 기준, 회색선은 현재 개별 판정 기준입니다. 분포 확대나 구간 수를 바꿔도
원래 점수·EER 계산은 바뀌지 않습니다. 평균 점수 카드에는 표준편차를 함께 표시합니다.
보고서의 분포 그래프는 기존 20개 구간 전체 범위 형식을 유지합니다.


| 단계 | 조작과 결과 | 평가에서의 의미 |
| --- | --- | --- |
| **01 실험 설정** | DB와 x64 DLL을 지정합니다. 등록·본인·타인 규칙과 동시 비교 수(1~16)를 설정하고 **새 비교 목록 만들기**를 누릅니다. 저장한 목록은 **불러오기**로 재사용할 수 있습니다. | 비교 대상과 정답을 먼저 확정합니다. 같은 손가락의 다른 촬영본은 본인, 다른 손가락의 촬영본은 타인 비교입니다. 동일 이미지의 자기 비교는 제외합니다. |
| **02 비교 실행 · 결과** | **비교 실행**을 누르면 앱이 `Enroll → Attempt → Compare` 순서로 KISA 함수를 호출합니다. 비교별로 실제 관계, 점수, 판정·처리 상태와 시간을 확인합니다. **전체 저장**은 비교 쌍과 실행 순서를 CSV로 저장합니다. | 어떤 파일에서 오인식·미인식 또는 처리 실패가 나왔는지 추적할 수 있는 쌍별 기록입니다. 실행이 시작되면 03 화면으로 이동합니다. |
| **03 인식 성능** | 본인·타인 점수 분포, 임계값별 오류율, DET 곡선을 확인합니다. **개별 비교 판정 기준** 슬라이더로 기준을 바꾸면 현재 FMR·FNMR이 갱신됩니다. | 본인과 타인의 점수를 얼마나 잘 구분하는지 봅니다. EER과 그 추정 임계값은 앱이 전체 점수에서 자동 계산합니다. |
| **04 처리 성능** | 전체 경과 시간, 성공 처리량, 평균·P95 비교 지연, 이미지 읽기·등록 준비와 비교에 걸린 시간, 병렬 작업 현황을 확인합니다. | 인식률과 별도로 실행 비용을 측정합니다. P95는 성공 비교의 약 95%가 그 시간 이내에 끝났음을 뜻합니다. 전체 경과 시간에는 준비 단계도 포함됩니다. |
| **05 평가 요약** | **핵심 결과 / 상세 지표 / 그래프**에서 오류율, 실패 건수, API 호출 시간, 템플릿 크기와 메모리를 확인하고 **보고서 저장**을 누릅니다. | 동일한 실행의 정확도와 처리 성능을 비교 가능한 문서로 남깁니다. 임계값 그래프에서 EER·FMR100·FMR1000·ZeroFMR·ZeroFNMR을 실제 측정 지점에 연결해 표시합니다. |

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
- **EER**은 FMR과 FNMR이 같아지는 지점의 오류율입니다. GUI는 완료된 쌍의 관측 점수들을 임계값으로 살펴봅니다. 정확히 같아지는 지점이 없으면 교차 전후 두 점 중 평균 오류율이 낮은 쪽을 선택합니다. 슬라이더를 움직이면 개별 판정과 현재 FMR·FNMR이 바뀌고, 동일한 비교 목록과 점수의 EER은 유지됩니다. **EER\***은 성공한 비교만 집계합니다. [GUI 지표 계산](app/fingerprint_image.cpp)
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

### 평가 GUI의 객체지향 설계

| 설계 원리 | 코드에서 확인할 동작 |
| --- | --- |
| 캡슐화와 객체 수명 | `EvaluationSession`은 실행할 비교 목록의 사본, 스레드, 중지 요청과 결과를 관리합니다. GUI는 `start`, `requestStop`, `snapshot`으로 실행을 제어합니다. 각 결과는 원래 쌍의 행에 기록되고 세션이 소멸할 때 작업 스레드도 종료됩니다. 단일 DLL 평가와 여러 DLL의 순차 평가가 이 클래스를 공유합니다. [평가 세션](app/evaluation_session.cpp) |
| 추상 인터페이스와 다형성 | `ReportData`가 해당 실행의 통계, 지표, 오류 쌍과 선택한 항목을 구성합니다. 저장할 확장자에 따라 `ReportWriter::write`가 HTML 또는 RTF 구현을 호출합니다. 두 형식은 같은 점수와 지표를 읽고, 표·그래프 배치는 각 작성기가 담당합니다. [공통 형식과 인터페이스](app/report_data.h) · [HTML](app/html_report_writer.cpp) · [RTF](app/rtf_report_writer.cpp) |

CTest의 `gui_evaluation_session`은 실제 DLL로 순차·병렬 점수와 행 순서, 중지 후 재실행, 중복 시작과 DLL 오류 처리를 확인합니다. [회귀 테스트](tests/test_evaluation_session.cpp)

---


## 프로젝트 목표

| 사용 목적 | 빌드 또는 실행 경로 |
| --- | --- |
| Windows 성능 평가 | `fingerprint_compare.exe`에서 DLL, FVC DB, 비교 규칙을 선택하고 HTML 또는 RTF 보고서 저장 |
| DeepPrint DLL 빌드 | `FINGERPRINT_DEEPPRINT=ON`으로 `IndustryAlgorithm.dll`과 런타임 파일 생성 |
| 노이즈·회전·밝기 강건성 평가 | `augment_fvc.exe`로 증강 영상을 만들고 `evaluate_noise.exe`로 같은 쌍을 일괄 비교 |

KISA 인터페이스는 [include/kisa_api.h](include/kisa_api.h)에 정의되어 있습니다.

| 함수 | 역할 |
| --- | --- |
| `KISA_Enroll` | 등록 영상 한 장에서 특징량을 추출해 등록 템플릿을 생성합니다. |
| `KISA_Attempt` | 비교 영상 한 장에서 특징량을 추출해 비교 템플릿을 생성합니다. |
| `KISA_Compare` | 두 템플릿을 비교해 0~1 범위의 정합 점수를 반환합니다. |

DLL은 좌상단부터 연속으로 저장된 8비트 회색조 픽셀 배열을 받습니다. 호출자는 등록·비교용 템플릿 버퍼를 각각 1,000,000바이트, 오류 메시지 버퍼를 256바이트로 할당하고, 추출 함수가 돌려준 실제 길이만큼 템플릿을 저장합니다. 현 배포본에서 FVC2000·2002의 템플릿은 2,056바이트입니다. FVC2004는 양 방향 특징과 필요할 때 복원 특징까지 저장하므로 실측 크기는 원본에서 4,136바이트, 양측 σ=40 표본에서 8,248바이트였습니다(중앙값). [템플릿 크기 측정](log/fvc2004-reflection-typicality/benchmark.csv)

## 파일 구조

```text
Advanced_OOP/
├── README.md
├── CMakeLists.txt                    # DLL, 평가 앱, 일괄 평가 도구, 테스트
├── CMakePresets.json                 # Visual Studio·MinGW 빌드 프리셋
├── .gitignore                        # 로컬 빌드 및 실험 산출물 제외
├── .vscode/
│   ├── tasks.json                    # VS Code 빌드 작업
│   └── launch.json                   # 평가 앱 디버그 실행
├── include/
│   ├── kisa_api.h                    # KISA 공개 함수와 버퍼 규약
│   └── image_format.h                # iType별 입력 영상 크기
├── src/
│   ├── README.md                     # 알고리즘, 호출 관계, 학습 및 검증 결과
│   ├── api/kisa_api.cpp              # DLL 진입점과 오류 처리
│   ├── feature/
│   │   ├── feature_extractor.h       # 특징 추출 인터페이스
│   │   ├── deepprint_extractor.cpp    # ONNX Runtime CPU 추론
│   │   ├── deepprint_preprocessing.{h,cpp}
│   │   ├── fingerprint_features.h    # 512차원 특징 자료형
│   │   ├── fvc2004_template.h        # 원본·복원·좌우 반전 템플릿 읽기·쓰기
│   │   └── template_manager.{h,cpp}   # 템플릿 직렬화·복원
│   ├── experiments/fvc_augmentation.json # 알고리즘 실험의 증강 조건
│   └── matching/
│       ├── fingerprint_matcher.{h,cpp} # 분기별 코사인 점수와 가중합
│       └── sensor_matcher.{h,cpp}      # 센서별 보정 계수와 분기 비율 적용
├── app/
│   ├── main.cpp                      # Windows GUI 진입점
│   ├── comparison_window.{h,cpp}     # Win32 화면, 평가 조작과 결과 표시
│   ├── evaluation_session.{h,cpp}    # 평가 수명, 중지·진행 상태와 결과 회수
│   ├── report_data.h                 # 공통 보고서 데이터와 ReportWriter 인터페이스
│   ├── evaluation_report.cpp         # 지표와 문서 항목 구성, 파일 저장
│   ├── html_report_writer.cpp        # HTML 문서 출력
│   ├── rtf_report_writer.cpp         # RTF 문서 출력
│   ├── report_charts.cpp             # 문서 내 그래프와 별도 PDF
│   └── fingerprint_image.{h,cpp}     # TIFF 읽기, DLL 로드, 비교 목록·지표 계산
├── tools/
│   ├── deepprint/                   # C++ ONNX 변환기, 전처리·미세조정·검증 도구
│   ├── fvc/
│   │   ├── fvc_dataset.{h,cpp}       # FVC 파일 목록과 증강 매니페스트
│   │   └── tiff_image.{h,cpp}        # TIFF 입출력
│   ├── noise/
│   │   ├── main.cpp                  # augment_fvc 실행 진입점
│   │   ├── gaussian_noise.{h,cpp}
│   │   └── image_transform.{h,cpp}   # 노이즈, 회전, 밝기, 반전 클래스
│   └── evaluation/
│       ├── kisa_library.h            # 공용 DLL 로더
│       ├── full_fvc.cpp              # 전체 10-ID, 93셀의 배포 점수 검증
│       ├── verification_metrics.{h,cpp}
│       ├── noise_evaluation.cpp      # evaluate_noise 실행 진입점
│       └── weight_tuning.cpp         # 저장 템플릿 기반 정합 가중치 실험
├── tests/
│   ├── fixtures/deepprint/           # 전처리 및 추론 결과를 대조하는 독립 기준 벡터
│   ├── test_research.cpp             # 연구 지표와 ONNX 직렬화 테스트
│   ├── evaluation_fixture.cpp        # upstream 워커 UI용 (이 브랜치에서는 빌드하지 않음)
│   ├── test_evaluation.cpp           # upstream 워커 UI용 (이 브랜치에서는 빌드하지 않음)
│   ├── test_deepprint.cpp            # DeepPrint 기준 벡터 비교
│   └── test_noise.cpp                # 증강 변환과 지표 계산 검증
├── data/fvc/                         # 원본 FVC TIFF 240장
│   ├── FVC2000_DB3_B/                # iType 1
│   ├── FVC2002_DB2_B/                # iType 2
│   └── FVC2004_DB1_B/                # iType 3
├── reference/                        # 과제 설명서, KISA 안내서, 논문, 원본 ZIP
├── reports/
│   ├── fingerprint-report-20261126-153655.html-graphs/ # 이전 GUI 보고서의 그래프
│   └── assets/                       # 이전 강건성 실험의 SVG 그래프
├── archive/
│   ├── archive-log.csv               # 원래 경로, 보관 경로, DLL 해시와 결과 위치
│   └── histogram/
│       ├── builds/                   # 구형 Release·noise-baseline 빌드 (Git 제외)
│       └── runs/                     # run_1 및 이전 히스토그램 평가 기록
├── log/                              # 가중치 실험 설정, 데이터 분할, 결과
├── dist/                             # 실행·배포용 GUI와 DLL 두 개
├── models/release/                   # 발표 DLL을 재빌드하는 ONNX
├── experiments/                      # 연구 빌드, 모델, 학습·평가 결과
└── build/                            # course-release/ 빌드, local-demo/ 실행본, course-submission/ 제출본
```

## 팀별 작업 범위

| 경로 | 담당 범위 |
| --- | --- |
| `app/` | Windows 평가 앱. 시험 조건 입력, DLL 호출, 비교 목록·보고서 출력 |
| `src/` | 알고리즘 DLL 팀. 특징 추출, 템플릿 저장·복원, 매칭, KISA 함수 구현 |
| `include/` | 공동 인터페이스. KISA 함수 선언, 버퍼 규약, `iType`별 영상 크기 |
| `data/fvc/`, `tests/` | 공유 평가 데이터와 DLL 연동 테스트 |
| `tools/` | DeepPrint 모델 변환, TIFF 노이즈 생성, KISA DLL 일괄 평가 |
| `reports/` | 이전 평가 HTML과 실험 SVG 그래프 |

평가 앱의 작업 프로세스는 선택한 x64 DLL을 임시 폴더에 복사한 뒤 동적으로 불러옵니다. 명령줄 평가기는 실행 인자로 받은 DLL을 사용합니다. 두 평가기는 공개 KISA 함수로 템플릿을 만들고 비교합니다. 평가 팀은 `FINGERPRINT_DEEPPRINT=OFF`(`ui-release` 프리셋)로 앱을 독립적으로 빌드할 수 있습니다.

## 구형 빌드와 평가 기록

발표 패키지는 `dist/`, 기본 MinGW 빌드는 `build/course-release/`를 사용합니다. 기본 빌드가 사용하는 로컬 도구와 SDK는 `build/dependencies/cmake/`와 `build/dependencies/onnxruntime/`에 있습니다. 선택한 연구 도구는 `experiments/tools-build/`에서 별도로 빌드합니다. 이전 실험의 모델, 비교 조건 및 결과는 [실험 기록](log/)에서 확인할 수 있습니다.

구형 히스토그램 DLL과 평가 기록의 위치·해시는 보관 로그에 기록되어 있습니다. [보관 로그](archive/archive-log.csv)

## FVC 데이터

`data/fvc/`에는 DB별 손가락 10개를 각각 8번 촬영한 원본 TIFF가 총 **240장** 있습니다. 배포 DLL의 성능표에는 원본과 양측 6종 노이즈 결과가 들어갑니다. 별도 강건성 실험은 이 240장에 노이즈·회전·밝기 변형을 각각 적용해 **증강본 2,880장**을 생성합니다. [배포 EER](#현재-배포-dll의-eer) · [별도 강건성 평가 조건](#회전밝기를-포함한-강건성-평가)

| 폴더 | `iType` | 영상 크기 | 파일 수 |
| --- | --- | --- | --- |
| [FVC2000_DB3_B](data/fvc/FVC2000_DB3_B/) | 1 | 448 × 478 | 80 |
| [FVC2002_DB2_B](data/fvc/FVC2002_DB2_B/) | 2 | 300 × 300 | 80 |
| [FVC2004_DB1_B](data/fvc/FVC2004_DB1_B/) | 3 | 640 × 480 | 80 |

파일명 `101_2.tif`에서 `101`은 손가락 번호, `2`는 해당 손가락의 촬영 번호입니다. 손가락 번호는 같은 DB 안에서 비교합니다.

DLL의 `iType` 매핑은 FVC용 1·2·3과 KISA 안내서의 센서용 5·7·8·9를 포함합니다. 평가 앱과 일괄 평가 도구는 위 세 FVC 크기를 읽습니다. [입력 규격](include/image_format.h)

저장소의 `FVC2002_DB2_B/` 폴더에 있는 80장은 동봉된 `FVC2002_DB3_B.zip`의 TIFF와 바이트 단위로 일치합니다. 일괄 평가 CSV에는 저장소의 실제 폴더명이 기록됩니다.

## 빌드 및 실행

### DeepPrint DLL과 평가 앱 빌드

Visual Studio에서는 위의 [새 PC에서 처음부터 실행](#새-pc에서-처음부터-실행-visual-studio-20222026-공통) 절차와 `deepprint-release` 프리셋을 사용합니다. 아래는 VS Code와 MSYS2 UCRT64의 `g++`, `mingw32-make`, CMake·CTest 3.20 이상을 사용하는 방법입니다. 정식 빌드는 `models/release/deepprint_ft_ordinary_gate.onnx`와 `build/dependencies/onnxruntime/`를 사용합니다. 제출본에는 둘 다 들어 있습니다. 새 클론에서 모델을 복원하는 절차도 제공합니다. [DeepPrint 최초 빌드 준비](#deepprint-최초-빌드-준비)

개발용 MinGW 빌드는 PowerShell에서 아래처럼 설치 경로를 지정합니다. VS Code의 기본 빌드 작업도 `build/local-demo/`에 설치합니다. [빌드 스크립트](tools/build-release.ps1)

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools/build-release.ps1 -InstallPrefix build/local-demo
```

**PowerShell**을 사용한다면 저장소 루트에서 먼저 CMake 경로를 설정합니다. 시스템 CMake가 설치돼 있으면 이를 사용하고, 그 외에는 프로젝트에 설치한 로컬 CMake를 사용합니다.

```powershell
$installedCmake = Get-Command cmake.exe -ErrorAction SilentlyContinue
$cmake = if ($installedCmake) { $installedCmake.Source } else {
    '.\build\dependencies\cmake\bin\cmake.exe'
}
```

위 MinGW 명령은 GUI와 두 DLL을 `build/local-demo/`에 설치합니다. 명령줄 도구의 빌드 경로는 `build/course-release/`입니다.

| 산출물 | 역할 |
| --- | --- |
| `fingerprint_compare.exe` | 다섯 페이지 평가 앱 |
| `IndustryAlgorithm.dll` | 내장 DeepPrint 모델, KISA 함수 구현과 FVC2002·FVC2004 전처리 |
| `onnxruntime.dll` | 내장 모델을 실행하는 CPU 추론 런타임 |
| `augment_fvc.exe`, `evaluate_noise.exe` | 영상 증강과 명령줄 일괄 평가 |
| `verify_fvc.exe` | 전체 10-ID의 공식 93셀 검증 |
| `tune_weights.exe` (연구 빌드) | 저장된 DeepPrint 템플릿으로 질감·특징점 가중치 비교 |

외부 평가 시스템으로 복사할 때는 두 DLL을 함께 전달합니다.

### 평가 앱만 빌드

평가 팀이 별도로 빌드한 KISA DLL을 사용할 때는 위에서 설정한 `$cmake`로 아래 명령을 실행합니다.

```powershell
& $cmake -S . -B build/evaluator-only -G "MinGW Makefiles" -DCMAKE_BUILD_TYPE=Release `
  -DCMAKE_CXX_COMPILER=C:/msys64/ucrt64/bin/g++.exe `
  -DCMAKE_MAKE_PROGRAM=C:/msys64/ucrt64/bin/mingw32-make.exe `
  -DFINGERPRINT_BUILD_GUI=ON -DFINGERPRINT_DEEPPRINT=OFF
& $cmake --build build/evaluator-only --parallel 4 --target fingerprint_compare
.\build\evaluator-only\fingerprint_compare.exe
```

앱은 x64 DLL만 불러옵니다. x86(32비트) DLL을 선택하면 오류를 표시합니다.

### 자동 테스트

위의 PowerShell 빌드 명령을 실행한 터미널에서 CTest를 실행합니다.

```powershell
& (Join-Path (Split-Path -Parent $cmake) 'ctest.exe') --test-dir build/course-release --output-on-failure
```

Visual Studio 프리셋으로 빌드했다면 `ctest --preset deepprint-release`를 실행합니다.

`noise_and_metrics`는 증강과 평가 지표를 검사하고, `deepprint_reference`는 독립 기준 벡터와 C++ 추론 결과를 대조합니다. 연구 도구를 켜면 `research_metrics_and_onnx`도 등록됩니다. 연구 구성의 테스트 실행 파일까지 빌드한 뒤 검사하려면 아래 명령을 사용합니다.

```powershell
cmake --build experiments/tools-build
ctest --test-dir experiments/tools-build --output-on-failure
```

## DeepPrint DLL과 노이즈 평가

DeepPrint는 전처리한 FVC 영상을 흰색 패딩과 안티앨리어싱 리사이즈로 `299×299`에 맞춘 뒤, ONNX 모델에서 이진화와 추론을 수행합니다. 아래는 모델 복원 및 연구 도구의 사용법입니다. 현재 배포 DLL에 적용한 센서별 정합과 양측 노이즈 평가 절차는 앞에서 확인할 수 있습니다. [특징 추출과 정합](#특징-추출과-정합) · [배포 EER 측정과 재현](#eer-측정과-재현)

### DeepPrint 최초 빌드 준비

저장소 루트의 x64 Developer PowerShell에서 실행합니다. 체크포인트를 읽어 ONNX를 생성하는 프로그램은 C++17 실행 파일 `export_deepprint`입니다. 아래 명령은 새 클론 기준입니다.

```powershell
New-Item -ItemType Directory -Force build/dependencies,experiments/dependencies,models/release | Out-Null
curl.exe -fL 'https://drive.usercontent.google.com/download?id=1R9v73hFBuy0iihz7v8eDlBcGrMDmQ9TH&export=download&confirm=t' -o experiments/dependencies/best_model.pyt
curl.exe -fL 'https://api.nuget.org/v3-flatcontainer/microsoft.ml.onnxruntime/1.20.1/microsoft.ml.onnxruntime.1.20.1.nupkg' -o build/dependencies/onnxruntime.zip
Expand-Archive build/dependencies/onnxruntime.zip -DestinationPath build/dependencies/onnxruntime
cmake -S . -B experiments/tools-build -G Ninja -DCMAKE_BUILD_TYPE=Release -DFINGERPRINT_BUILD_RESEARCH=ON -DFINGERPRINT_BUILD_GUI=OFF
cmake --build experiments/tools-build --target export_deepprint deepprint_research
.\experiments\tools-build\export_deepprint.exe experiments/dependencies/best_model.pyt tools/deepprint/architecture models/release/deepprint_texminu_512.onnx
```

기존 사전학습 ONNX가 있으면 SHA-256이 `a2b34f4d8c588288fb4b6579ca35db18b988cea88b26372d7e60bef11f817ffb`인지 확인해 재사용할 수 있습니다. 발표 프리셋은 이 파일과 Git에 포함된 2.50 MiB의 투영층 파라미터로 `ft-ordinary-gate`를 복원합니다. MSYS2에서는 위의 Ninja 대신 DLL 빌드 예시의 MinGW 생성기·컴파일러를 사용합니다.

모델과 런타임이 준비되면 기본 Release 프리셋으로 빌드·테스트하고 `build/local-demo/`에 설치합니다. [새 PC에서 처음부터 실행](#새-pc에서-처음부터-실행-visual-studio-20222026-공통)

변환기는 공개 체크포인트의 SHA-256을 검사하고, 저장소에 포함된 고정 추론 그래프에 학습 텐서 394개를 채웁니다. 합성곱과 추론용 BatchNorm을 결합하고 질감·특징점 출력을 연결합니다. 그래프 파일에는 연산 구조와 고정 필터가 들어 있습니다. CTest는 FVC 원본을 직접 읽어 기존 독립 기준 벡터와 대조합니다. 소수점 연산 순서에 따라 ONNX 파일 해시가 달라질 수 있습니다. [변환기](tools/deepprint/export_model.cpp) · [그래프와 파라미터 배치](tools/deepprint/architecture/) · [기준 벡터](tests/fixtures/deepprint/) · [flx 소스 및 라이선스](https://github.com/tim-rohwedder/fixed-length-fingerprint-extractors/tree/7accfca1f33b9b42bfd220e43cd5bc13b4a7fa13) · [공개 체크포인트](https://drive.google.com/file/d/1R9v73hFBuy0iihz7v8eDlBcGrMDmQ9TH/view)

### C++ 연구 도구

모델 변환·임베딩 캐시·전처리·ROI 비교는 위 연구 빌드로 실행합니다. 미세조정에는 LibTorch CPU 2.5.1과 TorchSharp 0.105.0의 네이티브 C 호출 인터페이스를 사용합니다. 아래 명령은 학습용 DLL을 준비한 뒤 `deepprint_train.exe` 옆에 복사합니다. 독립 ONNX 대조에는 발표용 DLL을 빌드할 때 사용한 모델 파일을 지정합니다.

```powershell
cmake -P tools/deepprint/prepare_training.cmake
$native = (Resolve-Path experiments/dependencies/torch-native/runtimes/win-x64/native).Path
cmake -S . -B experiments/tools-build "-DFINGERPRINT_TORCH_NATIVE_DIR=$native"
cmake --build experiments/tools-build --target deepprint_train deepprint_research
$research = '.\experiments\tools-build\deepprint_research.exe'
$train = '.\experiments\tools-build\deepprint_train.exe'
$model = 'models/release/deepprint_texminu_512.onnx'
$dll = 'experiments/noisy-kisa/dll/baseline/IndustryAlgorithm.dll'
$pairs = 'log/fvc2004-roi-deployment-20261125/app-run/logs/run-1795556427179-31364-1/pairs.csv'
$idSplit = 'log/finetune-noise40-20261124-175440/split.csv'
$captureSplit = 'log/finetune-last-id-sigma30-mean-20261125-053138/split.csv'
$heldFolds = 'log/unseen-adaptation-20261125-055540/development_split.csv'
$screenSplit = 'log/weight-tuning-20261124-164133/dll-verification/split.csv'
& $research verify data/fvc $pairs $dll $model experiments/native.csv
& $research screen $model data/fvc $pairs $screenSplit experiments/preprocessing
& $research align $model data/fvc $pairs $screenSplit experiments/alignment $dll
& $research roi experiments/evaluation/fvc2004-roi-validation/standard/pairs.csv experiments/evaluation/fvc2004-roi-validation/roi/pairs.csv $idSplit $captureSplit experiments/roi
```

아래 실험은 저장된 손가락 분할을 재사용합니다. `branches`는 A·B·C를 같은 기준 모델에서 시작하고, `augmentation`은 보류 ID를 제외한 세 내부 폴드에서 증강·학습률·투영층·정합 비율을 선택합니다. 선택을 기록한 뒤 보류 ID와 전체 목록의 EER을 각각 계산합니다. 결과 폴더는 실행마다 새 경로를 지정합니다. 원본 평가 결과는 위의 최종 DLL 검증 표를 참조하세요. C++ 학습기는 고정 시드의 표준 난수 생성기를 사용하므로 과거 학습과 표본 순서 및 후보 가중치가 달라질 수 있습니다.

```powershell
& $train branches $model data/fvc $pairs log/fvc-branch-tuning-20261126/split.csv experiments/branches
& $train augmentation $model data/fvc $pairs log/fvc-augmentation-tuning-20261126/folds.csv experiments/augmentation
```

기준 모델로 학습부터 실험용 DLL 빌드, KISA 대조까지 한 번에 실행하려면 저장소 루트에서 `cmake -DSTUDY=branches -P tools/deepprint/replay.cmake` 또는 `cmake -DSTUDY=augmentation -P tools/deepprint/replay.cmake`를 사용합니다. 기본 모델은 `models/release/deepprint_texminu_512.onnx`, 기본 출력은 `experiments/<실험명>/`입니다. 다른 기준 모델은 `-DMODEL=<경로>`로 지정합니다. 이미 학습한 경로는 `-DVERIFY_ONLY=ON -DOUTPUT=<결과 폴더>`로 지정합니다.

각 결과 폴더의 `selection.csv`에서 질감 비중을 읽습니다. 연구용 DLL은 별도 빌드 폴더에 `-DFINGERPRINT_BUILD_RESEARCH=ON -DFINGERPRINT_DEEPPRINT=ON`을 설정하고 `-DFINGERPRINT_TEXTURE_WEIGHT=<선택한 비중>`, `-DFINGERPRINT_DEEPPRINT_MODEL=<후보 ONNX 절대 경로>`로 빌드한 뒤 `deepprint_research verify`의 마지막 인수에도 같은 비중을 지정합니다.


### 노이즈 TIFF 생성 및 일괄 평가

아래 명령의 `build\course-release`는 MinGW 빌드 경로입니다. Visual Studio 프리셋으로 빌드했다면 `build\deepprint-release`로 바꿉니다.

아래 예시는 등록은 원본으로 고정하고 인증 쪽에만 시드 `42`의 가우시안 노이즈 `σ=2, 5, 10`을 적용합니다. 각 실행의 출력은 새 폴더에 저장합니다. 배포 성능표의 양측 6조건 평가는 C++ 평가기 `verify_fvc.exe`로 실행합니다. [배포 EER 측정과 재현](#eer-측정과-재현)

```powershell
.\build\course-release\augment_fvc.exe data/fvc experiments/augmentation/fvc-seed42 42 2 5 10
.\build\course-release\evaluate_noise.exe data/fvc experiments/augmentation/fvc-seed42 dist/IndustryAlgorithm.dll experiments/evaluation/deepprint-seed42
```

`experiments/augmentation/fvc-seed42/manifest.csv`가 이미 있으면 같은 증강본을 재사용할 수 있습니다. 평가만 반복할 때는 두 번째 명령의 마지막 인자에 새 결과 폴더를 지정합니다.

- `augment_fvc.exe`는 원본 크기에서 노이즈를 더하고 픽셀을 `0~255`로 제한합니다. 노이즈 강도 인자를 생략하면 `2, 5, 10`을 사용합니다. 기본 설정에서는 TIFF 720장과 `manifest.csv`를 생성하며, 자동으로 포함되는 `σ=0` 조건은 원본 TIFF를 가리킵니다. 같은 실행 파일과 시드에서는 같은 픽셀이 생성됩니다.
- `evaluate_noise.exe`는 원본 등록 템플릿을 재사용하고, 비교 영상으로 해당 노이즈 강도의 TIFF를 읽습니다. DB와 강도 조합마다 같은 손가락 280쌍과 다른 손가락 2,880쌍을 비교합니다. `pairs.csv`에는 쌍별 점수와 실패 상태를 기록하고, `summary.csv`에는 성공 점수의 선형보간 EER, 실패율, 평균 시간, 템플릿 크기를 기록합니다. 오류율은 0~1 비율입니다.

### 회전·밝기를 포함한 강건성 평가

저장소 루트에서 아래 명령을 실행합니다. 출력 폴더에는 새 이름을 지정합니다.

```powershell
.\build\course-release\augment_fvc.exe data/fvc experiments/augmentation/fvc-robustness --robustness
.\build\course-release\evaluate_noise.exe data/fvc experiments/augmentation/fvc-robustness dist/IndustryAlgorithm.dll experiments/evaluation/deepprint-robustness
```

`--robustness`는 원본 한 장마다 가우시안 노이즈 6종(`σ = 2, 5, 10`과 시드 `42, 43`), 회전 4종(`−10°, −5°, +5°, +10°`), 밝기 2종(픽셀값 `−15, +15`)을 각각 생성합니다. 양수 각도는 반시계 방향이며, 회전 영상은 원본 크기를 유지하고 바깥쪽을 흰색으로 채웁니다. FVC 원본 240장 기준 증강본은 2,880장입니다. `--robustness --flip`은 좌우 반전 240장을 추가합니다.

평가기에서 원본으로 등록하고 같은 지문 쌍을 조건마다 비교합니다. `pairs.csv`의 `transform`, `parameter`, `probe_original`로 각 결과가 어느 원본과 변환에 해당하는지 볼 수 있습니다. `summary.csv`에는 조건별 과제 EER과 DB별 원본 EER에서 선택한 임계값(`reference_threshold`)의 FMR·FNMR이 기록됩니다.

## 정합 가중치 실험

단일 워커로 완료한 원본 평가의 `pairs.csv`와 저장 템플릿을 사용합니다. 아래는 FVC 원본 9,480쌍으로 다시 실행하는 예시입니다. 출력 폴더에는 새 이름을 지정합니다.

```powershell
$run = 'run-1795498198097-1824-1'
.\build\course-release\tune_weights.exe data/fvc "experiments/app-results/logs/$run/pairs.csv" `
  "experiments/app-results/templates/$run/worker-1" log/weight-tuning-rerun
```

도구는 손가락 ID를 시드 42로 나누고, 개발 데이터에서 질감 가중치 0.00~1.00을 0.01 간격으로 시험합니다. 개발 데이터의 DB별 EER 평균으로 후보를 선택하고, 확인 데이터에서 기존 연결 코사인과 선택한 가중치를 비교합니다. 운영 임계값은 개발 단계에서 각 DB의 FMR이 1% 이하인 최소 공통 값으로 정합니다.

`log/`의 실험 폴더에서 `split.csv`는 손가락별 분할, `development.csv`는 가중치 후보별 결과, `comparison.csv`는 확인·전체 결과, `summary.txt`는 입력 경로와 선택 기준을 기록합니다. CSV의 오류율 단위는 0~1입니다. [22:78 실험 기록](log/weight-tuning-20261124-164133/summary.txt)

## 과거 연구의 촬영본 6:2와 마지막 ID 평가

FVC2002·2004에서 DB별 최대 손가락 ID를 최종 평가용으로 지정합니다. 나머지 9개 ID마다 촬영본 6장을 미세조정에, 2장을 새 촬영본 평가에 사용합니다. 개발 단계에서는 각 ID의 6장 중 5장으로 후보를 학습하고 1장으로 설정과 임계값을 선택합니다. 선택 후에는 6장 전체로 다시 학습합니다.

최종 평가에서는 학습에 사용한 ID마다 학습용 원본 1장으로 등록하고 남겨둔 2장으로 비교합니다. 마지막 ID는 첫 원본으로 새로 등록하고 나머지 7장을 본인 및 다른 9개 ID의 등록 템플릿과 비교합니다. 실험은 같은 50:50 정합 가중치로 기준 모델과 학습 후보를 평가합니다. 당시 DLL의 22:78 결과는 참고값으로 기록합니다.

학습과 검증의 증강은 노이즈 `σ=2, 5, 10, 20, 30`, 회전 `±5°, ±10°`, 밝기 `±15`를 사용합니다. 같은 노이즈 강도에서는 시드 42·43의 지표를 먼저 평균하고, 결과를 회전·밝기를 포함한 11개 설정에 같은 비중으로 평균합니다. `evaluation.csv`는 원본 결과와 증강 평균 EER·FMR·FNMR을 각각 한 행으로 저장합니다. 증강 평균 행의 비교 쌍 수는 16개 영상 변형에서 비교한 건수의 합입니다. [증강 설정](src/experiments/fvc_augmentation.json)

캐시 도구는 실제 증강 TIFF와 `manifest.csv`를 읽고 촬영본별 특징·파일 순서·처리 시간을 NPZ에 저장합니다. 동일 모델의 기존 `fvc-noise40-cache`도 읽습니다. 위의 C++ 연구 도구 절에서 정의한 PowerShell 변수를 사용합니다. 아래 입력 폴더는 강건성 증강과 두 시드의 추가 노이즈 영상이 준비된 경우의 예시입니다.

```powershell
$cache = 'experiments/cache'
& $research cache $model data/fvc $cache 40 pilots experiments/augmentation/fvc-robustness-verify experiments/augmentation/fvc-high-noise-seed42 experiments/augmentation/fvc-high-noise-seed43
& $train heads $model $cache $idSplit $captureSplit $heldFolds experiments/heads
& $train last-id $model $cache $idSplit $captureSplit $heldFolds experiments/last-id
& $train unseen $model $cache $idSplit $captureSplit $heldFolds experiments/unseen
```

`heads`는 개발 ID 5개로 교차검증한 뒤 남은 5개로 평가합니다. `last-id`는 동일 ID의 새 촬영본과 가장 큰 ID의 새 등록을 각각 평가합니다. `unseen`은 보류 손가락 폴드에서 업데이트 강도와 증강을 선택합니다. [C++ 학습 및 검증](tools/deepprint/legacy_study.cpp) · [과거 σ=30 실험](log/finetune-last-id-sigma30-mean-20261125-053138/evaluation.csv)


## 기본 빌드의 FVC2002와 FVC2004 전처리

기본 설정으로 빌드한 `IndustryAlgorithm.dll`은 FVC2002(`iType=2`)에 3×3 중값 필터를 적용합니다.
FVC2004(`iType=3`)는 지문 전경에 각 방향 20% 여백을 둔 영역을 사용하고, 299×299 입력을 축별 최대 18픽셀까지 중심 보정합니다.
전경이 충분히 검출되지 않으면 전체 프레임을 사용합니다. 평가 앱의 **알고리즘 DLL 선택**에서 빌드한 DLL을 지정합니다. FVC2004의 복원·반전 정보를 새로 포함하려면 해당 원본에서 템플릿을 다시 추출합니다. 이전 형식의 템플릿도 원래 방향으로 비교할 수 있습니다.

FVC2004 전체 프레임 실험은 별도 연구 빌드에서 `-DFINGERPRINT_BUILD_RESEARCH=ON -DFINGERPRINT_DEEPPRINT=ON -DFINGERPRINT_FVC2004_ROI=OFF`를 지정합니다.
발표 설정의 회귀 테스트는 DB별 첫 TIFF에 대해 등록·비교 템플릿과 발표 모델의 임베딩 기준 벡터를 검사합니다. [기준 벡터](tests/fixtures/deepprint/ft-ordinary-gate/)
[전처리 후보 비교](log/fvc-preprocessing-screen-20261126/conclusion.txt)

## 평가 보고서

평가 앱의 **보고서 저장**은 실행한 DB, 비교 규칙, 완료 쌍 수와 지표를 함께 기록합니다. FVC2002 전체 원본 3,160쌍에서 11월 26일 구버전의 EER은 6.48%, 현재 배포 DLL은 0.3348%입니다. [이전 GUI 보고서의 점수 분포](reports/fingerprint-report-20261126-153655.html-graphs/score-distribution.svg) · [현재 배포 DLL의 셀별 실측](log/fvc-lr-refinement/deployment/cells.csv)

DB별 전처리를 갱신하기 전 평가 그래프도 보관하고 있습니다. [이전 평가의 DET 곡선](reports/assets/det-curves.svg)
