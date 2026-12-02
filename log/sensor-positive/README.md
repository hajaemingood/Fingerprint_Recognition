# 센서별 점수 결합과 FVC2002 전경 보정

새 시드 다섯 개의 실제 DLL 평가에서 세 DB 양쪽 노이즈 평균 EER이 4.07% → 3.82%였다. [최종 결과와 조건별 변화](RESULTS.md)

기준은 직전 다섯 시드 평가에서 세 DB 평균 EER 3.97%를 기록한 실험 DLL `refined-hard`다. `dist/`의 발표본은 ID-B다. 이 실험의 목표는 이미 학습한 촬영본에 처음 보는 노이즈를 독립적으로 가했을 때 서로 다른 촬영본 사이의 본인·타인 분리 성능을 높이는 것이다. [이전 결과](../id-b-refinement/RESULTS.md) · [평가 전 고정한 조건](protocol.md)

## 변경한 요소

- **센서별 가중치.** 등록·비교 시 KISA가 전달하는 센서 번호를 버전 3 템플릿의 헤더에 기록한다. 같은 FVC2000 센서끼리만 질감과 특징점 점수를 50:50으로 결합한다. 구형 버전 1 템플릿 또는 다른 센서 조합에는 22:78을 쓴다. 헤더와 512개 실수를 포함해 2,056바이트다. [템플릿](../../src/feature/sensor_template.h) · [KISA 비교](../../src/api/kisa_api.cpp)
- **어려운 본인 쌍.** 기존 기준의 투영층 학습을 동일한 ID-B 체크포인트와 80스텝으로 재현하고 FVC2002의 본인 촬영본 상대만 바꿨다. 동결 모델에서 두 독립 노이즈 관측이 모두 원본보다 점수가 낮아진 쌍을 우선했다. 320개 FVC2002 본인 슬롯 중 92개의 상대가 달라졌고 모든 역할의 영상·픽셀 노이즈 노출 횟수가 일치했다. [학습 코드](../../tools/noisy_kisa/id_train.cpp) · [배치 검증](training-audit.csv)
- **전경 마스크 진단.** ONNX 이진화의 마스크를 소비하는 곱셈 한 곳에만 새 입력을 연결했다. 같은 노이즈 영상의 자체 마스크를 다시 주었을 때 일반 경로와 임베딩 및 반올림 점수가 같았다. 깨끗한 원본의 마스크를 주면 σ=40에서 EER이 두 개발 시드 모두 3%p 이상 내려갔다. 원본을 참조하는 이 조건은 개발 진단에만 사용한다. [마스크 교체 결과](mask-swap.csv) · [그래프 변경 및 계측](../../tools/noisy_kisa/mask_swap.cpp)
- **실제 입력의 융선 방향.** FVC2002의 중값 필터·리사이즈 결과에서 17×17 이웃의 가로·세로 Sobel 그래디언트를 누적한다. 한 방향으로 모인 정도가 0.18 이상인 곳에 2픽셀 여유를 두고 기존 ONNX 전경과 교집합을 취한다. 다른 센서는 보정 입력을 전부 1로 채운다. 이 방식은 노이즈 이름이나 원본을 요구하지 않는다. [방향 계산](../../src/feature/ridge_coherence.h) · [개발 폴더별 측정](orientation-development.csv)

## 재현

Windows 저장소 루트에서 [직전 실험](../id-b-refinement/README.md)의 로컬 모델·특징 캐시·원본 TIFF·연구 도구를 준비하고 다음 명령을 실행한다. 모델은 `experiments/noisy-kisa/refinement/`, 보정 그래프는 `experiments/noisy-kisa/sensor-positive/`, 후보 DLL은 `experiments/noisy-kisa/dll/` 아래에 생성한다.

```powershell
python tools/noisy_kisa/sensor_study.py prepare
python tools/noisy_kisa/sensor_study.py select
python tools/noisy_kisa/sensor_study.py final
python tools/noisy_kisa/sensor_study.py report
python tools/noisy_kisa/sensor_study.py timing
```

미세조정·마스크 진단·방향 보정은 산출물 옆의 `*.cache.json`에 실행 인자와 입력·연구 실행 파일·런타임·출력의 SHA-256을 기록한다. 기록이 없는 기존 캐시는 해당 단계를 다음에 실행할 때 한 번 다시 계산한다. 방향 보정은 조건별 TIFF를, 미세조정은 입력 특징 벡터와 증강 목록을 확인한다.

최종 성능은 세 DB의 여섯 양쪽 노이즈 조건을 같은 비중으로 평균한다. 한 조건은 촬영본 80장, 본인 280쌍, 타인 2,880쌍이다. 다섯 시드에서 DLL당 노이즈 284,400쌍과 별도 원본 9,480쌍을 채점한다. `final`은 DLL·런타임·입력 목록의 해시가 일치하는 템플릿을 재사용한다.
