# FVC2004 본인 오거부 보존 실험

| 현재 배포 DLL · 전체 10-ID 공식 평가 | 원본 EER | 양측 노이즈 6조건 평균 EER |
| --- | ---: | ---: |
| FVC2000 DB3_B | 0.8259% | 1.3123% |
| FVC2002 DB2_B | 0.3348% | 2.6249% |
| FVC2004 DB1_B | 1.4087% | 2.4077% |
| **세 DB 동일 가중 평균** | **0.8565%** | **2.1150%** |

**최종 결론은 현 배포본 유지다.** FVC2004 후보 하나를 학습해 빌드한 뒤 개발 41,080쌍을 실제 DLL로 비교했다. 고정 운영점의 오거부가 배포본 333건에서 352건으로 증가해 승격 조건을 19건 초과했다. 사전 규칙에 따라 이 단계에서 실험을 종료했다. [승격 판정](selection.json) · [개발 실측과 대조군](development-cells.csv)

첫 표는 해시가 일치하는 현재 설치본의 공식 기록 93셀·293,880쌍을 이번에 재집계한 값이다. 각 DB의 손가락 101~110을 8회씩 촬영한 원본 80장, 세 DB 총 240장이 평가 대상이다. 노이즈 EER은 등록·인증 양측에 같은 조건을 적용하고 5개 공식 시드, 6개 조건, 3개 DB 순서로 동일 가중 평균했다. 세 DB 목표선까지 원본은 **0.3565%p**(목표 <0.5%), 양측 노이즈는 **0.6150%p**(목표 <1.5%) 남았다. FVC2004 원본은 1% 목표선까지 **0.4087%p** 남았다. 이번 후보는 공식 평가와 혼용 템플릿 호환성 검증에 진입하지 않았다. [공식 재집계 CSV](release-official.csv) · [설치본의 기존 공식 셀](../fvc-lr-refinement/deployment/cells.csv)

## 후보와 두 대조군

| FVC2004 전체 10-ID · 개발 | 원본 EER | 시드 13217 노이즈 EER | 시드 13219 노이즈 EER | 노이즈 평균 | 오수락 | 오거부 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 배포본 · 보관 점수 재사용 | 1.4087% | 2.3876% | 2.2268% | 2.3072% | 282 | 333 |
| 직전 04-minutia130 · 보관 점수 재사용 | 1.2475% | 2.1759% | 2.0441% | 2.1100% | 240 | 352 |
| 이번 후보 · 실제 DLL 직접 채점 | 1.2475% | 2.1759% | 2.0441% | 2.1100% | 240 | 352 |

원본 1셀과 양측 노이즈 12셀에서 셀마다 서로 다른 촬영본 3,160쌍(본인 280쌍, 타인 2,880쌍)을 비교했다. 추출·비교 실패는 0건이었다. 배포본 대비 원본 EER은 0.1612%p, 노이즈 평균 EER은 0.1972%p 낮았고 오수락은 42건 줄었다. 이 변화는 직전 후보에서 이미 관측됐다. 이번 후보와 직전 후보의 13셀 점수를 촬영본 쌍별로 대조한 결과 **41,080쌍 중 점수 차이 0건**이었다. 셀별 EER 임계값과 고정 임계값 0.855의 FAR·FRR을 각각 기록했다. [직전 후보와 점수 대조](prior-score-parity.csv) · [개발 집계](development.csv) · [직접 측정한 점수 압축본](development/scores.zip)

| 개발 조건 | 배포 EER | 후보 EER | 오수락 배포 → 후보 | 오거부 배포 → 후보 | 신규 / 회복 오거부 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 원본 | 1.4087% | 1.2475% | 27 → 20 | 12 → 13 | 1 / 0 |
| 가우시안 σ=5 | 1.6022% | 1.4149% | 49 → 42 | 24 → 26 | 2 / 0 |
| 가우시안 σ=20 | 1.9457% | 1.7063% | 48 → 44 | 36 → 38 | 3 / 1 |
| 가우시안 σ=40 | 3.1324% | 2.8410% | 50 → 41 | 84 → 85 | 1 / 0 |
| 흑백 점 | 2.0933% | 1.9370% | 37 → 28 | 49 → 52 | 3 / 1 |
| 스페클 | 2.9129% | 2.7716% | 39 → 35 | 62 → 67 | 5 / 0 |
| 혼합 | 2.1565% | 1.9891% | 32 → 30 | 66 → 72 | 7 / 1 |

배포본 대비 신규 오거부 22건, 회복 오거부 3건이었다. 직전 후보가 새로 거부한 22건 중 이번 후보가 회복한 건수는 **0건**이다. 다른 촬영본에서 직전 후보 대비 새로 발생한 오수락과 오거부도 각각 0건이다. 오류 건수는 조건과 시드별 발생 횟수를 합산했다. [오류가 바뀐 촬영본의 세 점수](changed-pairs.csv) · [22건 추적 결과](overlap.json) · [조건별 집계](conditions.csv)

## 추가 손실이 작동하지 않은 이유

동결한 C++ 백본과 동일한 초기화에서 rank-16 보정기를 20회 갱신했다. 질감·특징점 학습률은 각각 0.0010과 0.0013이다. 기존 80개 트리플릿의 순서를 재현했다. 보조 본인 쌍은 원본과 학습 시드 13513의 양측 σ=40·양측 혼합에서 골랐다. 조건마다 본인 280쌍을 열거하고 배포 점수가 855점 이상인 쌍을 점수 오름차순, 동점이면 촬영본 쌍 인덱스 순으로 정렬했다. 매 단계에서 조건별 한 쌍씩 사용했다. [동결 프로토콜](protocol.json) · [본 학습 배치](batches.csv) · [단계별 학습률과 손실](steps.csv)

| 학습 조건 | 배포본이 수락한 본인 쌍 / 280 | 보조 손실에 사용한 쌍 | 해당 갱신 직전 후보 점수 범위 | 손실이 양수였던 횟수 |
| --- | ---: | ---: | ---: | ---: |
| 원본 | 268 | 20 | 856~881 | 0 |
| 양측 σ=40 | 239 | 20 | 859~879 | 0 |
| 양측 혼합 | 240 | 20 | 858~880 | 0 |

추가 손실은 각 단계에서 **선택한 쌍의 당시 점수**가 856점 미만일 때만 기울기를 만든다. 원본 110번의 1회·3회 촬영본은 배포본에서 855점이었고, 첫 단계에 선택됐을 때는 이미 856점이어서 손실이 0이었다. 20단계 학습이 끝난 뒤 실제 후보 DLL은 같은 쌍에 853점을 부여해 거부했다. 이 쌍은 이후 단계의 보조 쌍에 다시 포함되지 않았다. 60회 전체에서 추가 손실이 0이었고 결과 계수와 DLL의 SHA-256도 직전 후보와 일치했다. [단계별 선택 쌍과 점수](hinge.csv) · [보조 손실 작동 횟수](hinge-summary.csv) · [개발 판정 변경](development/candidate-changes.csv)

## 검증과 산출물

- 학습 입력 240개(원본 80개, σ=40 80개, 혼합 80개)에서 원본 TIFF 해시를 확인하고, 배포 DLL의 등록·인증 템플릿이 일치하는지 직접 확인했다. 템플릿에 담긴 원래 방향·좌우 반전, 흑백 점 복원 분기 선택, 반올림과 보정 상한을 학습 점수에 반영했다. 조건마다 본인 280쌍을 배포본과 직전 DLL에서 직접 비교해 **1,680회 정수 점수 차이 0건**을 확인한 뒤 학습을 시작했다. [템플릿 해시](training-templates.csv) · [대조군별 정수 점수 검증](forward-parity.csv)
- 추가 손실 가중치 0 대조 경로는 직전 후보의 계수 파일, 단계별 손실과 배치 파일을 바이트 단위로 재현했다. 이후 가중치 1의 신규 후보를 1회 학습했다. 두 개발 대조군은 보관된 점수 압축본의 해시와 셀별 정수 점수 해시를 검증해 재사용했다. 후보는 해시를 확인한 템플릿으로 실제 KISA_Compare를 실행했고 각 셀의 대표 입력에서 후보의 등록·인증 템플릿을 확인했다. 결과 압축본을 다시 열어 13셀 각각 3,160개 정수 점수의 길이와 해시를 검증했다. [학습 실행 기록](training-run.json) · [빌드 영수증](candidate-build.json) · [학습·소스·모델 해시](assets.csv)
- 현재 배포 DLL은 `979ea897c96dfde6bfd03dad1d1189c7dc4bdb2d08b04f179d337d56164467e5`다. 실험 DLL은 `e965c084749adc274aa6c03d381ac5df874cc5d61cac8de647d4dd17d2c72ec9`, 런타임은 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`다. 실험 DLL은 공용 빌드 폴더에 있다. [배포 DLL](../../dist/IndustryAlgorithm.dll) · [실험 DLL](../../build/fvc2004-final-fr-guard/cmake/IndustryAlgorithm.dll) · [실험 런타임](../../build/fvc2004-final-fr-guard/cmake/onnxruntime.dll)
- 원본 촬영본과 손가락은 보정 학습과 전체 평가에서 재사용됐다. 공식 노이즈 시드에도 과거 평가 이력이 있다. 결론의 적용 범위는 저장소의 세 DB다.

## Windows 명령 프롬프트에서 재현

현재 결과만 다시 확인할 때는 저장소 루트에서 아래 명령을 실행한다. 후보를 재학습하지 않고 보관된 점수로 승격 판정과 배포 표를 다시 계산한다.

```cmd
powershell -NoProfile -ExecutionPolicy Bypass -File log\fvc2004-final-fr-guard\assess.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File log\fvc2004-final-fr-guard\official.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File log\fvc2004-final-fr-guard\release-table.ps1
```

학습부터 독립 재현할 때는 동일한 연구용 LibTorch, MinGW, 동결 배포 소스, 직전 후보 계수·점수, 데이터와 manifest를 갖춘 작업 사본에서 이 실험의 전용 빌드 디렉터리 `build\fvc2004-final-fr-guard`가 비어 있는 상태로 시작한다. 같은 작업 사본에서 신규 후보를 중복 학습하지 않도록 학습 시작 기록을 검사한다.

```cmd
set "STUDY=log\fvc2004-final-fr-guard"
powershell -NoProfile -ExecutionPolicy Bypass -File "%STUDY%\prior.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%STUDY%\extract.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%STUDY%\compile.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%STUDY%\train.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%STUDY%\development.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%STUDY%\assess.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%STUDY%\official.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%STUDY%\release-table.ps1"
```
