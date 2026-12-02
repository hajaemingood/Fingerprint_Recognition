# ID-B 후속 EER 실험

실험 대상은 학습에 포함된 FVC 240장의 새로운 노이즈 버전이다. 각 DB 안에서 서로 다른 촬영본의 본인 280쌍·타인 2,880쌍을 비교한다. 배포 기준은 ID-B이며 후보 DLL은 로컬 `experiments/noisy-kisa/dll/refined-hard/`에 있다. [최종 결과](RESULTS.md) · [사전 계획](protocol.md) · [개발 선택과 모델 해시](selection.json)

최신 후보의 개발 템플릿으로 FVC2000의 질감 비중을 다시 비교하고 FVC2002의 반복 오판을 조사했다. [EER 개선 이력과 후속 후보](EER-review.md) · [분기 가중치 재채점](exploratory-branch-weights.csv)

로컬 `main`의 기반 커밋은 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`이며, 실험 시작 시 작업 트리에는 ID-B 배포 변경이 있었다. 기준 버전은 발표 DLL과 그 안의 ONNX SHA-256으로 식별한다. [바이너리 식별값](artifacts.csv)

## 변경한 학습 방식

기존 ID-B의 두 투영층에서 시작해 같은 80스텝을 추가 학습했다. 매 스텝에서 세 DB 각각에 같은 손가락의 다른 촬영본을 포함한 삼중항 네 개를 넣었다. 등록·본인·타인 역할에 서로 독립적으로 노이즈를 생성했다.

- **추가 학습 대조군**은 기존 ID-B의 삼중항과 ID 분류 손실을 그대로 쓴다.
- **어려운 타인 선택**은 학습 배치 절반의 타인만 서로 교환한다. 동결한 ID-B에서 노이즈 쌍 점수가 높고 원본 대비 점수도 오른 서로 다른 손가락 쌍에 우선순위를 준다. 각 영상과 픽셀 노이즈의 노출 횟수는 동일하다. 960개 타인 배정 중 465개가 바뀌었다. [배치 감사](schedule-audit.csv)
- **원본 임베딩 일관성**은 세 역할 모두에서 손상 영상 출력과 동결 ID-B 원본 출력 간 가중 제곱거리 손실을 추가한다. 이를 단독으로 시험하고 어려운 타인 선택과의 결합도 비교했다.
- **배경 처리**는 FVC2002 중값 필터 직후에 밝고 평탄한 영역을 흰색으로 혼합한다. 고정 밝기 기준과 영상별 상대 밝기 기준을 구분해 평가했다. [전경 변화](mask-diagnostic.csv) · [고정 기준의 실제 픽셀 변화](mask-pixels.csv) · [상대 기준 보조 실험 계획](background-followup.md)

## 재현

저장소 루트에서 Windows 네이티브 연구 빌드와 [이전 ID-B 실험](../id-specialization/RESULTS.md)의 특징 캐시를 사용한다. 먼저 `data/fvc/`의 원본 240장, `models/release/deepprint_id_b.onnx`, `experiments/noisy-kisa/dll/id-b/`의 기준 DLL과 런타임을 준비한다. 스크립트가 원본 영상·기준 모델·DLL의 해시와 동결 백본의 동일성을 검사한다. 개발 선택을 기록한 뒤 실제 두 DLL에서 새 시드를 평가한다.

```powershell
python tools/noisy_kisa/refinement.py prepare
python tools/noisy_kisa/refinement.py select
python tools/noisy_kisa/refinement.py final
python tools/noisy_kisa/refinement.py report
python tools/noisy_kisa/refinement.py timing
python tools/noisy_kisa/refinement.py background
```

미세조정과 전경 진단·밝기 보조 실험은 실행 설정과 연구 실행 파일·런타임·입력·산출물의 해시를 확인해 캐시를 재사용한다. `*.cache.json` 기록이 없는 단계는 다음 실행 때 한 번 다시 계산한다. 미세조정의 입력은 저장된 특징 벡터와 증강 목록이다.

큰 ONNX, 모델별 템플릿, 쌍별 정·역방향 점수, 노이즈 TIFF는 로컬 `experiments/noisy-kisa/`에 저장한다. 중단된 최종 평가는 `final`을 다시 실행한다. DLL·런타임·입력 목록 해시가 일치하는 템플릿을 재사용한다. `report`는 양쪽 노이즈와 한쪽 노이즈의 EER, 실패, 방향 차이를 집계하고 최종 TIFF 해시를 다시 검사한다. `background`는 FVC2002의 영상별 밝기 보조 실험을 개발 시드에서 재현한다. [실험 코드](../../tools/noisy_kisa/refinement.py) · [개발 후보 전체](development-grid.csv) · [내장 모델과 DLL 해시](artifacts.csv)
