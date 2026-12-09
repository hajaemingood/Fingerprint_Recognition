# 지문 인식 C++17 수업 제출본

Windows x64에서 DeepPrint 지문 인식 DLL, Win32 평가 GUI, 전체 데이터셋 검증기 `verify_fvc`를 빌드한다. 공개 함수는 `include/kisa_api.h`, 등록·인증·비교 진입점은 `src/api/kisa_api.cpp`에 있다. `src/feature/fvc2004_template.h`는 원본·복원·좌우 반전 특징의 저장 형식을 읽고 쓴다. `src/matching/sensor_matcher.cpp`는 같은 센서의 특징을 보정한 뒤 질감·특징점 점수를 결합한다. 실험용 학습 도구와 과거 후보 모델은 연구 저장소에 보관한다.

새 Git 클론에서는 먼저 [DeepPrint 최초 빌드 준비](#deepprint-최초-빌드-준비)를 진행합니다. 모델과 SDK가 동봉된 독립 제출본은 아래 빌드 단계에서 시작합니다.

## 빌드와 실행

검증 환경은 MSYS2 UCRT64의 MinGW g++와 CMake다. `C:\msys64\ucrt64\bin`의 컴파일러·Make를 설치하고 해당 경로와 CMake를 PATH에 추가한다. 제출본에는 원본 240장, 확정 ONNX 모델, 보정 계수, ONNX Runtime SDK 헤더·런타임이 포함된다. 저장소 루트 또는 제출본 루트의 Windows 명령 프롬프트에서 실행한다.

```cmd
powershell -NoProfile -ExecutionPolicy Bypass -File tools\build-release.ps1
build\local-demo\fingerprint_compare.exe
build\local-demo\verify_fvc.exe build\local-demo\IndustryAlgorithm.dll build\full-fvc-results
```

빌드 스크립트는 CMake, C++ 컴파일러, CTest를 실행하고 `build/local-demo`에 설치한다. GUI에는 같은 폴더의 DLL을 지정한다. 공식 평가기의 마지막 인자는 새 결과 폴더다. 출력은 조건별 `cells.csv`, DB별 `summary.csv`, 바이너리 해시 `package.csv`다. 평가 중 중단된 실행은 `cells.partial.csv`로 구별한다.

## 평가 GUI의 객체지향 설계

평가 GUI의 `EvaluationSession`은 실행 계획 사본과 작업 스레드를 소유하고, 단일·다중 DLL 평가에 시작·중지·결과 조회 인터페이스를 제공한다. `ReportData`는 지표를 한 번 집계한다. `HtmlReportWriter`와 `RtfReportWriter`는 같은 `ReportWriter` 인터페이스로 각 문서를 작성한다. 소스 패키지의 `app/evaluation_session.h`와 `app/report_data.h`에서 두 인터페이스를 확인할 수 있다.

## 전체 데이터셋 검증

DB마다 101–110 손가락의 8개 촬영본을 사용한다. 원본 및 각 양측 노이즈 조건에서 본인 280쌍, 타인 2,880쌍을 비교한다. 노이즈는 가우시안 σ=5·20·40, 흑백 점, 스페클, 촬영본별 혼합이다. C++ 평가기가 공식 시드 10501·10513·10529·10531·10559로 원본에서 필요한 변형을 재생성한다. 연구 작업공간의 기존 TIFF가 있으면 재사용한다. 두 경로 모두 입력 해시를 확인한다. 확정 DLL에서 등록과 인증은 같은 추출 함수를 호출한다. 원본 전체와 각 노이즈 셀의 첫 촬영본에서 두 API의 바이트 일치를 검사하고, 나머지는 두 API를 번갈아 호출한다. 다른 바이너리는 각 고유 입력에서 양쪽 API를 검사한다. 혼합 조건에서 같은 시드로 이미 추출한 입력은 TIFF 해시가 일치하면 메모리의 템플릿을 재사용한다. 모든 촬영본 쌍은 KISA_Compare로 직접 채점한다.

| 전체 10-ID · EER (%) | 원본 | 가우시안 σ=5 | σ=20 | σ=40 | 흑백 점 | 스페클 | 혼합 | 양측 노이즈 평균 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| FVC2000 DB3_B | 0.8259 | 0.9137 | 1.7356 | 0.8433 | 1.1746 | 1.0903 | 2.1166 | 1.3123 |
| FVC2002 DB2_B (저장소 표기) | 0.3348 | 0.5382 | 2.1329 | 7.1632 | 0.4816 | 1.4380 | 3.9955 | 2.6249 |
| FVC2004 DB1_B | 1.4087 | 1.6964 | 2.0417 | 3.0486 | 2.1617 | 2.7946 | 2.7034 | 2.4077 |
| **세 DB 동일 가중 평균** | **0.8565** | **1.0494** | **1.9701** | **3.6850** | **1.2727** | **1.7743** | **2.9385** | **2.1150** |

원본 240장은 공통 백본의 미세조정에 쓰였고 센서별 보정에 사용한 손가락도 평가에 포함된다. 위 수치는 저장소에 들어 있는 세 DB 전체에서 재현한 성능이다.

센서별 보정, FVC2002의 조건부 방향성 필터, FVC2004의 흑백 점 복원과 좌우 반전 정합을 차례로 적용했다. 최종 변경은 FVC2002 보정기의 고정 학습률 0.0015, 60스텝이다. 마지막 FVC2004 후보는 개발 시드에서 고정 임계값 0.855의 오거부가 333건에서 352건으로 늘어 제외했다.

등록·인증 템플릿, 93개 셀의 293,880개 점수와 지표를 동결된 배포 기록과 대조한다. 합격한 셀은 점수 차이 0건이다. 한 쌍이라도 달라지면 실패로 종료한다. 확정 배포 DLL의 SHA-256은 `979ea897c96dfde6bfd03dad1d1189c7dc4bdb2d08b04f179d337d56164467e5`다.

연구 작업공간에서는 검증 명령 뒤에 기존 템플릿 디렉터리를 추가할 수 있다. 이 모드는 확정 배포 DLL·런타임에만 허용하며, 원본 전체와 각 노이즈 셀의 첫 촬영본을 다시 추출한다. 캐시를 읽을 때도 셀의 템플릿 해시를 검사한 뒤 모든 쌍을 직접 채점한다.

## DeepPrint 최초 빌드 준비

저장소 루트의 x64 Developer PowerShell에서 실행합니다. 체크포인트를 읽어 ONNX를 생성하는 프로그램은 C++17 실행 파일 `export_deepprint`입니다. 아래 명령은 새 클론 기준입니다.

```powershell
New-Item -ItemType Directory -Force build/dependencies,experiments/dependencies,models/release | Out-Null
curl.exe -fL 'https://drive.usercontent.google.com/download?id=1R9v73hFBuy0iihz7v8eDlBcGrMDmQ9TH&export=download&confirm=t' -o experiments/dependencies/best_model.pyt
curl.exe -fL 'https://api.nuget.org/v3-flatcontainer/microsoft.ml.onnxruntime/1.20.1/microsoft.ml.onnxruntime.1.20.1.nupkg' -o build/dependencies/onnxruntime.zip
Expand-Archive build/dependencies/onnxruntime.zip -DestinationPath build/dependencies/onnxruntime
cmake -S . -B experiments/tools-build -G Ninja -DCMAKE_BUILD_TYPE=Release -DFINGERPRINT_BUILD_RESEARCH=ON -DFINGERPRINT_BUILD_GUI=OFF
cmake --build experiments/tools-build --target export_deepprint deepprint_research
.\experiments\tools-build\export_deepprint.exe experiments/dependencies/best_model.pyt tools/deepprint/architecture models/release/deepprint_texminu_512.onnx
```

기존 사전학습 ONNX가 있으면 SHA-256이 `a2b34f4d8c588288fb4b6579ca35db18b988cea88b26372d7e60bef11f817ffb`인지 확인해 재사용할 수 있습니다. 발표 프리셋은 이 파일과 Git에 포함된 2.50 MiB의 투영층 파라미터로 `ft-ordinary-gate`를 복원합니다. MSYS2에서는 위의 Ninja 대신 DLL 빌드 예시의 MinGW 생성기·컴파일러를 사용합니다.

변환기는 공개 체크포인트의 SHA-256을 검사하고, 저장소에 포함된 고정 추론 그래프에 학습 텐서 394개를 채웁니다. 합성곱과 추론용 BatchNorm을 결합하고 질감·특징점 출력을 연결합니다. 그래프 파일에는 연산 구조와 고정 필터가 들어 있습니다. CTest는 FVC 원본을 직접 읽어 기존 독립 기준 벡터와 대조합니다. 소수점 연산 순서에 따라 ONNX 파일 해시가 달라질 수 있습니다. [변환기](https://github.com/hajaemingood/Fingerprint_Recognition/blob/main/tools/deepprint/export_model.cpp) · [그래프와 파라미터 배치](https://github.com/hajaemingood/Fingerprint_Recognition/tree/main/tools/deepprint/architecture/) · [기준 벡터](https://github.com/hajaemingood/Fingerprint_Recognition/tree/main/tests/fixtures/deepprint/) · [flx 소스 및 라이선스](https://github.com/tim-rohwedder/fixed-length-fingerprint-extractors/tree/7accfca1f33b9b42bfd220e43cd5bc13b4a7fa13) · [공개 체크포인트](https://drive.google.com/file/d/1R9v73hFBuy0iihz7v8eDlBcGrMDmQ9TH/view)

## Visual Studio에서 빌드

Visual Studio 2022 또는 2026에서 **C++를 사용한 데스크톱 개발** 및 CMake 도구를 설치한다. 저장소 루트의 x64 Developer PowerShell에서 CMake 3.21 이상과 Ninja로 실행한다. `deepprint-release`는 DLL·GUI·평가기·테스트를 함께 빌드한다.

```powershell
cmake --preset deepprint-release
cmake --build --preset deepprint-release
ctest --preset deepprint-release
cmake --install build/deepprint-release --prefix build/local-demo
```

| 다른 빌드 구성 | 구성 프리셋 | 빌드 프리셋 |
| --- | --- | --- |
| 현재 소스의 GUI만 빌드 (MSVC) | `ui-release` 또는 `ui-debug` | 구성과 같은 이름 |
| 현재 소스의 GUI만 빌드 (MSYS2) | `ui-release-mingw` | `ui-release-mingw` |
| VS 2022 전용 GUI | `vs2022-ui-only` | `vs2022-ui-release` |
| VS 2022 전용 DLL + GUI | `vs2022-x64` | `vs2022-debug` 또는 `vs2022-release` |

각 구성은 `cmake --preset <구성 프리셋>`과 `cmake --build --preset <빌드 프리셋>` 순서로 실행한다. Visual Studio에서 GUI를 디버깅할 때는 저장소를 **로컬 폴더 열기**로 열고 시작 항목에서 `fingerprint_compare.exe`를 선택한다. x86 컴파일러가 선택된 경우 x64 개발자 셸을 열고 CMake 캐시를 다시 구성한다. 외부 x64 평가기에는 `IndustryAlgorithm.dll`과 `onnxruntime.dll`을 함께 전달한다.

## 테스트와 제출본 생성

MinGW 빌드는 `ctest --test-dir build/course-release --output-on-failure`로 테스트를 다시 실행할 수 있다. `noise_and_metrics`는 증강 및 지표를, `deepprint_reference`는 모델 출력을 독립 기준 벡터와 대조한다. `gui_evaluation_session`은 순차·병렬 실행과 오류·중지 후 결과를 검사한다. VS Code에서 기본 빌드 작업(Ctrl+Shift+B)은 빌드·테스트 후 `build/local-demo`에 설치하며, F5는 해당 GUI를 실행한다.

연구 저장소에서 모델과 SDK를 준비한 뒤 다음 명령으로 수업 제출용 소스 패키지를 생성한다. `build/course-submission`은 새 출력 폴더여야 한다. 결과에는 C++ 소스·모델·계수·원본 240장·검증 자료와 이 안내문이 포함된다.

```cmd
cmake -P cmake\ExportCourse.cmake
```
