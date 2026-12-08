# FVC 지문 DLL의 보류 손가락 평가

고정한 최종 DLL의 보류 ID 원본 EER은 **3.110%** (미달, 목표선과 2.610%p 차이), 양측 노이즈 평균은 **3.641%** (미달, 목표선과 2.141%p 차이)다. 같은 최종 ID를 보정 학습에서 제외한 기준 후보 대비 변화는 원본 +0.000%p, 노이즈 +0.316%p다.

## 보류 손가락 결과

각 칸은 원본 / 노이즈 EER(%)이다. 기준 패키지는 각자의 특징 추출 경로와 짝수 ID로 학습한 기존 센서별 보류 계수를 사용했다. FVC2002는 전용 60스텝 보류 DLL을 사용했다. 최종 후보는 세 DB에서 같은 DLL을 사용했다.

| DB | 배포 추출기 + 보류 계수 | 기준 후보 추출기 + 보류 계수 | 최종 DLL |
|---|---:|---:|---:|
| FVC2000_DB3_B | 0.000 / 0.718 | 0.000 / 0.718 | 0.000 / 0.935 |
| FVC2002_DB2_B | 4.922 / 4.952 | 4.922 / 4.744 | 4.922 / 4.586 |
| FVC2004_DB1_B | 4.408 / 4.836 | 4.408 / 4.513 | 4.408 / 5.400 |
| macro | 3.110 / 3.502 | 3.110 / 3.325 | 3.110 / 3.641 |

## 과거와 동일한 전체 10-ID 비교

배포·기준 후보는 원래 패키지의 계수로 채점했다. 해당 계수 학습에 같은 손가락이 포함됐다.

| DB | dist | 기준 후보 | 최종 DLL |
|---|---:|---:|---:|
| FVC2000_DB3_B | 0.826 / 1.312 | 0.826 / 1.312 | 1.409 / 1.602 |
| FVC2002_DB2_B | 0.687 / 3.333 | 0.687 / 3.071 | 3.204 / 4.676 |
| FVC2004_DB1_B | 1.582 / 2.796 | 1.582 / 2.508 | 4.013 / 4.284 |
| macro | 1.032 / 2.480 | 1.032 / 2.297 | 2.875 / 3.521 |

보관된 배포 셀과 전처리 변경 실측 셀로 재집계한 기존 후보는 원본 1.031746%, 노이즈 2.297095%다. 이번에 기준 후보 DLL로 다시 채점한 값은 1.031746%, 2.297095%다. 비교한 모든 과거 셀이 1e-8%p 이내에서 일치했다.

## 후보 선택

FVC2004에서 개발 원본 40장 중 2장의 crop이 확장됐다. ROI 확장은 원본 EER을 회복하지 못했고, 중심 정렬 해제와 두 변경 조합은 원본을 악화시켰다. 흑백 점 복원은 유지했다. FVC2002의 약한 혼합과 좁은 적용 범위도 양측 σ=40·혼합 개발 평균을 악화시켰다. [촬영본별 crop](crop-observations.csv) · [본인 분기 점수와 오수락](preprocessing.csv) · [단독·조합 비교](preprocessing-selection.csv)

| DB | 질감 기본 비중 | 품질 변동치 | 보정기 |
|---|---:|---:|---|
| FVC2000_DB3_B | 0.50 | 0.00 | none |
| FVC2002_DB2_B | 0.35 | 0.15 | rotation-final |
| FVC2004_DB1_B | 0.10 | 0.15 | covariance-final |

품질은 입력 템플릿의 질감·특징점 분기별 정규화 4차 모멘트 차이다. 두 템플릿의 평균이 개발 중앙값 이상이면 변동치를 더하고, 아래면 빼며 질감 비중은 0~1로 제한한다. 센서는 실제 템플릿 헤더에서 읽는다. 개발 원본과 노이즈 평균 둘 다 기준 이하인 가중치 중 두 EER 합으로 선택했다. 내부 검증 그룹은 {102,108} 및 {104,106,110}이다. 보정 학습의 기준·본인·타인 샘플에서 매번 해당 검증 ID와 전체 최종 ID를 제외했다. 기존 잔차 보정, 배치당 4개 삼중항 중 1개의 본인 촬영본을 회전한 보정, 손가락 내 변동의 주성분 16개 방향을 65% 축소한 보정을 비교했다. 회전 각도는 −10°, −5°, +5°, +10° 중에서 시드 13513으로 배정했다. 회전 유무 외에 초기화 104, 샘플 순서 시드 5123, 학습 스텝을 맞췄다. 두 내부 검증 그룹에서 원본+노이즈 EER 합을 비교했다. 센서 번호는 TIFF 크기에서 정한 KISA iType으로 전달됐다. [가중치 비교](fusion-development.csv) · [보정기 채택·탈락](calibration-decisions.csv) · [학습 ID와 계수 해시](calibration-sources.csv)

공통 ONNX와 과거 ft-ordinary-gate 모델의 SHA-256이 일치한다. 과거에는 이 ONNX의 마지막 두 투영층을 원본 240장 전체로 20스텝 학습했다. 이번에는 ONNX를 동결했고, 최종 ID를 새 전용 보정기 학습·후보 선택·운영 임계값 결정에서 모두 제외했다. 보류 결과는 이 세 DB의 보정기 검증에 한정한다. [과거 학습 기록](../gate-finetune/RESULTS.md) · [ONNX 해시](../gate-finetune/artifacts.csv) · [기존 센서 계수 학습](../fvc-benchmark-adapters/RESULTS.md)

## 회전과 반복 오류

회전 중심은 ((너비−1)/2, (높이−1)/2), 보간법은 양선형, 경계 채움은 255였다. 인증만 회전한 보류 ID의 EER(%)은 다음과 같다.

| DB | −15° | −10° | −5° | 0° | +5° | +10° | +15° |
|---|---:|---:|---:|---:|---:|---:|---:|
| FVC2000_DB3_B | 0.826 | 0.000 | 0.000 | 0.000 | 0.156 | 0.670 | 0.312 |
| FVC2002_DB2_B | 5.592 | 4.252 | 4.252 | 4.922 | 4.487 | 4.721 | 5.670 |
| FVC2004_DB1_B | 4.208 | 3.583 | 5.313 | 4.408 | 4.721 | 5.670 | 6.417 |

0°의 촬영본별 점수가 원본과 일치했다. EER이 0°보다 높은 각도에서는 회전으로 성능이 악화됐다. +10° 양측 회전·등록만 회전한 결과도 기록했다. [기준 DLL 회전](rotation-baselines-fixed.csv) · [보류 회전·FAR·FRR](rotation-held.csv) · [변경된 판정](rotation-held-changes.csv)

| DB | 손가락 | 양측 조건 | 비교 수 | 기준 오류 → 최종 오류 |
|---|---|---|---:|---:|
| FVC2000_DB3_B | 103–104 | g40 | 320 | 252 → 206 |
| FVC2000_DB3_B | 103–104 | mixed | 320 | 224 → 181 |
| FVC2000_DB3_B | 105–105 | mixed | 140 | 24 → 25 |
| FVC2002_DB2_B | 101–110 | g40 | 320 | 126 → 112 |
| FVC2002_DB2_B | 101–110 | mixed | 320 | 41 → 42 |
| FVC2002_DB2_B | 106–106 | g40 | 140 | 10 → 15 |
| FVC2002_DB2_B | 106–106 | mixed | 140 | 9 → 12 |
| FVC2002_DB2_B | 110–110 | g40 | 140 | 23 → 18 |
| FVC2002_DB2_B | 110–110 | mixed | 140 | 23 → 15 |

교차 분할 쌍은 설정 고정 후 진단에만 사용했다. 이전 FVC2000 전경 마스크 후보는 전체 10-ID 원본 0.826→1.057%, 양측 σ=40 0.843→1.535%를 기록해 재채택하지 않았다. 같은 비교에서 혼합은 2.117→2.081%였다. [과거 원표](../../experiments/noisy-kisa/fvc-pair-preprocessing-trial/summary.csv) · [촬영본별 오류](target-pairs.csv)

## 재현

Windows 명령 프롬프트에서 아래 각 명령의 종료 코드 0을 확인한 뒤 진행한다. 기존 manifest, 모델과 저장소 연구 도구가 필요하다.

~~~cmd
cd /d C:\Users\hajaemin\Desktop\Advanced_OOP
python -B tools\noisy_kisa\goal_banks.py prepare
python -B tools\noisy_kisa\goal_crop.py
python -B tools\noisy_kisa\goal_build.py controls
python -B tools\noisy_kisa\goal_banks.py baseline
python -B tools\noisy_kisa\goal_development.py
python -B tools\noisy_kisa\goal_covariance.py
python -B tools\noisy_kisa\goal_build.py freeze
python -B tools\noisy_kisa\goal_ablation_native.py
python -B tools\noisy_kisa\goal_final.py banks
python -B tools\noisy_kisa\goal_build.py replay
python -B tools\noisy_kisa\goal_final.py score
python -B tools\noisy_kisa\goal_baseline_spot.py
python -B tools\noisy_kisa\goal_rotation_compare.py prepare
python -B tools\noisy_kisa\goal_rotation_compare.py compare
python -B tools\noisy_kisa\goal_rotation_noise.py
python -B tools\noisy_kisa\goal_rotation_batches.py
python -B tools\noisy_kisa\goal_verify.py
python -B tools\noisy_kisa\goal_report.py
~~~

최종 DLL SHA-256은 a53d21262bfdc72caf9ed13c2b0e052b0e25955f0c12ce7623e003fd01f42b82이다. 공용 빌드 폴더는 build/fvc-held-trial이다. [최종 DLL](../../build/fvc-held-final/IndustryAlgorithm.dll) · [런타임](../../build/fvc-held-final/onnxruntime.dll) · [동결 설정](frozen.json) · [기준 DLL·런타임·모델 해시](baseline-assets.csv)

등록·인증은 같은 추출 함수를 사용한다. 역할을 교대로 호출하고 손가락당 한 촬영본의 두 역할 템플릿 일치를 검사했다. 최종 DLL은 원본과 확률 변형 5종의 템플릿을 직접 생성했다. 혼합은 TIFF 해시가 일치하는 같은 DLL의 템플릿을 사용했다. 모든 최종 셀·방향의 점수는 KISA_Compare로 직접 채점했다. 고정 임계값은 전용 보정 없는 기준 추출기의 동일 DB 개발 원본에서 얻었다. 각 셀의 별도 EER 임계값과 구분했다. 원본·노이즈는 3개 DB × (원본 1 + 6조건 × 5시드) = 93셀이다. [셀별 지표](final-cells.csv) · [동일 가중 집계](summary.csv) · [직접 측정·재사용](score-provenance.csv) · [기존 재현값과 차이](historical-reproduction.csv) · [쌍별 점수 ZIP](native-pairs.zip)

## 기존 패키지를 그대로 쓴 보류 ID 점수

기존 배포 계수의 학습에 이 ID가 포함됐다. 목표 판정과 센서별 보류 계수 비교는 앞의 보류 평가 표를 사용한다. 단위는 원본 / 양측 노이즈 EER(%)다.

| DB | 배포 DLL | 기준 후보 DLL |
|---|---:|---:|
| FVC2000_DB3_B | 0.078 / 1.033 | 0.078 / 1.033 |
| FVC2002_DB2_B | 0.156 / 2.256 | 0.156 / 2.036 |
| FVC2004_DB1_B | 2.087 / 3.651 | 2.087 / 3.220 |
| macro | 0.774 / 2.313 | 0.774 / 2.096 |

## 최종 DLL의 양측 노이즈 조건별 보류 EER(%)

| DB | 가우시안 5 | 가우시안 20 | 가우시안 40 | 흑백 점 | 스페클 | 혼합 |
|---|---:|---:|---:|---:|---:|---:|
| FVC2000_DB3_B | 0.047 | 1.087 | 0.016 | 0.913 | 1.433 | 2.116 |
| FVC2002_DB2_B | 3.810 | 3.306 | 7.598 | 4.763 | 2.826 | 5.212 |
| FVC2004_DB1_B | 4.897 | 5.786 | 5.786 | 4.714 | 5.913 | 5.306 |
| macro | 2.918 | 3.393 | 4.467 | 3.464 | 3.391 | 4.211 |

## 배포 판단과 운영점

기준 후보의 보류 계수와 동일 손가락에서 비교했을 때 다음 DB에서 원본 또는 양측 노이즈 EER이 악화됐다. FVC2000_DB3_B, FVC2004_DB1_B.
DB 전체 악화 방지 기준에 따라 새 후보의 배포 채택을 보류했다. 배포 DLL은 원래 해시로 보존했다. [DB별 변화량](db-changes.csv) · [보호 경로 및 동결 설정 재검증](verified-assets.csv)

개발 원본에서 고정한 운영 임계값을 최종 원본에 적용한 결과다. 각 DB의 보류 손가락은 서로 다른 본인 촬영본 140쌍, 타인 640쌍이다.

| DB | 고정 임계값 | 최종 원본 EER 임계값 | 오수락 / 640 | 오거부 / 140 | FAR | FRR |
|---|---:|---:|---:|---:|---:|---:|
| FVC2000_DB3_B | 0.835 | 0.83 | 0 | 1 | 0.000% | 0.714% |
| FVC2002_DB2_B | 0.762 | 0.737 | 10 | 7 | 1.562% | 5.000% |
| FVC2004_DB1_B | 0.853 | 0.831 | 21 | 12 | 3.281% | 8.571% |

양측·단측 노이즈를 구분한 보류 EER(%)이다. 평균은 시드, 조건, DB 순서로 계산했다.

| DB | 양측 | 등록만 | 인증만 |
|---|---:|---:|---:|
| FVC2000_DB3_B | 0.935 | 2.176 | 3.224 |
| FVC2002_DB2_B | 4.586 | 4.842 | 4.430 |
| FVC2004_DB1_B | 5.400 | 4.703 | 5.091 |
| 동일 가중 평균 | 3.641 | 3.907 | 4.249 |

FVC2004 원본 40장의 전처리 단독 효과다. 두 전경 기준의 경계가 32픽셀 이상 다를 때만 각 변을 최대 32픽셀 확장했다. 동일한 무보정 KISA 비교기와 개발 임계값 0.853을 적용했다.

| 전처리 | 본인 특징점 평균 | 타인 평균 점수 | 타인 점수 99백분위 | 오수락 / 640 | 오거부 / 140 |
|---|---:|---:|---:|---:|---:|
| current | 0.92515 | 0.63268 | 0.885 | 25 | 5 |
| roi | 0.92569 | 0.63455 | 0.885 | 25 | 6 |
| less-center | 0.92393 | 0.63344 | 0.884 | 25 | 6 |
| no-repair | 0.92515 | 0.63268 | 0.885 | 25 | 5 |
| combo | 0.92388 | 0.63539 | 0.885 | 27 | 8 |

[흑백 점·혼합과 FVC2002 강한 노이즈의 본인·타인 점수 및 운영점](preprocessing-native.csv) · [무보정 비교기 빌드 옵션과 해시](uncalibrated-build.csv)

인증만 회전한 18개 보류 DB·각도 조합 중 9개에서 기준 후보보다 EER이 높았다. 가장 큰 악화는 FVC2004_DB1_B +10°에서 4.096→5.670%였다.
[동일 보류 촬영본의 기준 DLL·최종 DLL 회전 대조](rotation-comparison.csv) · [변환 픽셀 해시](rotation-inputs.csv)

원본 240장, DB별 10개 손가락 × 8회 촬영을 사용했다. 개발은 102·104·106·108·110과 13217·13219, 최종은 101·103·105·107·109와 10501·10513·10529·10531·10559를 사용했다. 학습 노이즈 시드는 13513이다. 가우시안 σ=5·20·40, 검정 2%와 흰색 2%, 곱셈 스페클 표준편차 0.15, 촬영본마다 이 다섯 종류 중 하나를 사용하는 혼합을 동일 가중했다. 같은 촬영본의 파생본끼리 본인 비교한 쌍은 없다. 회전은 양측 노이즈 평균에서 제외했다.

보존한 헤더와 모델을 사용해 공용 폴더에 다시 빌드하고 평가하는 Windows 명령 프롬프트 명령이다. archive 인수는 보관 점수로 EER·FAR·FRR을 독립 재계산하고 해시를 확인한다.

~~~cmd
cd /d C:\Users\hajaemin\Desktop\Advanced_OOP
tools\noisy_kisa\verify_held_dll.cmd
tools\noisy_kisa\verify_held_dll.cmd archive
~~~

MinGW로 다시 링크할 때 PE 파일 헤더 시각, 내보내기 디렉터리 시각, 체크섬이 달라질 수 있다. 이 세 필드 외 모든 바이트가 동결 파일과 일치하는지 검사한 다음 공용 빌드 산출물의 세 필드를 복원해 동결 SHA-256을 재현한다. [링커 메타데이터 대조](rebuild-pe-metadata.csv) · [재빌드 DLL 실제 점수 대조](rebuild-verification.csv) · [기존 평가 함수로 ZIP 재검산](archive-verification.csv) · [평가 코드 해시](evaluation-source-hashes.csv)

FVC2002 개발 세트에서 +10°와 σ=40을 각각 인증에 적용했을 때 두 조건에서 함께 새로 거부된 동일 본인 쌍 수는 13217 시드 2쌍, 13219 시드 2쌍이었다. [겹친 촬영본](rotation-noise-evidence.csv)
두 시드에서 겹침이 확인되어 인증 영상에 σ=40 적용 후 +10° 회전한 개발 진단도 수행했다. [결합 조건의 실제 KISA 결과](rotation-noise-development.csv)

## 점수와 입력의 출처

아래 각 행의 93개 셀에서 KISA_Compare를 실제로 실행했다. 혼합의 촬영본별 TIFF 해시와 그 촬영에 배정된 실제 노이즈 TIFF의 해시가 일치하는지 모두 확인했다.

| 추출기 | 이번 실험에서 직접 추출 | 동일 DLL·런타임·manifest의 과거 템플릿 | 동일 TIFF의 혼합 템플릿 |
|---|---:|---:|---:|
| release | 0 | 78 | 15 |
| current | 72 | 6 | 15 |
| final | 78 | 0 | 15 |

위 주 채점과 별도로 배포본과 기준 후보 각각에서 세 DB 원본 전부와 FVC2002 양측 σ=40(10501)을 TIFF부터 새로 추출했다. 8개 셀의 템플릿 전체 바이트와 25,280개 KISA 점수가 보관본과 일치했다. 이 점검은 주 평균에 중복 반영하지 않았다. [두 기준 DLL 직접 재측정](baseline-fresh-verification.csv)

## 회전 학습 배치 대조

동결한 FVC2002 보정기는 매 배치 본인 4개 중 1개에 회전을 적용했다. 배치 절반에서만 본인 4개 중 2개를 회전하는 배치 구성도 같은 초기화·스텝·총 회전 수로 별도 비교했다. 이 개발 전용 대조는 동결 이후 수행해 최종 후보 선택에 사용하지 않았다. FVC2002의 두 내부 검증 그룹을 동일 가중한 결과다.

| FVC2002 학습 | 원본 EER | 양측 노이즈 EER | 인증 ±10° EER |
|---|---:|---:|---:|
| ordinary | 0.000% | 0.887% | 0.195% |
| rotation | 0.000% | 0.848% | 0.195% |
| alternate-batches | 0.000% | 0.887% | 0.195% |

[세 DB의 배치별 회전 대조](rotation-batch-comparison.csv) · [학습 ID·계수 해시](rotation-batch-training.csv)
