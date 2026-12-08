# 배포 지문 DLL의 출력층 및 노이즈 보정 실험

개발 승격 기준을 통과한 후보는 0개다. 보류 손가락의 최종 수치는 현재 배포본의 기존 KISA 촬영본 쌍 점수에서 재집계했다.

## 개발 결과

| DB | 후보 | 원본 EER (%) | 양측 노이즈 EER (%) | 시드 13217 / 13219 (%) | 오수락 / 오거부 | 판정 |
|---|---|---:|---:|---:|---:|---|
| FVC2000_DB3_B | deployed-package | 0.826 | 0.534 | 0.577 / 0.491 | 196 / 894 | reference |
| FVC2002_DB2_B | deployed-package | 0.156 | 1.928 | 1.771 / 2.085 | 48 / 642 | reference |
| FVC2002_DB2_B | drift | 0.915 | 2.270 | 2.039 / 2.502 | 37 / 698 | clean, noise_13217, noise_13219, fr, no_strict_gain |
| FVC2004_DB1_B | deployed-package | 2.835 | 3.470 | 3.391 / 3.549 | 256 / 560 | reference |
| FVC2004_DB1_B | release-identity | 3.739 | 4.497 | 4.637 / 4.356 | 314 / 559 | clean, noise_13217, noise_13219, fa, no_strict_gain |
| FVC2004_DB1_B | release-trained | 3.237 | 4.536 | 4.598 / 4.474 | 319 / 566 | clean, noise_13217, noise_13219, fa, fr, no_strict_gain |
| FVC2004_DB1_B | pretrained-identity | 6.574 | 8.053 | 7.985 / 8.121 | 1139 / 225 | clean, noise_13217, noise_13219, fa, no_strict_gain |
| FVC2004_DB1_B | pretrained-trained | 6.228 | 7.482 | 7.597 / 7.368 | 911 / 231 | clean, noise_13217, noise_13219, fa, no_strict_gain |

개발 손가락은 102·104·106·108·110이다. 각 폴드에서 두 손가락을 보류하고 나머지 세 손가락의 배포 원본 점수로 임계값을 정했다. 10개 폴드의 검증 예측을 조건별로 합산했다. 이 집계에서 본인 쌍은 네 번, 타인 쌍은 한 번 등장한다. 13개 주 조건의 판정 건수를 합했다. 한쪽 σ=40 점수는 별도 행에 기록했다.

FVC2004의 release는 현재 출력층, pretrained는 미세조정 전 출력층이다. 두 모델에서 같은 네 텐서를 제외한 그래프와 전처리, 분기 가중치를 일치시켰다. identity는 보정 생략, trained는 해당 출력층과 폴드의 24개 학습 촬영본으로 만든 16차 잔차 보정이다. 배포 계수는 과거 전체 ID로 학습했다. 배포 대비 차이와 네 조합 사이의 독립 효과는 [effects.csv](effects.csv)에 있다.

FVC2002는 학습 시드 13513의 같은 촬영본 원본과 여섯 변형 사이의 특징 차이로 각 분기의 주성분 네 방향을 추정했다. 중심화하지 않은 차이의 제곱합을 사용하고 해당 성분의 25%를 제거한 뒤 배포 계수를 적용했다. 같은 촬영본의 파생본끼리는 EER 비교 쌍에 들어가지 않는다.

양쪽 분기의 실수 점수로 재구성한 정수 점수와 실제 KISA_Compare의 반환값이 모든 개발 비교에서 일치했다. FVC2004의 폴드별 보정은 외부에서 템플릿에 적용하고 KISA의 v1 비교 경로로 채점했다. FVC2002 보정은 v3 특징에 적용해 센서별 배포 보정과 함께 채점했다. 연구용 출력층 DLL은 FVC2004 특징 추출 용도다.

두 출력층에 같은 방식으로 폴드 보정기를 학습시키면 현재 출력층이 미세조정 전보다 원본 EER을 2.991%p, 노이즈 EER을 2.946%p 낮췄다. 현재 출력층에 개발 보정기를 붙이는 효과만 보면 원본은 0.502%p 낮아졌고 노이즈는 0.039%p 높아졌다. 배포 계수와 개발 보정기의 차이에는 학습에 사용한 손가락 수와 ID 중복의 영향이 함께 들어 있다.

FVC2002에서 네 방향은 폴드 평균으로 질감 변동 에너지의 61.6%, 특징점 변동 에너지의 66.6%를 설명했다. 보정 후 양측 σ=40은 5.312%에서 5.748%, 혼합은 2.656%에서 3.131%가 됐다. 전체 개발 오수락은 11건 줄고 오거부는 56건 늘었다. [지정 손가락·촬영본별 변화](focus-errors.csv) · [시드와 등록·인증 방향별 결과](pooled.csv)

## 현재 배포본의 재집계

| 모집단 | 계수 | DB | 원본 EER (%) | 양측 노이즈 EER (%) |
|---|---|---|---:|---:|
| held-5 | package | FVC2000_DB3_B | 0.078 | 1.033 |
| held-5 | package | FVC2002_DB2_B | 0.156 | 2.036 |
| held-5 | package | FVC2004_DB1_B | 2.087 | 3.651 |
| held-5 | package | macro | 0.774 | 2.240 |
| all-10 | package | FVC2000_DB3_B | 0.826 | 1.312 |
| all-10 | package | FVC2002_DB2_B | 0.687 | 3.071 |
| all-10 | package | FVC2004_DB1_B | 1.582 | 2.796 |
| all-10 | package | macro | 1.032 | 2.393 |
| held-5 | fair | FVC2000_DB3_B | 0.000 | 0.718 |
| held-5 | fair | FVC2002_DB2_B | 4.922 | 4.744 |
| held-5 | fair | FVC2004_DB1_B | 4.408 | 4.836 |
| held-5 | fair | macro | 3.110 | 3.433 |

보류 5-ID의 배포 계수 기준 목표선까지 원본 0.274%p, 양측 노이즈 0.740%p가 남는다. 전체 10-ID에서는 각각 0.532%p, 0.893%p다. fair는 보류 손가락을 센서 보정 계수 학습에서 제외한 비교다. 공통 백본을 포함한 과거 모델 학습에서 원본 240장을 사용했고 보류 ID는 과거 평가에도 사용했다. 이 수치는 기존 세 DB에 한정된다.

재빌드한 배포 DLL은 SHA-256과 세 DB 원본·양측 σ=40에서 직접 추출한 특징 및 4,680개 비교 점수가 일치했다. FVC2000의 개발 주 조건 13개에서 10,140개 촬영본 쌍 점수도 기존 배포 기록과 일치했다. [재빌드 대조](baseline-parity.csv) · [입력과 특징 출처](banks.csv) · [폴드별 계수](fold-training.csv) · [촬영본 점수 압축본 목록](archives.csv) · [신규·회복 오류](error-changes.csv) · [보류·전체 집계 검산](deployed-archive-audit.csv) · [기존 배포본 회전 평가](../fvc-dist-study/final/rotation.csv)

## 재현

저장소 루트의 Windows 명령 프롬프트에서 순서대로 실행한다. 기존 데이터와 빌드 의존성, 학습 실행 파일 및 소스 스냅샷의 해시는 [assets.csv](assets.csv)와 빌드 JSON에 있다.

```cmd
python -B tools\noisy_kisa\projection_noise.py prepare
python -B tools\noisy_kisa\projection_noise_evaluate.py
python -B tools\noisy_kisa\projection_noise_report.py
```

배포 DLL과 런타임은 `dist/IndustryAlgorithm.dll`, `dist/onnxruntime.dll`이다. 실험용 출력층 DLL과 런타임은 `build/fvc-projection-noise/dll-build/`에 있다. 재생성 가능한 모델 사본과 링크 중간 파일 3개의 크기·해시를 기록하고 정리했다. [빌드 중간 파일 기록](build-intermediates.csv)
