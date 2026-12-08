# 과거 후보 38개의 결과와 재현 근거

명령은 저장소 루트에서 실행한다. 아래 드라이버는 과거 실험의 입력·선택 파일을 사용한다. 정확한 바이너리 복원이 필요하면 각 후보의 delta와 공통 ONNX를 사용한다. OUT은 새로 준비한 출력 폴더다. 런타임은 dist/onnxruntime.dll에서 복사한다.

개별 빌드 시점의 미커밋 소스 패치는 미확인이다. 각 후보의 복원 패치는 전체 DLL의 SHA-256으로 검증했다. [소스와 패치 기준](README.md) · [설정·해시 CSV](candidate-register.csv)

## adapter-holdout-0-20

coherence + Center + Sensor; fvc2002-adapter-60/adapter-holdout-0-20/continued.h. 20-step held control; compare to corresponding 60-step DLL.

- 결과와 당시 판단. [점수 CSV](../../log/fvc2002-adapter-60/deployment-review/holdout-0.csv) · [판단 기록](../../log/fvc2002-adapter-60/deployment-review/RESULTS.md)
- 드라이버 커밋 `f255c78a2ede545bc725de9b71807a4c43618d2f`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `5d7e0b6832a60d76d5a230d74030e82400c009fa11fcadece7f3ee1a450e342d`. DLL SHA-256 `709281d63bbee549637a436359a39511730452f73bd55fd6b250e5eee16f8f8c`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `powershell -File tools/noisy_kisa/build-candidate.ps1 -Name adapter-holdout-0-20 -Filter coherence -Center -Sensor -Model models/release/deepprint_ft_ordinary_gate.onnx -SensorAdapter experiments/noisy-kisa/fvc2002-adapter-60/adapter-holdout-0-20/continued.h`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/709281d63bbee549637a436359a39511730452f73bd55fd6b250e5eee16f8f8c.delta.gz OUT/IndustryAlgorithm.dll`.

## adapter-holdout-1-20

coherence + Center + Sensor; fvc2002-adapter-60/adapter-holdout-1-20/continued.h. 20-step held control; compare to corresponding 60-step DLL.

- 결과와 당시 판단. [점수 CSV](../../log/fvc2002-adapter-60/deployment-review/holdout-1.csv) · [판단 기록](../../log/fvc2002-adapter-60/deployment-review/RESULTS.md)
- 드라이버 커밋 `f255c78a2ede545bc725de9b71807a4c43618d2f`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `5d7e0b6832a60d76d5a230d74030e82400c009fa11fcadece7f3ee1a450e342d`. DLL SHA-256 `c8f31b5370490332b6b2356fa912c336b14a3344b439715a9e41e5cf37b65a13`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `powershell -File tools/noisy_kisa/build-candidate.ps1 -Name adapter-holdout-1-20 -Filter coherence -Center -Sensor -Model models/release/deepprint_ft_ordinary_gate.onnx -SensorAdapter experiments/noisy-kisa/fvc2002-adapter-60/adapter-holdout-1-20/continued.h`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/c8f31b5370490332b6b2356fa912c336b14a3344b439715a9e41e5cf37b65a13.delta.gz OUT/IndustryAlgorithm.dll`.

## adapter60-continued

coherence + Center + Sensor; fvc2002-adapter-60/continued.h. Continuation or extra-training control; from-step-one held review favored 20 steps.

- 결과와 당시 판단. [점수 CSV](../../log/fvc2002-adapter-60/native-cells.csv) · [판단 기록](../../log/fvc2002-adapter-60/deployment-review/RESULTS.md)
- 드라이버 커밋 `f255c78a2ede545bc725de9b71807a4c43618d2f`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `5d7e0b6832a60d76d5a230d74030e82400c009fa11fcadece7f3ee1a450e342d`. DLL SHA-256 `ba221e18f7cc86a7320012d2f8785eda96ce843d42a0f039361f75b7588dd5ca`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/adapter_continuation.py --train`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/ba221e18f7cc86a7320012d2f8785eda96ce843d42a0f039361f75b7588dd5ca.delta.gz OUT/IndustryAlgorithm.dll`.

## adapter60-held-control

coherence + Center + Sensor; fvc2002-adapter-60/held-control.h. Continuation or extra-training control; from-step-one held review favored 20 steps.

- 결과와 당시 판단. [점수 CSV](../../log/fvc2002-adapter-60/clean.csv) · [판단 기록](../../log/fvc2002-adapter-60/deployment-review/RESULTS.md)
- 드라이버 커밋 `f255c78a2ede545bc725de9b71807a4c43618d2f`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `5d7e0b6832a60d76d5a230d74030e82400c009fa11fcadece7f3ee1a450e342d`. DLL SHA-256 `9ca378e04bc5542b4ae9f0d86f5a0d3763f4b54893e7e8662b0620e0ee3de5fd`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/adapter_continuation.py --train`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/9ca378e04bc5542b4ae9f0d86f5a0d3763f4b54893e7e8662b0620e0ee3de5fd.delta.gz OUT/IndustryAlgorithm.dll`.

## adapter60-reverse-control

coherence + Center + Sensor; fvc2002-adapter-60/reverse-control.h. Continuation or extra-training control; from-step-one held review favored 20 steps.

- 결과와 당시 판단. [점수 CSV](../../log/fvc2002-adapter-60/clean.csv) · [판단 기록](../../log/fvc2002-adapter-60/deployment-review/RESULTS.md)
- 드라이버 커밋 `f255c78a2ede545bc725de9b71807a4c43618d2f`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `5d7e0b6832a60d76d5a230d74030e82400c009fa11fcadece7f3ee1a450e342d`. DLL SHA-256 `5b128923c32c921e93a76f54ac1ddb79d4d909de444f0f353936962e2717c8b9`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/adapter_continuation.py --train`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/5b128923c32c921e93a76f54ac1ddb79d4d909de444f0f353936962e2717c8b9.delta.gz OUT/IndustryAlgorithm.dll`.

## baseline

original historical release; SHA pinned by workflow.baseline. 기준.

- 결과와 당시 판단. [점수 CSV](../../log/noisy-kisa/native-eer.csv) · [판단 기록](../../log/noisy-kisa/candidate-status.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `a2b34f4d8c588288fb4b6579ca35db18b988cea88b26372d7e60bef11f817ffb`. DLL SHA-256 `dc28157c92dda32d418feec442f20944a7a929c573dd03e38f69041e40f3c872`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py baseline`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/dc28157c92dda32d418feec442f20944a7a929c573dd03e38f69041e40f3c872.delta.gz OUT/IndustryAlgorithm.dll`.

## center

bilateral + Center. 고정 조합에 포함.

- 결과와 당시 판단. [점수 CSV](../../log/noisy-kisa/native-eer.csv) · [판단 기록](../../log/noisy-kisa/candidate-status.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `a2b34f4d8c588288fb4b6579ca35db18b988cea88b26372d7e60bef11f817ffb`. DLL SHA-256 `566262f87ae4bffaf323b526aa9a7a9fa532099781b4cb29f63d4f47c92174ef`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py ablations`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/566262f87ae4bffaf323b526aa9a7a9fa532099781b4cb29f63d4f47c92174ef.delta.gz OUT/IndustryAlgorithm.dll`.

## clean-tuning-frozen

coherence + Center + Sensor; clean-tuning-frozen gated model. Hard-fold clean gain, average g40 and mixed regression vs frozen.

- 결과와 당시 판단. [점수 CSV](../../log/fvc2002-clean-tuning/dll-cells.csv) · [판단 기록](../../log/fvc2002-clean-tuning/dll-summary.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `6fa67dacbc0af74d1d3c6b453cf1716c1be1e4c88fffc1187aa57461ad271796`. DLL SHA-256 `6219d675da2d3ce1f72255e55bb51c2064057fada6cfa464f7657c1747a471c8`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/clean_fvc2002_tuning.py --native`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/6219d675da2d3ce1f72255e55bb51c2064057fada6cfa464f7657c1747a471c8.delta.gz OUT/IndustryAlgorithm.dll`.

## clean-tuning-hard-0

coherence + Center + Sensor; clean-tuning-hard-0 gated model. Hard-fold clean gain, average g40 and mixed regression vs frozen.

- 결과와 당시 판단. [점수 CSV](../../log/fvc2002-clean-tuning/dll-cells.csv) · [판단 기록](../../log/fvc2002-clean-tuning/dll-summary.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `d7b63db9dc42df97519ec224315ba3c880faecc7e5b8acea7e1a417c85420f61`. DLL SHA-256 `afc05a7ff8fb83edb10d0f434d0d63d505a562688b5ae314bff534bab816396c`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/clean_fvc2002_tuning.py --native`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/afc05a7ff8fb83edb10d0f434d0d63d505a562688b5ae314bff534bab816396c.delta.gz OUT/IndustryAlgorithm.dll`.

## clean-tuning-hard-1

coherence + Center + Sensor; clean-tuning-hard-1 gated model. Hard-fold clean gain, average g40 and mixed regression vs frozen.

- 결과와 당시 판단. [점수 CSV](../../log/fvc2002-clean-tuning/dll-cells.csv) · [판단 기록](../../log/fvc2002-clean-tuning/dll-summary.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `61f0720b7689d54d8659c402c46e384da459a454f73f8308a41f519b3c53ff96`. DLL SHA-256 `830d0d4516abca57e9eb733b9df807ceb727bee443b1d14cd7fd0c5f0f989c62`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/clean_fvc2002_tuning.py --native`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/830d0d4516abca57e9eb733b9df807ceb727bee443b1d14cd7fd0c5f0f989c62.delta.gz OUT/IndustryAlgorithm.dll`.

## coherence-018-exposure-20-gate

coherence threshold 0.18 + Center + Sensor, 20-step exposure. +0.028 pp but only 3 seed wins; failed adoption rule.

- 결과와 당시 판단. [점수 CSV](../../log/coherence-exposure/coherence-018-exposure-20-gate-native.csv) · [판단 기록](../../log/coherence-exposure/decision.json)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `f459d97b7d5efd2e5d5d24f868239a2ddd6e8b4eb6e8ae309a591381658d9061`. DLL SHA-256 `50bb23a6b4a420908cee1a2649b52e30b3408aed97dfdd4075653cdbcea2aa7a`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/coherence_exposure.py final`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/50bb23a6b4a420908cee1a2649b52e30b3408aed97dfdd4075653cdbcea2aa7a.delta.gz OUT/IndustryAlgorithm.dll`.

## fixed

median + Center, weight 0.22. 채택 기준 통과.

- 결과와 당시 판단. [점수 CSV](../../log/noisy-kisa/native-eer.csv) · [판단 기록](../../log/noisy-kisa/candidate-status.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `a2b34f4d8c588288fb4b6579ca35db18b988cea88b26372d7e60bef11f817ffb`. DLL SHA-256 `296548448a1f2f89941ac9c5e43122eecb5da5bbb46b9e5a210d70a090f06620`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py fixed`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/296548448a1f2f89941ac9c5e43122eecb5da5bbb46b9e5a210d70a090f06620.delta.gz OUT/IndustryAlgorithm.dll`.

## ft-ordinary-gate

coherence + Center + Sensor, ordinary gated projection. Primary gate failed; separate presentation package review in log/gate-finetune/presentation-verification.csv.

- 결과와 당시 판단. [점수 CSV](../../log/gate-finetune/ft-ordinary-gate-native.csv) · [판단 기록](../../log/gate-finetune/decision.json)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `5d7e0b6832a60d76d5a230d74030e82400c009fa11fcadece7f3ee1a450e342d`. DLL SHA-256 `ac390432f1b4b20b89ab6a6bc997e5439f45458db11bfdd1344bc4413667a9f6`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/gate_finetune.py final`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/ac390432f1b4b20b89ab6a6bc997e5439f45458db11bfdd1344bc4413667a9f6.delta.gz OUT/IndustryAlgorithm.dll`.

## fvc-benchmark-adapters

coherence + Center + Sensor; all-sensor-60/benchmark-adapters.h. Historical all-sensor research DLL; release parity recorded separately.

- 결과와 당시 판단. [점수 CSV](../../log/fvc-benchmark-adapters/native-cells.csv) · [판단 기록](../../log/fvc-benchmark-adapters/RESULTS.md)
- 드라이버 커밋 `f255c78a2ede545bc725de9b71807a4c43618d2f`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `5d7e0b6832a60d76d5a230d74030e82400c009fa11fcadece7f3ee1a450e342d`. DLL SHA-256 `9c72101790c54e0031305dafeee5197131c78a8323842305ad7d0f264b2b229a`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/benchmark_adapters.py build`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/9c72101790c54e0031305dafeee5197131c78a8323842305ad7d0f264b2b229a.delta.gz OUT/IndustryAlgorithm.dll`.

## fvc2002-adapter-clean

coherence + Center + Sensor; fvc2002-sensor-adapter/clean.h. Mixed adapter won clean screen and passed noise check.

- 결과와 당시 판단. [점수 CSV](../../log/fvc2002-sensor-adapter/clean-screen.csv) · [판단 기록](../../log/fvc2002-sensor-adapter/decision.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `5d7e0b6832a60d76d5a230d74030e82400c009fa11fcadece7f3ee1a450e342d`. DLL SHA-256 `b38f9fe82303fb3a76a219114829a8820a3310f43f17c63e3300202c47491393`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/fvc2002_sensor_adapter.py`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/b38f9fe82303fb3a76a219114829a8820a3310f43f17c63e3300202c47491393.delta.gz OUT/IndustryAlgorithm.dll`.

## fvc2002-adapter-mixed

coherence + Center + Sensor; fvc2002-sensor-adapter/mixed.h. Mixed adapter won clean screen and passed noise check.

- 결과와 당시 판단. [점수 CSV](../../log/fvc2002-sensor-adapter/noise-cells.csv) · [판단 기록](../../log/fvc2002-sensor-adapter/decision.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `5d7e0b6832a60d76d5a230d74030e82400c009fa11fcadece7f3ee1a450e342d`. DLL SHA-256 `581aa2a2adfcced04c6ae90507acea11eaeb4b653ee58e02da759d408d9fe14f`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/fvc2002_sensor_adapter.py`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/581aa2a2adfcced04c6ae90507acea11eaeb4b653ee58e02da759d408d9fe14f.delta.gz OUT/IndustryAlgorithm.dll`.

## geometry

Geometry, map.onnx. 개발 개선, 확인 ID의 FVC2002·2004 원본 악화로 조합에서 제외.

- 결과와 당시 판단. [점수 CSV](../../log/noisy-kisa/native-eer.csv) · [판단 기록](../../log/noisy-kisa/candidate-status.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `4d89a5fabaad737a8f305e75c98c690faa5fef9513f26a791757fc3354e42921`. DLL SHA-256 `41c470d8e1629e95974610a2b170590099c6674975d014973874fa81f4c68a22`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py geometry`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/41c470d8e1629e95974610a2b170590099c6674975d014973874fa81f4c68a22.delta.gz OUT/IndustryAlgorithm.dll`.

## held-baseline-0-independent

baseline, capture fold 0, independent.onnx; fixed settings in log/noisy-kisa/fold-feature-choice.csv. Held-capture control for selected fold or inner-fold hypothesis.

- 결과와 당시 판단. [점수 CSV](../../experiments/noisy-kisa/training/native/0-independent-baseline.csv) · [판단 기록](../../log/noisy-kisa/training-selection.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `6d54d392e1c9d7b13c760acb8c5198de27ebda8c0f6d67e7f66caf82fdf1bcd1`. DLL SHA-256 `f8e0ab57ed851994002c6446c6991c92388bc886a8c3ba1a0acc419c43c8e16e`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py held`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/f8e0ab57ed851994002c6446c6991c92388bc886a8c3ba1a0acc419c43c8e16e.delta.gz OUT/IndustryAlgorithm.dll`.

## held-baseline-0-old

baseline, capture fold 0, old.onnx; fixed settings in log/noisy-kisa/fold-feature-choice.csv. Held-capture control for selected fold or inner-fold hypothesis.

- 결과와 당시 판단. [점수 CSV](../../experiments/noisy-kisa/training/native/0-old-baseline.csv) · [판단 기록](../../log/noisy-kisa/training-selection.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `f6a8f632afd1cde822264bed72870783bad8db09dd8190a8e649d36d1f96e0c3`. DLL SHA-256 `024c42336d055e35e3c4e7a2a66701537ac4448af92612a55c57ae07b595bb7b`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py held`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/024c42336d055e35e3c4e7a2a66701537ac4448af92612a55c57ae07b595bb7b.delta.gz OUT/IndustryAlgorithm.dll`.

## held-baseline-1-old

baseline, capture fold 1, old.onnx; fixed settings in log/noisy-kisa/fold-feature-choice.csv. Held-capture control for selected fold or inner-fold hypothesis.

- 결과와 당시 판단. [점수 CSV](../../experiments/noisy-kisa/training/native/1-old-baseline.csv) · [판단 기록](../../log/noisy-kisa/training-selection.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `ebd32e845bc15776209cb7ce2e23c4c1407afe6155797efcd353f22ba63ad3f4`. DLL SHA-256 `6071915afe2efb2e011ca6aacba7d2e1ba269562e58e3b47a78fe7c5675c23e5`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py held`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/6071915afe2efb2e011ca6aacba7d2e1ba269562e58e3b47a78fe7c5675c23e5.delta.gz OUT/IndustryAlgorithm.dll`.

## held-baseline-2-old

baseline, capture fold 2, old.onnx; fixed settings in log/noisy-kisa/fold-feature-choice.csv. Held-capture control for selected fold or inner-fold hypothesis.

- 결과와 당시 판단. [점수 CSV](../../experiments/noisy-kisa/training/native/2-old-baseline.csv) · [판단 기록](../../log/noisy-kisa/training-selection.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `1d4c73a3962d8b34574b7e69787d5363d214c6f32a17ac4ca35ee4456bab3622`. DLL SHA-256 `6a5b8cd01c6748d96b7c2e6c520bd5ab8d8a670d37673a385a537810b2bc9720`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py held`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/6a5b8cd01c6748d96b7c2e6c520bd5ab8d8a670d37673a385a537810b2bc9720.delta.gz OUT/IndustryAlgorithm.dll`.

## held-baseline-3-old

baseline, capture fold 3, old.onnx; fixed settings in log/noisy-kisa/fold-feature-choice.csv. Held-capture control for selected fold or inner-fold hypothesis.

- 결과와 당시 판단. [점수 CSV](../../experiments/noisy-kisa/training/native/3-old-baseline.csv) · [판단 기록](../../log/noisy-kisa/training-selection.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `beb024c6eabc5257d7f0bdc447e56cfc40145fcdd9b790ba44ab30493c817390`. DLL SHA-256 `0992865f4eaf97b24b5dc5eb4f1ad766e00ad4b0ad3b5f0034916cdd7fbd964f`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py held`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/0992865f4eaf97b24b5dc5eb4f1ad766e00ad4b0ad3b5f0034916cdd7fbd964f.delta.gz OUT/IndustryAlgorithm.dll`.

## held-fixed-0-independent

fixed, capture fold 0, independent.onnx; fixed settings in log/noisy-kisa/fold-feature-choice.csv. Held-capture control for selected fold or inner-fold hypothesis.

- 결과와 당시 판단. [점수 CSV](../../experiments/noisy-kisa/training/native/0-independent-fixed.csv) · [판단 기록](../../log/noisy-kisa/training-selection.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `6d54d392e1c9d7b13c760acb8c5198de27ebda8c0f6d67e7f66caf82fdf1bcd1`. DLL SHA-256 `ee9a7ef3412a10ddb43ae3413df5de23b722ba70c7053baf16d5d0ddb8266c06`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py held`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/ee9a7ef3412a10ddb43ae3413df5de23b722ba70c7053baf16d5d0ddb8266c06.delta.gz OUT/IndustryAlgorithm.dll`.

## held-fixed-1-independent

fixed, capture fold 1, independent.onnx; fixed settings in log/noisy-kisa/fold-feature-choice.csv. Held-capture control for selected fold or inner-fold hypothesis.

- 결과와 당시 판단. [점수 CSV](../../experiments/noisy-kisa/training/native/1-independent-fixed.csv) · [판단 기록](../../log/noisy-kisa/training-selection.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `5d0e4f00d4c2337ec1b22f9070821110a37b46efa8c1a1996136950b09788067`. DLL SHA-256 `2485aae509f1953dec4fabe7e74e6343fb71810b2fd5762ef9e3df2da5867227`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py held`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/2485aae509f1953dec4fabe7e74e6343fb71810b2fd5762ef9e3df2da5867227.delta.gz OUT/IndustryAlgorithm.dll`.

## held-fixed-2-independent

fixed, capture fold 2, independent.onnx; fixed settings in log/noisy-kisa/fold-feature-choice.csv. Held-capture control for selected fold or inner-fold hypothesis.

- 결과와 당시 판단. [점수 CSV](../../experiments/noisy-kisa/training/native/2-independent-fixed.csv) · [판단 기록](../../log/noisy-kisa/training-selection.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `053cc9b92338e8497212264b1ba782152599e1b77e54c162dc93ddce7a344ffe`. DLL SHA-256 `a9197a3a1b25871bddfbcbdf9005776032655fe0db5f288343545717747e3e03`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py held`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/a9197a3a1b25871bddfbcbdf9005776032655fe0db5f288343545717747e3e03.delta.gz OUT/IndustryAlgorithm.dll`.

## held-fixed-3-independent

fixed, capture fold 3, independent.onnx; fixed settings in log/noisy-kisa/fold-feature-choice.csv. Held-capture control for selected fold or inner-fold hypothesis.

- 결과와 당시 판단. [점수 CSV](../../experiments/noisy-kisa/training/native/3-independent-fixed.csv) · [판단 기록](../../log/noisy-kisa/training-selection.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `8dfed9b5a1d8eff1aeb59d54f61522389456efaa4d818f626c5377860b04f831`. DLL SHA-256 `ac9471b2810ac5d2dd9a39a8b9eea109c4ca7fe60fbff2f7f751b058037429be`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py held`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/ac9471b2810ac5d2dd9a39a8b9eea109c4ca7fe60fbff2f7f751b058037429be.delta.gz OUT/IndustryAlgorithm.dll`.

## id-a

median + Center, weight 0.22, id-a. ID-B selected over ID-A; five positive noise seeds.

- 결과와 당시 판단. [점수 CSV](../../experiments/noisy-kisa/scores/id-a/FVC2002_DB2_B_g40_6121.csv) · [판단 기록](../../log/id-specialization/decision.json)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `9088a3b59e0a941e1179e9d603e0d7b6fd1eaa83ba4305648bc01166725678fe`. DLL SHA-256 `7b9d2402124ce069f71b325e263926975f96ae96ac7ee30911942608a98c3f1c`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/id_study.py all`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/7b9d2402124ce069f71b325e263926975f96ae96ac7ee30911942608a98c3f1c.delta.gz OUT/IndustryAlgorithm.dll`.

## id-b

median + Center, weight 0.22, id-b. ID-B selected over ID-A; five positive noise seeds.

- 결과와 당시 판단. [점수 CSV](../../log/id-specialization/native-final.csv) · [판단 기록](../../log/id-specialization/decision.json)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `8508f8e08099768a1c3264315665ae8f6f3568806e6cc05bb0bca12c22c4fea7`. DLL SHA-256 `e8e305f30228a569ad02b4fa688f265425e8d3ccd43e84fd061633efd2243944`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/id_study.py all`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/e8e305f30228a569ad02b4fa688f265425e8d3ccd43e84fd061633efd2243944.delta.gz OUT/IndustryAlgorithm.dll`.

## lowfar-center

Fvc2002Alignment center; evaluate existing comparison bank. Both alignment arms lost development TAR at the low-FAR operating point.

- 결과와 당시 판단. [점수 CSV](../../log/fvc2002-lowfar/operating-points.csv) · [판단 기록](../../log/fvc2002-lowfar/operating-points.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `5d7e0b6832a60d76d5a230d74030e82400c009fa11fcadece7f3ee1a450e342d`. DLL SHA-256 `102c1959b352117e060c0b5daa07036fc7ad5c66daf92696cbc38cf925575e26`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/lowfar_study.py`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/102c1959b352117e060c0b5daa07036fc7ad5c66daf92696cbc38cf925575e26.delta.gz OUT/IndustryAlgorithm.dll`.

## lowfar-center-roll

Fvc2002Alignment center-roll; evaluate existing comparison bank. Both alignment arms lost development TAR at the low-FAR operating point.

- 결과와 당시 판단. [점수 CSV](../../log/fvc2002-lowfar/operating-points.csv) · [판단 기록](../../log/fvc2002-lowfar/operating-points.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `5d7e0b6832a60d76d5a230d74030e82400c009fa11fcadece7f3ee1a450e342d`. DLL SHA-256 `2f98eefea546034fe40147b0c1ad78da13e9b09aaa39942a4e6a8bd35c1287ab`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/lowfar_study.py`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/2f98eefea546034fe40147b0c1ad78da13e9b09aaa39942a4e6a8bd35c1287ab.delta.gz OUT/IndustryAlgorithm.dll`.

## median

median. 고정 조합에 포함.

- 결과와 당시 판단. [점수 CSV](../../log/noisy-kisa/native-eer.csv) · [판단 기록](../../log/noisy-kisa/candidate-status.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `a2b34f4d8c588288fb4b6579ca35db18b988cea88b26372d7e60bef11f817ffb`. DLL SHA-256 `81bd8b9ab3f1bcd990f7ed6ca7a9c85e33478b89a6f06b467e654422f2271281`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py ablations`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/81bd8b9ab3f1bcd990f7ed6ca7a9c85e33478b89a6f06b467e654422f2271281.delta.gz OUT/IndustryAlgorithm.dll`.

## none

no filter. 개발 탈락.

- 결과와 당시 판단. [점수 CSV](../../log/noisy-kisa/native-eer.csv) · [판단 기록](../../log/noisy-kisa/candidate-status.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `a2b34f4d8c588288fb4b6579ca35db18b988cea88b26372d7e60bef11f817ffb`. DLL SHA-256 `69796fb40095325faa778029d82ab67bebb416f40fadfd98f6251c13bd467711`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py ablations`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/69796fb40095325faa778029d82ab67bebb416f40fadfd98f6251c13bd467711.delta.gz OUT/IndustryAlgorithm.dll`.

## refined-hard

locked 80-step hard model, median + Center, weight 0.22. Passed, +0.767 pp primary gain.

- 결과와 당시 판단. [점수 CSV](../../log/id-b-refinement/refined-hard-native.csv) · [판단 기록](../../log/id-b-refinement/decision.json)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `4bc9ca58c1d8e541ca84641bf320d62a8880891454fb31a15517c53d1fb4a29c`. DLL SHA-256 `74c22bf82816dab53cd5f5623f1094d10338bcbe4257be6f695096c6d1519363`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/refinement.py final`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/74c22bf82816dab53cd5f5623f1094d10338bcbe4257be6f695096c6d1519363.delta.gz OUT/IndustryAlgorithm.dll`.

## sensor-hard

median + Center + Sensor, weight 0.22. Gated arm selected; ungated extractor serves as development control.

- 결과와 당시 판단. [점수 CSV](../../log/sensor-positive/development.csv) · [판단 기록](../../log/sensor-positive/selection.json)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `4bc9ca58c1d8e541ca84641bf320d62a8880891454fb31a15517c53d1fb4a29c`. DLL SHA-256 `1312058bcc880c7e2439d9b163bff29f683e304db8c1963b9373ec9f5e6448dc`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/sensor_study.py prepare`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/1312058bcc880c7e2439d9b163bff29f683e304db8c1963b9373ec9f5e6448dc.delta.gz OUT/IndustryAlgorithm.dll`.

## sensor-hard-gate

coherence + Center + Sensor, weight 0.22. Gated arm selected; ungated extractor serves as development control.

- 결과와 당시 판단. [점수 CSV](../../log/sensor-positive/sensor-hard-gate-native.csv) · [판단 기록](../../log/sensor-positive/selection.json)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `unconfirmed`.
- 모델 SHA-256 `9807d2313338f9814c1454f1f9fc2c852d2553d1c4dbe07584cec9057d593335`. DLL SHA-256 `b31e97d0140ded006f2623baa70bd82ac48ddaafdc2ff9a674cf0209d3ca6301`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/sensor_study.py final`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/b31e97d0140ded006f2623baa70bd82ac48ddaafdc2ff9a674cf0209d3ca6301.delta.gz OUT/IndustryAlgorithm.dll`.

## trained

fold 4 independent, median + Center, weight 0.22. 채택.

- 결과와 당시 판단. [점수 CSV](../../log/noisy-kisa/native-eer.csv) · [판단 기록](../../log/noisy-kisa/candidate-status.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `662946f8cd8852e13f2085e1604f29896f933d7739de5d1bcd9904b861a55873`. DLL SHA-256 `6807bd4fec7c37bd35685eea534031996437ab848fcd16aab5c318bbaac18c7b`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py deploy`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/6807bd4fec7c37bd35685eea534031996437ab848fcd16aab5c318bbaac18c7b.delta.gz OUT/IndustryAlgorithm.dll`.

## trained-only

fold 4 independent, bilateral, weight 0.22. 학습 단독 효과 대조.

- 결과와 당시 판단. [점수 CSV](../../log/noisy-kisa/native-eer.csv) · [판단 기록](../../log/noisy-kisa/candidate-status.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `662946f8cd8852e13f2085e1604f29896f933d7739de5d1bcd9904b861a55873`. DLL SHA-256 `d9972b0c4824fed1acdff0f181292836a38071b9f678bcd0f4b08a67425dca86`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py deploy`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/d9972b0c4824fed1acdff0f181292836a38071b9f678bcd0f4b08a67425dca86.delta.gz OUT/IndustryAlgorithm.dll`.

## weight

bilateral, weight 0.50. 고정 조합은 질감 가중치 0.22.

- 결과와 당시 판단. [점수 CSV](../../log/noisy-kisa/native-eer.csv) · [판단 기록](../../log/noisy-kisa/candidate-status.csv)
- 드라이버 커밋 `318bf5152d519ef457489f6a1b7fd8dd5eeecdc5`. 기록된 과거 체크아웃 `4ccb5b11039470b5b2c3997d2c9408d43c3a2f31`.
- 모델 SHA-256 `a2b34f4d8c588288fb4b6579ca35db18b988cea88b26372d7e60bef11f817ffb`. DLL SHA-256 `aeb3bc64990c1d732cb3985e23369dcefc05ea50b707514a11c83e938319cd9f`. 런타임 SHA-256 `4cb41e89b8bf30578e1dd95e9c40292d61974a4bfcd666409302c4f0c5aa8ce0`.
- 드라이버 또는 평가 명령 `python tools/noisy_kisa/workflow.py fixed`.
- 바이트 단위 복원 명령 `python -B reports/experiment-cleanup/replay.py reports/experiment-cleanup/deltas/aeb3bc64990c1d732cb3985e23369dcefc05ea50b707514a11c83e938319cd9f.delta.gz OUT/IndustryAlgorithm.dll`.
