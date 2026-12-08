# FVC2004 DB1_B 보정기의 학습률 스케줄 실험

네 가지 스케줄 중 배포 승격 기준을 모두 통과한 후보는 0개다. 원본 EER이 가장 낮은 코사인 감쇠 `0.003 → 0.0003`은 배포본보다 원본 EER을 0.1786%p, 개발 양측 노이즈 EER을 0.2848%p 낮췄다. 운영 임계값 0.855에서 오수락은 70건 줄었고 오거부는 39건 늘었다. 이 후보를 개발용 DLL로 보관했다. [사전 고정 기준](protocol.json) · [판정 기록](development/gates.csv)

## 전체 10-ID 직접 측정 결과

FVC2004의 손가락 101~110, 손가락당 8장, 총 80장을 모두 사용했다. 원본은 한 번 평가했고 양측 노이즈는 개발 시드 13217·13219에서 측정했다. 시드별 열은 가우시안 σ=5·20·40, 흑백 점, 스페클, 혼합의 동일 가중 평균이다. 오수락과 오거부는 고정 임계값 0.855에서 원본 1셀과 노이즈 12셀을 합산한 건수다. [전체 결과 CSV](development/summary.csv)

| 학습률 | 원본 EER | 양측 노이즈 평균 EER | 시드 13217 | 시드 13219 | 오수락 | 오거부 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 배포 DLL 및 고정 0.001 재현 | 1.4087% | 2.3072% | 2.3876% | 2.2268% | 282 | 333 |
| 고정 0.003 | 1.4261% | 1.9289% | 1.9978% | 1.8601% | 41 | 407 |
| 고정 0.00165 | 1.2822% | 1.9934% | 2.0775% | 1.9093% | 176 | 400 |
| 단계 0.003 → 0.0005 | 1.4087% | 2.3923% | 2.4636% | 2.3210% | 310 | 334 |
| 선형 0.0019 → 0.0001 | 1.4261% | 2.3303% | 2.4194% | 2.2412% | 303 | 327 |
| 코사인 0.0019 → 0.0001 | 1.4261% | 2.3347% | 2.4281% | 2.2412% | 306 | 325 |
| 코사인 0.003 → 0.0003 | **1.2302%** | **2.0224%** | 2.1325% | 1.9122% | 212 | 372 |

평균 학습률이 0.001인 세 스케줄은 고정 0.001보다 노이즈 EER이 높았다. 평균이 0.00165인 코사인 감쇠는 같은 평균의 고정 학습률보다 원본 EER이 0.0521%p 낮고 오거부가 28건 적었다. 반면 노이즈 EER은 0.0289%p 높고 오수락은 36건 많았다. 평균 학습률을 높이기만 해도 노이즈에서 개선이 관찰됐다. [동일 평균 학습률 간 비교](development/mean-matched.csv)

코사인 `0.003 → 0.0003`은 배포본 대비 두 개발 시드 모두에서 노이즈 EER이 낮았고, 승격 기준 중 오거부 항목에서 탈락했다. 신규 오수락은 0건이고 기존 오수락 70건을 회복했다. 본인 쌍에서는 기존 오거부 7건을 회복하고 46건을 새로 거부했다. 오거부 순증은 혼합에서 11건, 스페클에서 10건이었다. 원본에서는 오수락 27→19건, 오거부 12→15건이었다. [조건별 차이](development/conditions.csv) · [셀별 임계값 및 실패 수](development/cosine-high-cells.csv) · [판정이 바뀐 촬영본 쌍](development/cosine-high-changes.csv)

## 학습·채점 방법

FVC2004의 rank-16 보정기만 C++ AdamW로 학습했다. 공통 백본, 다른 센서의 계수, 초기화 시드 104, 배치 시드 5123, 학습용 노이즈 시드 13513을 고정했다. 20스텝마다 원본 삼중항 3개와 노이즈 삼중항 1개를 사용해 모든 설정의 80개 삼중항과 순서를 일치시켰다. 단계 감쇠는 처음 4스텝 후 한 번 낮췄고 선형·코사인 감쇠는 첫 스텝에서 마지막 스텝까지 적용했다. 각 업데이트 직전에 학습률만 설정하여 AdamW의 모멘트와 누적 스텝을 유지했다. 학습과 개발 평가에 같은 원본 촬영본을 사용했다. [스텝별 실제 학습률과 손실](training-steps.csv) · [배치](batches.csv) · [학습 계수 해시](training.csv)

각 셀에서 서로 다른 촬영본의 본인 280쌍과 타인 2,880쌍을 채점했다. 해시를 확인한 추출 템플릿을 재사용하고 각 설정의 실제 DLL로 `KISA_Compare`를 실행했다. 배포 DLL과 7개 학습 설정에서 합계 328,640회 비교했고 추출·비교 실패는 0건이었다. 고정 0.001과 0.003은 직전 실험의 계수·DLL 해시와 13개 셀의 쌍별 점수를 재현했다. 점수 압축본을 다시 열어 104개 셀 각각의 3,160개 점수와 SHA-256을 확인했다. [입력·소스 해시](assets.csv) · [쌍별 점수 압축본](development/scores.zip) · [검증 기록](development/verification.json)

## 공식 배포 지표와 실험 파일

현재 배포본의 공식 5개 시드·전체 10-ID 기록은 FVC2004 원본 **1.4087%**, 양측 노이즈 **2.4077%**이고, 세 DB 동일 가중 평균은 **0.9739% / 2.2635%**다. 이번에는 승격 후보가 없어 FVC2000·2002의 회귀와 세 DB 공식 시드 평가 단계에 진입하지 않았다. 위 공식 수치는 과거 배포 검증 기록에서 가져왔다. [공식 결과 CSV](../../reports/cpp-release-rebuilt-inputs/summary.csv) · [후보 선정 기록](selection.json)

- 현재 배포 DLL SHA-256은 `9294c8d4e4217ed4a611a549878337010e4e34a997cf6770d004641abf41274e`다. [배포 DLL](../../dist/IndustryAlgorithm.dll)
- 개발용 코사인 DLL SHA-256은 `05874d8101b0d9becd8109570be564958ae18f8896c9be63a22913e9c7c11aef`, 함께 보관한 런타임은 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`다. [개발용 DLL](../../build/fvc2004-lr-schedule/development-cosine-high/IndustryAlgorithm.dll) · [런타임](../../build/fvc2004-lr-schedule/development-cosine-high/onnxruntime.dll) · [빌드 및 계수 해시](build-cosine-high.json)

## 재현

기존 연구 빌드 도구와 LibTorch, 동결 배포 소스, 템플릿 및 시드별 평가 입력을 갖춘 저장소 루트의 Windows 명령 프롬프트에서 실행한다. PowerShell이 C++ 학습기와 DLL 빌드, 채점, 검증을 순서대로 실행한다.

```cmd
powershell -NoProfile -ExecutionPolicy Bypass -File log\fvc2004-lr-schedule\train.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File log\fvc2004-adapter-lr\run.ps1 development -Study log\fvc2004-lr-schedule
powershell -NoProfile -ExecutionPolicy Bypass -File log\fvc2004-adapter-lr\summarize.ps1 development -Study log\fvc2004-lr-schedule
powershell -NoProfile -ExecutionPolicy Bypass -File log\fvc2004-lr-schedule\verify.ps1 development
```
