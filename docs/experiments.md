# 인식 DLL의 학습 및 실험 이력

각 배포 단계는 세 DB의 전체 10-ID 결과로 비교합니다. 탐색 실험에는 서로 다른 손가락 분할과 증강 조건이 있으므로 각 기록에 모집단과 운영 임계값을 함께 표시했습니다. [현재 배포 성능](../README.md#최종-배포-dll의-전체-10-id-eer) · [실험 색인 CSV](../reports/final-course-refactor/experiments.csv)

## 실험에서 배포본까지

아래의 두 EER 열은 각 단계에 배포한 DLL을 **세 DB 전체 10-ID**에서 측정한 값입니다. 첫 행은 센서별 보정 도입 당시 기록의 표시 정밀도를 따릅니다. 초기 미세조정부터 마지막 오거부 실험까지 57개 연구 기록을 찾아볼 수 있습니다. [전체 실험 색인](../reports/final-course-refactor/experiments.csv)

| 배포에 반영한 변경 | 세 DB 원본 EER | 세 DB 양측 노이즈 EER | 해당 단계에서 확인한 효과 |
| --- | ---: | ---: | --- |
| 센서별 저랭크 보정기와 분기 가중치 | 1.032% | 2.480% | 세 DB의 원본 평균이 직전 2.252%에서 낮아졌습니다. [센서별 학습·비교](../log/fvc-benchmark-adapters/RESULTS.md) |
| FVC2002의 조건부 방향성 필터 | 1.0317% | 2.3928% | FVC2002 노이즈 평균이 3.3325%에서 3.0705%로 낮아졌습니다. [배포 전후 전체 10-ID 행](../log/fvc-dist-study/final/summary.csv) |
| FVC2004 흑백 점 복원과 단측 점수 교차 확인 | 1.0317% | 2.3445% | FVC2004 원본은 1.5823%였고 노이즈는 2.7956%에서 2.6506%로 낮아졌습니다. [교체 검증](../log/fvc2004-repair-crosscheck-deployment/README.md) |
| FVC2004 원본 방향·좌우 반전 점수 결합 | 0.9739% | 2.2635% | FVC2004 원본이 1.4087%, 노이즈가 2.4077%로 낮아졌습니다. [설치된 DLL의 집계](../log/fvc2004-reflection-deployment/summary.csv) |
| **최종 배포** · FVC2002 보정기 고정 학습률 0.0015, 60스텝 | **0.8565%** | **2.1150%** | FVC2002 원본과 노이즈가 모두 낮아지고, 다른 두 DB의 195,920쌍은 점수가 일치했습니다. [학습률 대조와 배포 검증](../log/fvc-lr-refinement/README.md) |

| 실험 계열 | 확인한 결과와 채택 판단 |
| --- | --- |
| 공통 백본과 데이터 증강 | 질감·특징점 분기, 미세조정할 층과 스텝 수, 원본·증강 혼합, 구분이 어려운 타인 쌍을 비교했습니다. 최종 공통 백본은 두 투영층을 20스텝 미세조정한 `ft-ordinary-gate`입니다. [초기 증강 실험](../log/fvc-augmentation-tuning-20261126/conclusion.txt) · [백본 선정](../log/gate-finetune/RESULTS.md) |
| 전처리·정합 | ROI·중심 정렬, 공간적으로 분포한 대응점, 질감·특징점 가중치, 강한 잡음 필터를 시험했습니다. 정합·점수 결합 18개 후보 중 개발 승격은 0개였습니다. FVC2002의 패치 유사도 필터는 개발 σ=40 EER과 오수락을 늘렸고, FVC2004 국소 융선 이동은 타인 쌍과 구분할 근거가 부족했습니다. [18개 후보](../log/fvc-large-study/README.md) · [위치·방향 실험](../log/fvc-view-tensor/README.md) · [전체 10-ID 실험](../log/fvc-full-nlm-ridges/README.md) |
| FVC2004 잡음·특징점 | 전체 영상 또는 전경만으로 켜는 중값 필터는 두 개발 시드 모두 노이즈 EER이 올랐습니다. 약한 노이즈에서 재검출되는 점만 사용한 정합은 원본 EER과 오거부를 늘렸고, 스페클의 대비 손실은 보류한 개발 손가락에서 일관되게 재현되지 않았습니다. [조건부 중값 필터](../log/fvc2004-conditional-median/README.md) · [가우시안·스페클](../log/fvc2004-gaussian-speckle/README.md) · [특징점 반복성](../log/fvc2004-point-repeatability/README.md) |
| 학습률과 스케줄 | FVC2004 후보 DLL 8개를 세 DB 전체에서 다시 비교했습니다. 코사인 감쇠율 0.003→0.0003은 FVC2004 원본·노이즈 EER을 모두 낮췄지만, 운영점 0.855에서 오거부가 824건에서 924건으로 늘어 제외했습니다. [후보별 공식 비교](../log/fvc-lr-all-db-review/README.md) |
| 마지막 오거부 보존 실험 | 분기별 학습률을 달리한 후보에 본인 쌍 보조 손실을 추가했습니다. 선택한 60쌍에서 추가 손실이 모두 0이어서 직전 후보와 개발 41,080쌍의 점수가 같았습니다. 배포본 대비 오거부가 333건에서 352건으로 늘어 개발에서 종료했고, 위 최종 배포본을 확정했습니다. [학습률 순서·분기 실험](../log/fvc-lr-order-branches/README.md) · [최종 판정과 촬영본별 기록](../log/fvc2004-final-fr-guard/README.md) |

## 특징 추출과 정합

1. **공통 모델과 학습.** 세 DB 원본 240장과 그 증강 데이터를 사용해 사전학습 DeepPrint의 마지막 두 투영층을 20스텝 추가 학습했습니다. 등록과 인증은 같은 모델로 질감 256차원과 특징점 256차원을 추출합니다. 같은 센서의 두 템플릿을 비교할 때는 센서별 저랭크 보정기를 적용한 뒤 분기별 코사인 점수를 결합합니다. 센서 보정기 학습은 공통 모델을 고정해 FVC2000·2004는 각각 20스텝, FVC2002는 60스텝 수행했습니다. [공통 모델 학습](../log/gate-finetune/RESULTS.md) · [센서 보정 학습](../log/fvc-benchmark-adapters/RESULTS.md)
2. **FVC2000·FVC2002.** FVC2000은 전체 영상으로 추출하고 질감·특징점 점수를 50:50으로 결합합니다. FVC2002는 3×3 중값 필터를 적용한 뒤, 원본과 필터 영상의 평균 절대 차이가 21.09145 이상이면 16×16 블록의 잡음량과 융선 방향 일관성을 확인해 해당 블록을 융선 방향으로 평활화합니다. 분기 비율은 22:78입니다. [FVC2002 방향성 필터 검증](../log/fvc-dist-study/README.md) · [고정한 빌드 설정](../log/fvc2004-reflection-typicality/frozen.json)
3. **FVC2004 전처리와 복원.** 지문 전경에 20% 여백을 둔 영역을 299×299 입력에 맞추고 전경 중심을 영상 중앙 쪽으로 보정합니다. 고립된 흑백 점을 복원하면서 픽셀이 바뀐 경우 원 영상과 복원 영상의 특징을 함께 저장합니다. 양측 복원 후 점수가 낮아지면 그 값을 사용합니다. 점수가 높아질 때는 등록만 복원한 비교와 인증만 복원한 비교가 모두 원래 점수를 넘을 때만 상승분을 허용합니다. 각 비교의 질감·특징점 비율은 22:78입니다. [복원 및 교차 확인 구현](../log/fvc2004-repair-crosscheck-validation/frozen-api.cpp)
4. **FVC2004 반전 결합.** 등록·인증 각각의 입력을 원래 방향과 좌우 반전 방향으로 추출합니다. 같은 방향끼리 비교한 두 점수를 0~1,000점 정수로 환산해 원래 방향 점수에 보정을 더합니다. 보정값은 `floor((반전 점수 − 원래 점수) / 4 + 7 + 0.5)`이며 ±30점으로 제한합니다. 최종 점수는 0~1,000점으로 제한한 뒤 1,000으로 나누어 반환합니다. 반전 오프셋 +7은 개발 손가락 다섯 개의 원본에서 정했습니다. [배포 구현](../log/fvc2004-reflection-typicality/reflection.inc) · [선정 기준](../log/fvc2004-reflection-typicality/protocol.json)

이번 변경은 FVC2002 비교 계수에만 적용되므로 직전 배포본에서 등록한 템플릿을 그대로 사용할 수 있습니다. FVC2004의 반전 결합은 양쪽 모두 반전 정보를 포함한 템플릿일 때 작동하며, 이전 형식이 포함된 쌍은 원래 방향으로 비교합니다. 반전 기능을 처음 도입했을 때 FVC2004 개발 원본 10장의 추출 시간 중앙값은 251.2ms에서 516.8ms로, 템플릿 크기 중앙값은 2,064바이트에서 4,136바이트로 늘었습니다. [기존 템플릿 대조](../log/fvc-lr-refinement/deployment/cells.csv) · [반전 도입 당시 실측](../log/fvc2004-reflection-typicality/benchmark.csv)

## EER 측정과 재현

- **비교 쌍.** DB마다 손가락 101~110의 원본 80장에서 가능한 서로 다른 촬영본 조합을 한 번씩 비교합니다. 각 DB·조건·시드당 3,160쌍으로, 같은 손가락의 본인 쌍이 280개, 서로 다른 손가락의 타인 쌍이 2,880개입니다. 같은 촬영본에서 나온 원본·증강본끼리의 비교는 제외합니다.
- **평가 범위.** 배포 설정을 고정하고 원본 1조건과 양측 노이즈 6조건 × 5개 시드(10501·10513·10529·10531·10559)를 평가했습니다. 원본 240장은 공통 모델의 미세조정에도 쓰였고, 배포 센서 계수와 반전 결합을 정할 때 사용한 손가락도 전체 평가에 포함됩니다. 결과는 저장소의 세 DB와 해당 배포 계수에서 측정한 성능입니다. [학습 및 설정 기록](../log/fvc2004-reflection-typicality/README.md)
- **양측 노이즈.** 등록·인증 양쪽에 가우시안 σ=5·20·40, 흑백 점(검정 2%·흰색 2%), 스페클(곱셈 잡음 표준편차 0.15), 혼합의 6조건을 적용합니다. 혼합은 촬영본마다 앞선 다섯 변형 중 하나를 선택합니다. DB·조건·시드별 EER을 먼저 계산한 뒤 시드 → 조건 → DB 순으로 동일 가중 평균합니다. 원본은 DB만 평균합니다. 고정점 오수락·오거부를 셀별 EER과 따로 계산하며, 배포 평가의 고정 임계값은 FVC2000·2002·2004 순으로 0.833·0.743·0.855입니다. [조건·시드별 EER과 운영점](../log/fvc-lr-refinement/deployment/cells.csv)

공식 전체 평가기는 C++17 실행 파일 `verify_fvc.exe`입니다. 원본 9,480쌍과 양측 노이즈 284,400쌍의 순서·정수 점수, 셀별 EER·운영점과 템플릿을 동결 당시의 기록과 대조합니다. 선택한 출력 폴더에 `cells.csv`, `summary.csv`, `package.csv`를 기록합니다. [수업 제출본 사용법](course.md) · [설치본 검증 결과](../log/fvc-lr-refinement/deployment/summary.csv) · [공식 기준](../tests/fixtures/full-fvc/reference-lr150.csv)

수업 제출본은 C++17로 DLL·GUI·평가기·테스트를 빌드합니다. 공개 KISA 함수는 등록·인증·비교를 연결하고, 센서별 보정과 분기 결합은 `sensor_matcher`, FVC2004 복원·반전 템플릿 해석은 `fvc2004_template`에서 담당합니다. 제출본에는 확정 모델과 계수, 원본 TIFF 240장, 검증 기준 벡터, GUI 보고서와 글꼴을 함께 넣습니다. 과거 학습 코드와 후보 파일은 연구 기록에서 찾을 수 있습니다. [제출 파일 목록](../reports/final-course-refactor/files.csv) · [정리한 링크 중간 파일](../reports/final-course-refactor/cleanup.csv) · [GUI 촬영본 쌍 검증](../reports/final-course-refactor/gui.csv)

리팩토링 후 독립 제출본에서 공식 노이즈를 다시 생성하고 새 DLL로 93셀·293,880쌍을 직접 채점했습니다. 모든 셀의 템플릿·순서별 점수 해시가 배포 기록과 일치했고 추출·비교 실패는 0건이었습니다. 배포본과 리팩토링 빌드의 DLL 해시는 서로 다르며, 위 EER 표는 두 빌드에서 동일하게 재현됐습니다. [새 빌드 실측 93셀](../reports/final-course-refactor/cells.csv) · [DB별 결과](../reports/final-course-refactor/summary.csv) · [배포본·새 빌드 해시](../reports/final-course-refactor/assets.csv) · [배포본 6조건 재집계](../reports/final-course-refactor/deployment-conditions.csv)

## 센서별 보정 도입 당시의 검증 결과

세 DB 평균 EER은 원본에서 **2.252% → 1.032%**, 양쪽에 노이즈를 적용했을 때 **3.449% → 2.480%**로 낮아졌습니다. 아래 표는 FVC2002에만 20스텝 보정을 적용한 이전 배포본과 당시의 센서별 보정 DLL을 같은 쌍으로 비교한 결과입니다. [원본·노이즈 실측](../log/fvc-benchmark-adapters/summary.csv)

| DB | 원본 EER · 보정 도입 전 → 당시 후보 | 양쪽 노이즈 평균 EER · 보정 도입 전 → 당시 후보 |
| --- | ---: | ---: |
| FVC2000 | 1.409% → **0.826%** | 1.602% → **1.312%** |
| FVC2002 | 3.522% → **0.687%** | 5.298% → **3.333%** |
| FVC2004 | 1.825% → **1.582%** | 3.446% → **2.796%** |

DB마다 보정 학습에 사용한 원본 80장으로 본인 280쌍과 타인 2,880쌍을 비교했습니다. 노이즈 EER은 등록·인증 양쪽에 잡음을 적용한 6조건 × 5시드의 평균입니다. 당시 발표 DLL과 실험 DLL은 원본 9,480쌍에서 모두 같은 점수를 반환했습니다. [당시 발표 빌드 쌍별 대조](../log/fvc-benchmark-adapters/release-parity.csv)

발표 모델은 동일한 원본 3개 DB에서 확인된 평균 EER을 기준으로 선택했습니다. 비교한 `sensor-hard-gate`는 2.504%, 가우시안 타인 쌍 재배정 후보는 2.445%였습니다. 양측 노이즈 결과는 `sensor-hard-gate`의 3.771%와 동일한 5개 시드에서 비교한 값입니다. [추가 학습](../log/gate-finetune/RESULTS.md) · [타인 쌍 재배정](../log/gaussian-mining/RESULTS.md)

후속 실험에서는 새로운 노이즈 시드 5개로 이전 발표본 ID-B와 혼동하기 쉬운 타인 쌍을 학습한 후보를 다시 비교했습니다. 이 시드에서 세 DB 평균 EER은 4.74% → 3.97%였고, FVC2000에서는 2.18% → 2.43%였습니다. [후속 실험의 DB별 결과](../log/id-b-refinement/RESULTS.md)

다음 실험에서는 FVC2000의 질감 비중을 50%로 높이고 FVC2002의 전경을 융선 방향으로 보정했습니다. 새 시드 5개에서 직전 실험 DLL과 같은 쌍으로 비교한 결과, 양쪽 노이즈 평균 EER은 4.07% → 3.82%였습니다. [센서별 변경과 당시 DLL 검증](../log/sensor-positive/RESULTS.md)

GUI 기본 규칙은 DB당 160쌍(본인 70·타인 90)입니다. 원본 EER을 재현하려면 해당 DB의 3,160쌍 CSV를 **불러오기**로 연 뒤 발표 DLL을 선택하고 비교를 실행합니다. [목록 생성과 배포 검증](../log/id-b-release/README.md)

## 11월 26일 기준 모델과 당시 미세조정 실험

C++에서 A(두 투영층), B(질감 마지막 Inception C와 투영층), C(특징점 마지막 Conv와 투영층)를 각각 12스텝 학습했습니다. DB마다 손가락 ID를 **학습 4개·검증 3개·최종 확인 3개**로 나눴습니다. 검증에서 선택된 조합은 **A의 4스텝 체크포인트, 질감·특징점 0:100**입니다. 아래 수치는 모두 같은 세 DB에서 측정한 EER입니다. [분할 목록](../log/fvc-branch-tuning-20261126/split.csv) · [후보 선택](../log/cpp-port-verification/branch-selection.csv) · [후보 KISA 결과](../log/cpp-port-verification/branch-kisa-parity.csv)

| 모델과 평가 범위 | DB당 비교 수 | FVC2000 | FVC2002 | FVC2004 |
| --- | ---: | ---: | ---: | ---: |
| 시연 모델 22:78 · 전체 원본 | 3,160쌍 | 2.64% | 6.48% | 4.78% |
| 후보 A 0:100 · 전체 원본 | 3,160쌍 | 3.66% | 6.30% | 5.65% |

전체 원본에서 후보 A는 FVC2002의 EER을 낮췄지만 FVC2000·FVC2004에서는 오류가 늘었습니다. 당시 시연에는 **사전학습 모델과 22:78**을 채택했습니다. 별도의 증강 실험은 원본과 변형을 섞어 학습하고 원본으로 최종 확인했습니다. [학습과 비율 변경을 분리한 4조건 비교](../src/README.md#12-experimental-results-and-limitations) · [증강 실험 기록](../log/fvc-augmentation-tuning-20261126/conclusion.txt)

## 연구 도구 재현 환경

아래 예시는 연구 저장소 루트의 PowerShell에서 실행합니다. 연구용 CMake 빌드 폴더, 체크포인트와 과거 실행에서 저장한 템플릿·비교 목록이 필요합니다. 각 예시의 입력 경로는 당시 실행 디렉터리입니다. 공식 배포본은 `verify_fvc.exe`로 검증할 수 있습니다. [모델과 SDK 준비](course.md#deepprint-최초-빌드-준비) · [전체 데이터셋 검증](course.md#전체-데이터셋-검증)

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

아래 실험은 저장된 손가락 분할을 재사용합니다. `branches`는 A·B·C를 같은 기준 모델에서 시작하고, `augmentation`은 보류 ID를 제외한 세 내부 폴드에서 증강·학습률·투영층·정합 비율을 선택합니다. 선택을 기록한 뒤 보류 ID와 전체 목록의 EER을 각각 계산합니다. 결과 폴더는 실행마다 새 경로를 지정합니다. 원본 평가 결과는 프로젝트 README의 전체 10-ID 결과표를 참조하세요. C++ 학습기는 고정 시드의 표준 난수 생성기를 사용하므로 과거 학습과 표본 순서 및 후보 가중치가 달라질 수 있습니다.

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
cmake --build experiments/tools-build --target tune_weights
.\experiments\tools-build\tune_weights.exe data/fvc "experiments/app-results/logs/$run/pairs.csv" `
  "experiments/app-results/templates/$run/worker-1" log/weight-tuning-rerun
```

도구는 손가락 ID를 시드 42로 나누고, 개발 데이터에서 질감 가중치 0.00~1.00을 0.01 간격으로 시험합니다. 개발 데이터의 DB별 EER 평균으로 후보를 선택하고, 확인 데이터에서 기존 연결 코사인과 선택한 가중치를 비교합니다. 운영 임계값은 개발 단계에서 각 DB의 FMR이 1% 이하인 최소 공통 값으로 정합니다.

`log/`의 실험 폴더에서 `split.csv`는 손가락별 분할, `development.csv`는 가중치 후보별 결과, `comparison.csv`는 확인·전체 결과, `summary.txt`는 입력 경로와 선택 기준을 기록합니다. CSV의 오류율 단위는 0~1입니다. [22:78 실험 기록](../log/weight-tuning-20261124-164133/summary.txt)

## 과거 연구의 촬영본 6:2와 마지막 ID 평가

FVC2002·2004에서 DB별 최대 손가락 ID를 최종 평가용으로 지정합니다. 나머지 9개 ID마다 촬영본 6장을 미세조정에, 2장을 새 촬영본 평가에 사용합니다. 개발 단계에서는 각 ID의 6장 중 5장으로 후보를 학습하고 1장으로 설정과 임계값을 선택합니다. 선택 후에는 6장 전체로 다시 학습합니다.

최종 평가에서는 학습에 사용한 ID마다 학습용 원본 1장으로 등록하고 남겨둔 2장으로 비교합니다. 마지막 ID는 첫 원본으로 새로 등록하고 나머지 7장을 본인 및 다른 9개 ID의 등록 템플릿과 비교합니다. 실험은 같은 50:50 정합 가중치로 기준 모델과 학습 후보를 평가합니다. 당시 DLL의 22:78 결과는 참고값으로 기록합니다.

학습과 검증의 증강은 노이즈 `σ=2, 5, 10, 20, 30`, 회전 `±5°, ±10°`, 밝기 `±15`를 사용합니다. 같은 노이즈 강도에서는 시드 42·43의 지표를 먼저 평균하고, 결과를 회전·밝기를 포함한 11개 설정에 같은 비중으로 평균합니다. `evaluation.csv`는 원본 결과와 증강 평균 EER·FMR·FNMR을 각각 한 행으로 저장합니다. 증강 평균 행의 비교 쌍 수는 16개 영상 변형에서 비교한 건수의 합입니다. [증강 설정](../src/experiments/fvc_augmentation.json)

캐시 도구는 실제 증강 TIFF와 `manifest.csv`를 읽고 촬영본별 특징·파일 순서·처리 시간을 NPZ에 저장합니다. 동일 모델의 기존 `fvc-noise40-cache`도 읽습니다. 위의 C++ 연구 도구 절에서 정의한 PowerShell 변수를 사용합니다. 아래 입력 폴더는 강건성 증강과 두 시드의 추가 노이즈 영상이 준비된 경우의 예시입니다.

```powershell
$cache = 'experiments/cache'
& $research cache $model data/fvc $cache 40 pilots experiments/augmentation/fvc-robustness-verify experiments/augmentation/fvc-high-noise-seed42 experiments/augmentation/fvc-high-noise-seed43
& $train heads $model $cache $idSplit $captureSplit $heldFolds experiments/heads
& $train last-id $model $cache $idSplit $captureSplit $heldFolds experiments/last-id
& $train unseen $model $cache $idSplit $captureSplit $heldFolds experiments/unseen
```

`heads`는 개발 ID 5개로 교차검증한 뒤 남은 5개로 평가합니다. `last-id`는 동일 ID의 새 촬영본과 가장 큰 ID의 새 등록을 각각 평가합니다. `unseen`은 보류 손가락 폴드에서 업데이트 강도와 증강을 선택합니다. [C++ 학습 및 검증](../tools/deepprint/legacy_study.cpp) · [과거 σ=30 실험](../log/finetune-last-id-sigma30-mean-20261125-053138/evaluation.csv)


## 기본 빌드의 FVC2002와 FVC2004 전처리

기본 설정으로 빌드한 `IndustryAlgorithm.dll`은 FVC2002(`iType=2`)에 3×3 중값 필터를 적용합니다.
FVC2004(`iType=3`)는 지문 전경에 각 방향 20% 여백을 둔 영역을 사용하고, 299×299 입력을 축별 최대 18픽셀까지 중심 보정합니다.
전경이 충분히 검출되지 않으면 전체 프레임을 사용합니다. 평가 앱의 **알고리즘 DLL 선택**에서 빌드한 DLL을 지정합니다. FVC2004의 복원·반전 정보를 새로 포함하려면 해당 원본에서 템플릿을 다시 추출합니다. 이전 형식의 템플릿도 원래 방향으로 비교할 수 있습니다.

FVC2004 전체 프레임 실험은 별도 연구 빌드에서 `-DFINGERPRINT_BUILD_RESEARCH=ON -DFINGERPRINT_DEEPPRINT=ON -DFINGERPRINT_FVC2004_ROI=OFF`를 지정합니다.
발표 설정의 회귀 테스트는 DB별 첫 TIFF에 대해 등록·비교 템플릿과 발표 모델의 임베딩 기준 벡터를 검사합니다. [기준 벡터](../tests/fixtures/deepprint/ft-ordinary-gate/)
[전처리 후보 비교](../log/fvc-preprocessing-screen-20261126/conclusion.txt)
