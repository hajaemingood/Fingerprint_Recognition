# 양쪽에 독립 노이즈가 있는 KISA 지문 검증

[최종 성능표와 후보 채택 판정](RESULTS.md) · [실험 전에 고정한 조건](protocol.md)

Windows x64, C++17, ONNX Runtime CPU 1.20.1. 기준 커밋은 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`이다. `dist/IndustryAlgorithm.dll`의 SHA-256은 `dc28157c92dda32d418feec442f20944a7a929c573dd03e38f69041e40f3c872`이다. 모델·런타임·원본 240장·쌍 목록의 식별자는 [inputs.csv](inputs.csv)와 [originals.csv](originals.csv)에 있다.

이 문서의 발표 DLL은 실험 당시의 기준이다. ID-B 승격 시 복사한 기준 DLL과 런타임은 `experiments/noisy-kisa/dll/baseline/`에 있다. [현재 발표본](../../README.md#최종-시연-구성)

## 당시 발표 DLL과 채점

| 원본 DB | 본인 / 타인 | 발표 DLL EER | EER 임계값 |
|---|---:|---:|---:|
| FVC2000 DB3 B | 280 / 2,880 | 2.6389% | 0.868 |
| FVC2002 DB2 B | 280 / 2,880 | 6.4782% | 0.788 |
| FVC2004 DB1 B | 280 / 2,880 | 4.7817% | 0.846 |

평균은 4.6329%다. 원본 240장 각각에서 KISA_Enroll과 KISA_Attempt를 호출하고 같은 DB 내 모든 서로 다른 파일을 KISA_Compare로 비교했다. 등록·비교 오류는 불일치로 집계했다. 세 DB 모두 실패가 0이었다. 11월 25일의 목록은 각 쌍의 파일과 정답을 고정하는 데 사용했다. 그 목록 안의 점수는 당시 DLL과 ONNX가 계산했다. 이후 발표 DLL의 별도 배포 검증 기록과 이번 원본 EER이 세 DB 모두 일치한다. [쌍 검증](pair-parity.csv) · [배포 검증 자료](../cpp-port-verification/native-parity.csv)

과제 명세 7·8·12쪽에 따라 전체 예정 시도 수를 분모로 잡고 불일치 처리한 실패까지 포함한다. 같은 0.001 점수는 한꺼번에 받아들이고, FMR과 FNMR이 같은 지점이 있으면 그 값을 쓴다. 교차하면 교차를 사이에 둔 두 실제 임계값 중 평균 오류가 작은 지점을 택한다. 각 시드·조건·DB에 대해 먼저 계산해 동일 가중치로 평균한다. 강건성 주 지표에는 같은 원본 촬영에서 파생된 본인 쌍이 들어가지 않는다. [과제 명세 7·8·12쪽](<../../reference/01. 프로젝트(202602SME3007)_ver2.pdf>) · [사전 고정 조건](protocol.md)

발표 DLL 호출은 KISA_Enroll·KISA_Attempt → extractFeatures → preprocessDeepPrint → ONNX → encodeTemplate 순서다. KISA_Compare는 템플릿을 복원해 두 분기를 비교하고 0.001 단위로 반올림한다. [KISA API](../../src/api/kisa_api.cpp) · [추출](../../src/feature/deepprint_extractor.cpp) · [전처리](../../src/feature/deepprint_preprocessing.cpp) · [템플릿](../../src/feature/template_manager.cpp) · [정합](../../src/matching/fingerprint_matcher.cpp)

## 논문에서 가져온 가설

DeepPrint의 3.2절은 학습한 공간 변환으로 지문의 위치와 방향을 맞춘다. 3.3~3.4절의 128×128×6 맵은 방향별 특징점의 공간 정보를 학습시키는 보조 출력이다. 논문은 질감과 특징점 표현을 각각 96차원으로 만들어 총 192차원을 얻는다. 4.1절과 표 6에서 기존 특징점 정합기를 추가했을 때의 향상 정도는 정합기에 따라 달랐다. 표 11의 FVC2004 DB1A에서 질감·특징점·두 분기 융합 TAR은 FAR 0.1%에서 각각 90.0%, 97.4%, 97.5%였다. 표 12에서는 정렬에 따른 변화 방향도 DB별로 달랐다. 본 실험은 FVC B의 실패 포함 EER을 직접 측정했다. [논문](../../reference/Deepprint.pdf)

발표본은 flx의 256+256차원 TexMinu 모델을 사용한다. 원본 해상도에서 FVC2002는 bilateral σ=12를 적용하고 FVC2004는 전경 ROI에 20% 여백을 둔다. 299×299 입력을 만들고 ONNX 내부에서 이진화한 뒤, 두 분기의 코사인을 각각 [0,1]로 옮겨 질감 0.22와 특징점 0.78로 결합한다. 고정 형식 템플릿은 2,056바이트다. 좌표 실험에서는 체크포인트에서 flx 보조 헤드의 합성곱 네 층을 복원하고 129×129 출력의 마지막 행·열을 잘랐다. 맵은 방향 채널을 제공하며 끝점·분기점 종류 라벨을 제공하지 않는다. [flx 구현과 라이선스](https://github.com/tim-rohwedder/fixed-length-fingerprint-extractors/tree/7accfca1f33b9b42bfd220e43cd5bc13b4a7fa13)

## 입력 손상과 후보 구현

FVC2002 개발 ID에서 σ=40을 양쪽에 넣자 타인 질감 평균 점수는 0.643에서 0.909로, 타인 특징점 분기 평균은 0.627에서 0.915로 상승했다. 원본에서 맞았던 타인 쌍 107_7·109_3은 0.463에서 0.961로 상승했다. 두 영상 모두 원본에서는 지문 윤곽을 따르던 전경 마스크가 노이즈에서 사각 영역을 거의 전부 덮었고, 배경 잡음도 이진화 출력에 남았다. 같은 손가락 104_5·104_8은 0.928에서 0.790으로 내려갔다. 대조군 110_4·110_7은 같은 손상을 입고도 원본 개발 임계값 0.806 이상을 유지했다. 해당 임계값은 사례 분류에만 사용했다. [쌍별 사례](fvc2002-error-cases.csv) · [촬영별 오류 수](fvc2002-errors-by-shot.csv) · [시각 대조](../../experiments/noisy-kisa/geometry/FVC2002_DB2_B/review/index.html)

FVC2002 개발 ID의 중앙값 필터는 여섯 노이즈 조건 전부에서 현행 bilateral 및 필터 제거 후보보다 EER이 낮았고 깨끗한 원본에서는 bilateral과 같았다. 영상별 필터 선택기를 추가할 근거가 나오지 않았다. FVC2004는 σ=40에서 원본 대비 중심 보정량이 평균 1.51픽셀 달라졌고, 이동량 제한에 닿은 영상은 7/80장에서 9/80장으로 늘었다. 전경 부족으로 건너뛴 영상은 두 조건 모두 0장이었다. [DB·조건별 중심 보정 계측](center-diagnostics.csv)

좌표 DLL은 연구용 맵과 임베딩을 한 번의 ONNX 호출에서 함께 얻는다. 버전 2에는 임베딩, 전경 마스크, 최대 36점의 위치·방향·품질과 종류를 저장한다. 종류는 이진 융선 주위 세 반경에서 분류가 일치한 끝점·분기점 또는 미상이다. 파일에 기록한 종류는 점수 결정에 사용하지 않는다. 구형 템플릿과 섞인 비교나 기하 근거가 부족한 비교에는 딥 점수를 사용한다. 발표 DLL은 버전 1 전용이다. 맵에서 최대 36점을 고른 뒤 양쪽의 상위 6점 조합으로 회전·평행이동 후보를 만든다. 128픽셀 맵에서 거리 4픽셀 미만, 방향 차 45° 미만인 점을 일대일로 대응시킨다. 겹친 전경에 양쪽 각각 최소 8점, 실제 대응 최소 4점이 있어야 양의 기하 점수를 준다. 방향별 점수는 2×대응 수/(겹친 두 지문 점 수의 합+6)이고, 입력 순서를 바꾼 두 값을 평균한다. [정합 구현](../../src/matching/minutiae_geometry.h) · [호환성 검증](geometry-compatibility.csv)

## 재현

저장소 루트에서 실행한다. MinGW-w64 g++, 프로젝트의 CMake와 ONNX Runtime, `data/fvc`의 원본 TIFF, `models/release/deepprint_texminu_512.onnx`, `experiments/dependencies/best_model.pyt`가 필요하다. 학습기는 저장소의 해시 고정 CPU LibTorch·TorchSharp 다운로드를 사용한다. Python은 표준 라이브러리로 실행 순서와 보고서만 처리한다. 알고리즘·네이티브 계측·점수 집계·학습은 C++ 도구가 수행한다.

```powershell
python tools/noisy_kisa/workflow.py all
```

개별 단계는 `prepare`, `baseline`, `ablations`, `legacy`, `selection`, `fixed`, `weight`, `geometry`, `train`, `held`, `deploy`, `exhaustive`, `timing`, `report` 순서다. 네이티브 모델·DLL, 원본별 증강 및 픽셀 시드와 TIFF 해시 목록, 클래스별 점수 히스토그램과 쌍별 원점수는 `experiments/noisy-kisa/`에 있다. 전수 비교는 32개 등록 영상씩 완료 지점을 저장한다. 딥 템플릿 캐시는 DLL·런타임·입력 목록 해시를 확인한다. 측정 시간은 동일 Windows CPU에서 다른 연구 작업도 실행한 경과 시간이다.

각 증강 폴더는 무변형 파일명 80개를 유지한다. 균형 혼합은 다섯 단일 조건에서 각 16장을 골라 같은 바이트를 복사한다. 손가락마다 모든 종류가 한 번 이상 나온다. 등록과 비교에는 각 파일에 고정한 영상 하나를 사용한다. 전수 목록의 혼합 폴더에서 이미 있는 바이트를 재차 추가하지 않는다.

네 회차의 보류 촬영은 각 ID에서 (1,2), (3,4), (5,6), (7,8)이다. 학습은 DB마다 별도 ID 공간에서 본인 positive로 서로 다른 촬영만 뽑는다. 기존 증강 대조군은 기존 설정의 가우시안 σ=2·5·10·20·30 및 확장 σ=40, 기존 픽셀 시드 42·43, ±5°·±10° 회전과 밝기 ±15를 재사용한다. 기존 학습기는 원본 anchor와 같은 변환 종류의 positive·negative를 사용한다. 양쪽 독립 노이즈 후보는 세 역할에서 각각 확률 0.75로 다섯 노이즈 중 하나를 독립 선택한다. 배치당 각 DB에서 8개 triplet, 48스텝, 마지막 두 투영층에 rank-4 잔차, 동일 초기화와 학습률 0.0003을 사용한다. 안쪽 검증은 미리 정한 학습 촬영 하나를 갤러리로, 별도 1장을 probe로 쓰므로 DB당 10/90쌍이다. 바깥 검증은 학습에서 제외한 두 촬영의 20장을 전수 비교해 10/180쌍을 얻는다. 9개 ID 학습·110번 보류 시의 기존 기록은 다른 평가군이다. [과거 보류 ID 결과](../finetune-last-id-6-2-20261125-051916/conclusion.txt)

미세조정 표의 feature_set=fixed는 각 회차의 5+1 안쪽 촬영만으로 전처리와 가중치를 다시 선택한 경우다. 네 회차 모두 바깥 2장의 점수는 후보 선정에서 제외했다. 원본·양측 노이즈의 80장 발표 평가에 쓰는 고정 조합과 회차별 설정은 각각의 표에서 확인할 수 있다. [회차별 설정](fold-feature-choice.csv) · [80장 고정 조합](fixed-selection.json)

학습 시 모든 투영층 후보에는 발표본 전처리로 추출한 임베딩을 공급했다. 학습한 동일 투영층을 기존 전처리와 후보 전처리 양쪽에서 평가해 두 변경의 효과를 따로 측정했다. 회차별 검증으로 고른 학습 방법의 성적과 네 회차 개발 결과를 모아 선택한 공통 학습 방법의 성적을 함께 제공한다. 회차가 바뀌면 같은 촬영본도 역할이 바뀌므로 네 회차는 독립 데이터셋이 아니다.

회차별 전처리에서 양쪽 독립 노이즈 학습이 원본만 학습한 후보보다 낮춘 개발 EER은 회차 순서대로 0.154, 0.031, 0.000, 0.000%p였다. 이 작은 차이로 더 깊은 합성곱층의 자유도를 늘리지 않고 마지막 투영층만 실측했다. 세 역할의 실제 증강 집계는 독립 후보의 회차당 anchor 854회, positive 856회, negative 845회였다. 기존 증강은 각각 0/850/850회였다. 학습 삼중항의 시드는 1103, 역할별 증강 선택 RNG 시드는 1104다.

전체 실행 상태는 아래 명령으로 확인한다. 이미 로컬에서 재현한 고정 전처리 저용량 검증에는 원본 FVC2002의 3,160쌍만 다시 계산할 수 있다.

```powershell
python tools/noisy_kisa/workflow.py status
.\experiments\noisy-kisa\research\noisy_compare.exe fixed experiments/noisy-kisa/dll/fixed/IndustryAlgorithm.dll FVC2002_DB2_B clean 0
```
