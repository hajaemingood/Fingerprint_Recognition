# 지문 DLL 실험 보관 기록

2026-12-07에 현재 빌드·평가의 입력을 고정하고 과거 후보와 재생성 가능한 파일을 정리했다. 모든 명령의 기준 디렉터리는 저장소 루트다.

## 실행 결과

experiments의 논리 크기가 **34.016 GiB에서 18.205 GiB로 줄었다**. 삭제한 파일은 5,856개, 합계는 **16,976,512,643바이트(15.811 GiB)**다. C 드라이브 여유 공간의 실측값은 **28.793 GiB에서 45.327 GiB**로 변했다. 드라이브 여유 공간의 변화에는 같은 시간에 이 드라이브에서 발생한 다른 할당·해제도 포함된다. [원시 바이트 수](outcome.json) · [삭제한 절대경로](deleted-paths.txt) · [폴더별 전후 비교](directory-outcomes.csv) · [보존 폴더](retained-directories.csv)

| 삭제한 대상 | 파일 수 | GiB |
|---|---:|---:|
| 과거 후보 DLL과 동일 런타임 | 76 | 9.882 |
| 과거 시드 4개의 증강 TIFF | 5,760 | 0.990 |
| training 중간 ONNX | 12 | 2.963 |
| fvc2002-clean-tuning 중간 ONNX | 8 | 1.976 |

38개 후보 중 삭제 보류는 0개다. baseline 폴더의 비교 실행 파일과 기존 SHA 기록, training/4-independent.onnx, 학습용 특징 뱅크와 계수는 보관했다. 보호 파일 11,818개의 해시를 전후 대조했고, 배포·기준·ROI·개발 변형·보류 손가락 패키지의 DLL 및 런타임 20개도 모두 일치했다. 후보 설정을 사용해 임시 폴더에 IndustryAlgorithm.dll을 새로 빌드했다. 현재 평가 스크립트로 기존 원본 3개 DB × 2개 DLL의 집계와 6개 보류 손가락 계수 입력도 다시 확인했다. [보호 패키지 해시](protected-dll-comparison.csv) · [빌드 로그](build-after.log)

FVC2002 DB2_B에서 각 DLL로 정리 전후에 템플릿을 새로 추출했다. 각 양측 조건은 본인 280쌍과 타인 2,880쌍이다. 원본 임계값 0.767에서 집계한 오류 수, EER, 임계값, 촬영본 쌍별 점수가 정리 전후 일치했다. [전후 EER·FAR·FRR·점수 해시](smoke-comparison.csv)

| DLL | 원본 EER | 양측 가우시안 σ=40, 시드 10501 EER | σ=40 오수락 / 오거부 |
|---|---:|---:|---:|
| dist 배포본 | 0.6870% | 8.1696% | 227 / 23 |
| build/fvc-noise-candidate 기준 후보 | 0.6870% | 6.7956% | 162 / 25 |

촬영본 쌍 압축본에서 2,817개 파일과 데이터 29,651,381행을 읽어 검증했다. 정리 전후 비교용으로 새로 실행한 조건은 위 표에 표시했다. 세 DB·여섯 노이즈의 기존 측정값은 별도로 보존했다.

## 정리 범위와 보관 근거

- [후보별 기록](candidates.md)과 [후보 CSV](candidate-register.csv)에 후보 38개의 변경 사항·빌드 옵션·드라이버·명령, 해당 결과 CSV와 채택 판단, 실측 DLL·런타임·내장 ONNX 해시, 복원 명령을 담았다. [폴더별 계획](directory-plan.csv)과 [파일별 삭제 전 명세](cleanup-manifest.csv)는 절대경로와 바이트 단위를 사용한다. [학습 폴더의 개별 파일 판단](training-review.csv)에는 보관한 입력·최종 모델·영수증도 들어 있다.
- [정리 전 보호 파일](protected-before.csv)은 배포본, 기준 후보, ROI 빌드, 진행 중인 세 변형, 보류 손가락용 네 DLL과 런타임, 240장 원본과 지정 시드의 입력, 모델과 계수, 평가 스크립트와 네이티브 도구를 식별한다. 현재 평가가 직접 읽는 캐시, 점수 CSV·.pairs, 과거 폴더의 evaluate.py와 branch-inspect.exe도 제자리에 둔다. [평가 경로](../../experiments/noisy-kisa/fvc-eer-goal/evaluate.py) · [분기 점수 경로](../../experiments/noisy-kisa/fvc-eer-goal/fusion.py) · [빌드 설정](../../tools/build-release.ps1)
- [현재 평가 프로토콜](../../experiments/noisy-kisa/fvc-eer-goal/protocol.json)에 따라 개발 13217·13219, 최종 10501·10513·10529·10531·10559, 보정 입력 13513을 보관한다. 은퇴한 13523·13537·13553·13567의 원본·조건·픽셀 시드·해시는 기존 manifest CSV에 남는다. 임시 저장소에서 13523의 6개 조건 전체를 생성해 TIFF와 manifest를 대조했고 나머지 세 시드의 모든 TIFF도 각 manifest와 대조했다. [독립 재생성 결과](regenerated-images.csv) · [생성 코드](../../tools/noisy_kisa/capture.cpp) · [원본 목록](../../log/noisy-kisa/originals.csv)
- [촬영본 쌍 ZIP](pair-scores.zip)은 저장소 상대경로를 유지한다. [압축 검증 색인](pair-archive-index.csv)에서 압축 전과 다시 읽은 파일의 SHA-256, 헤더를 제외한 데이터 행 수를 확인할 수 있다. 현재 평가와 과거 보고서가 참조하는 원본 CSV·.pairs도 보관한다.
- [38개 후보별 비교 지표](candidate-metrics.csv)와 [측정 범위](candidate-coverage.csv)는 직접 측정한 점수와 당시 드라이버가 다른 DB에 재사용한 기준 점수의 출처를 함께 보여준다. 같은 관측이 실측 파일과 과거 보고서에 모두 실려 있으면 두 출처를 유지한다. 전체 행을 일괄 평균하면 중복이 생긴다.
- [전체 비교 지표](native-metrics.csv)에서 EER·FAR·FRR 단위는 %, 임계값 범위는 0–1이다. 각 행에 후보 또는 점수 태그, DB, 조건, 시드, 등록/비교 방향, 분할, 임계값의 출처를 표시한다. 네이티브 점수 파일은 해당 태그·DB·분할의 원본 EER 임계값을 적용한다. 두 DLL을 나란히 비교한 과거 실험의 fixed_fp·fixed_fn은 그 실험의 arm 0 **동일 조건** 임계값을 적용한다. 지표를 복원할 수 없는 칸은 unconfirmed로 표시한다. 개발 특징 점수, 보류 촬영본, 보류 손가락은 서로 다른 평가다. 원래 프로토콜과 개별 집계는 [원본 지표 색인](metric-source-index.csv)에 연결했다.

## 빌드 근거와 정확한 복원

[후보별 기록](candidate-register.csv)의 driver_commit은 현재 보관한 드라이버의 마지막 커밋이다. 초기 실험이 명시한 체크아웃은 4ccb5b11039470b5b2c3997d2c9408d43c3a2f31이다. 개별 빌드 시점의 미커밋 변경 전체가 기록되지 않은 경우 historical_dirty_source_patch를 미확인으로 표시했다. 정리 시점 HEAD는 b7e3d140854b0e870bc99cb516cd04c0daedaf96이다. [현재 작업 변경](current-source.patch)과 [초기 기준에서 현재 소스까지의 차이](historical-base-to-review.patch)는 각각의 기준점에 대한 참고 자료다. [당시 도구 버전](../../log/noisy-kisa/environment.csv)

[바이너리 복원 색인](binary-replay.csv)의 delta는 보관 중인 models/release/deepprint_texminu_512.onnx를 참조한다. DLL 전체를 다시 담는 대신 공통 바이트 구간과 차이만 기록한다. 각 DLL과 중간 ONNX를 이 방식으로 재구성해 원본 전체 SHA-256을 검증했다. 내장 모델 SHA-256은 PE의 모델 리소스에서 직접 계산했다. [정리 전 모델 위치](model-locations-before.csv)는 모델 해시로 조회할 수 있다.

예를 들어 옛 baseline DLL을 실행하려면 다음 PowerShell 명령으로 비어 있는 출력 폴더에 복원한다. 다른 후보는 candidate 이름만 바꾼다. 과거 드라이버가 고정 해시나 원래 경로를 요구하면 동일한 방법으로 필요한 선행 후보·중간 파일을 복원한 별도 작업 사본에서 실행한다.

```powershell
$candidate = Import-Csv reports/experiment-cleanup/candidate-register.csv | Where-Object candidate -eq 'baseline'
$folder = New-Item -ItemType Directory -Path 'build/replay-baseline'
python -B reports/experiment-cleanup/replay.py $candidate.delta (Join-Path $folder.FullName 'IndustryAlgorithm.dll')
Copy-Item -LiteralPath $candidate.runtime_source -Destination $folder.FullName
Get-FileHash -LiteralPath (Join-Path $folder.FullName 'IndustryAlgorithm.dll')
```

과거 이미지는 별도 작업 사본의 원래 상대경로에 data/fvc를 준비한 뒤 저장된 실행 파일로 재생성한다. verify.py의 regen 모드는 임시 폴더에서 생성한 결과와 정리 전 TIFF를 대조하는 감사용이다. 정리 후에는 생성된 TIFF의 SHA-256을 저장한 manifest의 tiff_sha256과 비교한다.

```powershell
experiments/noisy-kisa/research/noisy_capture.exe id-images 13523 0
```

## 다음 후보의 운영 방법

후보 빌드에는 공용 빌드 디렉터리 하나를 순차 사용한다. 후보를 교체하기 전에 소스 커밋과 작업 패치, CMake 옵션, 모델·계수·DLL·런타임 해시, 분할·시드와 촬영본 쌍별 점수, 채택 근거를 저장한다. 점수 압축본을 다시 읽고 해시·행 수를 확인한 다음 빌드 디렉터리를 재사용한다. 배포본과 기준 후보, 진행 중인 ROI와 보류 손가락 패키지는 각자의 경로에서 관리한다.
