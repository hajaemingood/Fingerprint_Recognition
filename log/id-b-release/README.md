# 발표 DLL 교체 검증

발표용 `dist/IndustryAlgorithm.dll`은 독립 노이즈 실험에서 채택한 ID-B의 원본 바이너리다. 배포 패키지에 GUI와 ONNX Runtime을 함께 둔다. 이전 패키지의 세 파일과 SHA-256 목록은 로컬 `experiments/noisy-kisa/dll/baseline/`에 보관했다. 모델이 바뀌었으므로 저장해 둔 등록·비교 템플릿은 ID-B로 다시 추출한다. [패키지별 해시](artifacts.csv) · [노이즈 실험과 적용 범위](../id-specialization/RESULTS.md)

## 빌드와 비교 방법

저장소 루트에서 실행한다. PowerShell 기본 설치 경로는 `dist/`다. 아래 명령은 별도 폴더에 같은 구성으로 빌드·테스트·설치하고, 현재 PC의 원본 TIFF 경로를 담은 GUI용 CSV 세 개를 생성한다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools/build-release.ps1 -InstallPrefix experiments/release-id-b/rebuilt
python tools/noisy_kisa/release_check.py pairs experiments/release-id-b/gui
```

발표 GUI에서 `dist/IndustryAlgorithm.dll`을 선택한다. **불러오기**에서 DB의 CSV를 열고 **비교 실행**을 누른다. 완료 후 **보고서 저장**에서 인식 성능과 비교별 결과를 포함한 HTML을 선택한다. 다음 명령은 FVC2002 예시다. 마지막 인자에는 방금 저장한 파일을 지정한다.

```powershell
python tools/noisy_kisa/release_check.py check FVC2002_DB2_B experiments/release-id-b/gui/FVC2002-report.html
```

DB마다 본인 280쌍과 타인 2,880쌍을 확인한다. 검증 코드는 모든 파일명·방향·정답과 GUI가 반환한 0.001 단위 점수 목록의 SHA-256을 확인한다. 집계 기준은 실패를 포함한 EER이다. 원본 240장은 학습에 포함되었다. 양측 노이즈 평균 4.90%는 별도 실험에서 같은 촬영본에 새 노이즈 시드 5개를 적용한 결과다. [원본 검증 CSV](verification.csv) · [시드별 노이즈 결과](../id-specialization/seed-results.csv)

## 비교 대상

- `previous`는 교체 직전 발표본이다. `promoted`는 실제로 `dist/`에 설치한 ID-B다. `rebuilt`는 기본 MinGW Release 빌드로 별도 설치한 바이너리다. DLL별 내장 ONNX도 직접 읽어 해시를 대조했다. [파일 해시](artifacts.csv)
- 배포 DLL과 이번 재빌드 DLL은 각각 267,494,490바이트다. 두 파일에서 COFF 타임스탬프, PE 체크섬, export 디렉터리 타임스탬프 세 필드를 제외한 모든 바이트가 일치했다. 공개 체크포인트에서 사전학습 ONNX를 새로 내보낸 뒤 ID-B를 복원하는 경로도 확인했다.
- 원본 결과는 발표 GUI의 HTML, 채택 당시 실험 DLL의 KISA 점수, 재빌드한 DLL의 KISA 점수로 검증한다. 각 DB에서 재빌드본의 등록·비교 템플릿 160개를 실험 DLL과 바이트 단위로 대조하고, 모든 쌍을 양방향으로 정합한다. [쌍별 점수 검증 요약](verification.csv)
- 원본 EER의 이전 값은 교체 직전 발표본에서 측정했다. 노이즈 실험의 6.22%는 이전 학습 후보 `trained`에서 측정했다. [이전 발표본 원본 EER](../noisy-kisa/clean-baseline.csv) · [ID-B와 trained 비교](../id-specialization/summary.csv)
