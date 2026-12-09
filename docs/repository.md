# C++ 코드 구조와 FVC 데이터

현재 저장소 소스의 역할과 진입점을 정리했습니다. Windows 설치본의 실행 절차는 [배포 GUI 안내](evaluation.md)에서 확인할 수 있습니다.

## 프로젝트 목표

| 사용 목적 | 빌드 또는 실행 경로 |
| --- | --- |
| Windows 성능 평가 | `fingerprint_compare.exe`에서 DLL, FVC DB, 비교 규칙을 선택하고 HTML 또는 RTF 보고서 저장 |
| DeepPrint DLL 빌드 | `FINGERPRINT_DEEPPRINT=ON`으로 `IndustryAlgorithm.dll`과 런타임 파일 생성 |
| 노이즈·회전·밝기 강건성 평가 | `augment_fvc.exe`로 증강 영상을 만들고 `evaluate_noise.exe`로 같은 쌍을 일괄 비교 |

KISA 인터페이스는 [include/kisa_api.h](../include/kisa_api.h)에 정의되어 있습니다.

| 함수 | 역할 |
| --- | --- |
| `KISA_Enroll` | 등록 영상 한 장에서 특징량을 추출해 등록 템플릿을 생성합니다. |
| `KISA_Attempt` | 비교 영상 한 장에서 특징량을 추출해 비교 템플릿을 생성합니다. |
| `KISA_Compare` | 두 템플릿을 비교해 0~1 범위의 정합 점수를 반환합니다. |

DLL은 좌상단부터 연속으로 저장된 8비트 회색조 픽셀 배열을 받습니다. 호출자는 등록·비교용 템플릿 버퍼를 각각 1,000,000바이트, 오류 메시지 버퍼를 256바이트로 할당하고, 추출 함수가 돌려준 실제 길이만큼 템플릿을 저장합니다. 현 배포본에서 FVC2000·2002의 템플릿은 2,056바이트입니다. FVC2004는 양 방향 특징과 필요할 때 복원 특징까지 저장하므로 실측 크기는 원본에서 4,136바이트, 양측 σ=40 표본에서 8,248바이트였습니다(중앙값). [템플릿 크기 측정](../log/fvc2004-reflection-typicality/benchmark.csv)

## 평가 GUI의 객체지향 설계

| 설계 원리 | 코드에서 확인할 동작 |
| --- | --- |
| 캡슐화와 객체 수명 | `EvaluationSession`은 실행할 비교 목록의 사본, 스레드, 중지 요청과 결과를 관리합니다. GUI는 `start`, `requestStop`, `snapshot`으로 실행을 제어합니다. 각 결과는 원래 쌍의 행에 기록되고 세션이 소멸할 때 작업 스레드도 종료됩니다. 단일 DLL 평가와 여러 DLL의 순차 평가가 이 클래스를 공유합니다. [평가 세션](../app/evaluation_session.cpp) |
| 추상 인터페이스와 다형성 | `ReportData`가 해당 실행의 통계, 지표, 오류 쌍과 선택한 항목을 구성합니다. 저장할 확장자에 따라 `ReportWriter::write`가 HTML 또는 RTF 구현을 호출합니다. 두 형식은 같은 점수와 지표를 읽고, 표·그래프 배치는 각 작성기가 담당합니다. [공통 형식과 인터페이스](../app/report_data.h) · [HTML](../app/html_report_writer.cpp) · [RTF](../app/rtf_report_writer.cpp) |

CTest의 `gui_evaluation_session`은 실제 DLL로 순차·병렬 점수와 행 순서, 중지 후 재실행, 중복 시작과 DLL 오류 처리를 확인합니다. [회귀 테스트](../tests/test_evaluation_session.cpp)

## 파일 구조

```text
Advanced_OOP/
├── README.md
├── CMakeLists.txt                    # DLL, 평가 앱, 일괄 평가 도구, 테스트
├── CMakePresets.json                 # Visual Studio·MinGW 빌드 프리셋
├── .gitignore                        # 로컬 빌드 및 실험 산출물 제외
├── .vscode/
│   ├── tasks.json                    # VS Code 빌드 작업
│   └── launch.json                   # 평가 앱 디버그 실행
├── docs/                            # 설치·GUI, 소스 빌드, 실험 기록과 구조 안내
├── packaging/windows/               # 설치 프로그램 설정, 제작 스크립트와 샘플 비교 목록
├── include/
│   ├── kisa_api.h                    # KISA 공개 함수와 버퍼 규약
│   └── image_format.h                # iType별 입력 영상 크기
├── src/
│   ├── README.md                     # 알고리즘, 호출 관계, 학습 및 검증 결과
│   ├── api/kisa_api.cpp              # DLL 진입점과 오류 처리
│   ├── feature/
│   │   ├── feature_extractor.h       # 특징 추출 인터페이스
│   │   ├── deepprint_extractor.cpp    # ONNX Runtime CPU 추론
│   │   ├── deepprint_preprocessing.{h,cpp}
│   │   ├── fingerprint_features.h    # 512차원 특징 자료형
│   │   ├── fvc2004_template.h        # 원본·복원·좌우 반전 템플릿 읽기·쓰기
│   │   └── template_manager.{h,cpp}   # 템플릿 직렬화·복원
│   ├── experiments/fvc_augmentation.json # 알고리즘 실험의 증강 조건
│   └── matching/
│       ├── fingerprint_matcher.{h,cpp} # 분기별 코사인 점수와 가중합
│       └── sensor_matcher.{h,cpp}      # 센서별 보정 계수와 분기 비율 적용
├── app/
│   ├── main.cpp                      # Windows GUI 진입점
│   ├── comparison_window.{h,cpp}     # Win32 화면, 평가 조작과 결과 표시
│   ├── evaluation_session.{h,cpp}    # 평가 수명, 중지·진행 상태와 결과 회수
│   ├── report_data.h                 # 공통 보고서 데이터와 ReportWriter 인터페이스
│   ├── evaluation_report.cpp         # 지표와 문서 항목 구성, 파일 저장
│   ├── html_report_writer.cpp        # HTML 문서 출력
│   ├── rtf_report_writer.cpp         # RTF 문서 출력
│   ├── report_charts.cpp             # 문서 내 그래프와 별도 PDF
│   └── fingerprint_image.{h,cpp}     # TIFF 읽기, DLL 로드, 비교 목록·지표 계산
├── tools/
│   ├── deepprint/                   # C++ ONNX 변환기, 전처리·미세조정·검증 도구
│   ├── fvc/
│   │   ├── fvc_dataset.{h,cpp}       # FVC 파일 목록과 증강 매니페스트
│   │   └── tiff_image.{h,cpp}        # TIFF 입출력
│   ├── noise/
│   │   ├── main.cpp                  # augment_fvc 실행 진입점
│   │   ├── gaussian_noise.{h,cpp}
│   │   └── image_transform.{h,cpp}   # 노이즈, 회전, 밝기, 반전 클래스
│   └── evaluation/
│       ├── kisa_library.h            # 공용 DLL 로더
│       ├── full_fvc.cpp              # 전체 10-ID, 93셀의 배포 점수 검증
│       ├── verification_metrics.{h,cpp}
│       ├── noise_evaluation.cpp      # evaluate_noise 실행 진입점
│       └── weight_tuning.cpp         # 저장 템플릿 기반 정합 가중치 실험
├── tests/
│   ├── fixtures/deepprint/           # 전처리 및 추론 결과를 대조하는 독립 기준 벡터
│   ├── test_evaluation_session.cpp   # 평가 세션 순서, 중지·재실행, 오류 처리
│   ├── test_research.cpp             # 연구 지표와 ONNX 직렬화 테스트
│   ├── evaluation_fixture.cpp        # upstream 워커 UI용 (이 브랜치에서는 빌드하지 않음)
│   ├── test_evaluation.cpp           # upstream 워커 UI용 (이 브랜치에서는 빌드하지 않음)
│   ├── test_deepprint.cpp            # DeepPrint 기준 벡터 비교
│   └── test_noise.cpp                # 증강 변환과 지표 계산 검증
├── data/fvc/                         # 원본 FVC TIFF 240장
│   ├── FVC2000_DB3_B/                # iType 1
│   ├── FVC2002_DB2_B/                # iType 2
│   └── FVC2004_DB1_B/                # iType 3
├── reference/                        # 과제 설명서, KISA 안내서, 논문, 원본 ZIP
├── reports/
│   ├── fingerprint-report-20261126-153655.html-graphs/ # 이전 GUI 보고서의 그래프
│   └── assets/                       # 이전 강건성 실험의 SVG 그래프
├── archive/
│   ├── archive-log.csv               # 원래 경로, 보관 경로, DLL 해시와 결과 위치
│   └── histogram/
│       ├── builds/                   # 구형 Release·noise-baseline 빌드 (Git 제외)
│       └── runs/                     # 과거 히스토그램 평가 기록
├── log/                              # 가중치 실험 설정, 데이터 분할, 결과
├── dist/                             # 실행·배포용 GUI와 DLL 두 개
├── models/release/                   # 발표 DLL을 재빌드하는 ONNX
├── experiments/                      # 연구 빌드, 모델, 학습·평가 결과
└── build/                            # course-release/ 빌드, local-demo/ 실행본, course-submission/ 제출본
```

## 팀별 작업 범위

| 경로 | 담당 범위 |
| --- | --- |
| `app/` | Windows 평가 앱. 시험 조건 입력, DLL 호출, 비교 목록·보고서 출력 |
| `src/` | 알고리즘 DLL 팀. 특징 추출, 템플릿 저장·복원, 매칭, KISA 함수 구현 |
| `include/` | 공동 인터페이스. KISA 함수 선언, 버퍼 규약, `iType`별 영상 크기 |
| `data/fvc/`, `tests/` | 공유 평가 데이터와 DLL 연동 테스트 |
| `tools/` | DeepPrint 모델 변환, TIFF 노이즈 생성, KISA DLL 일괄 평가 |
| `reports/` | 이전 평가 HTML과 실험 SVG 그래프 |

평가 앱의 작업 프로세스는 선택한 x64 DLL을 임시 폴더에 복사한 뒤 동적으로 불러옵니다. 명령줄 평가기는 실행 인자로 받은 DLL을 사용합니다. 두 평가기는 공개 KISA 함수로 템플릿을 만들고 비교합니다. 평가 팀은 `FINGERPRINT_DEEPPRINT=OFF`(`ui-release` 프리셋)로 앱을 독립적으로 빌드할 수 있습니다.

## 구형 빌드와 평가 기록

발표 패키지는 `dist/`, 기본 MinGW 빌드는 `build/course-release/`를 사용합니다. 기본 빌드가 사용하는 로컬 도구와 SDK는 `build/dependencies/cmake/`와 `build/dependencies/onnxruntime/`에 있습니다. 선택한 연구 도구는 `experiments/tools-build/`에서 별도로 빌드합니다. 이전 실험의 모델, 비교 조건 및 결과는 [실험 기록](../log/)에서 확인할 수 있습니다.

구형 히스토그램 DLL과 평가 기록의 위치·해시는 보관 로그에 기록되어 있습니다. [보관 로그](../archive/archive-log.csv)

## FVC 데이터

`data/fvc/`에는 DB별 손가락 10개를 각각 8번 촬영한 원본 TIFF가 총 **240장** 있습니다. 배포 DLL의 성능표에는 원본과 양측 6종 노이즈 결과가 들어갑니다. 별도 강건성 실험은 이 240장에 노이즈·회전·밝기 변형을 각각 적용해 **증강본 2,880장**을 생성합니다. [배포 EER](../README.md#최종-배포-dll의-전체-10-id-eer) · [별도 강건성 평가 조건](experiments.md#회전밝기를-포함한-강건성-평가)

| 폴더 | `iType` | 영상 크기 | 파일 수 |
| --- | --- | --- | --- |
| [FVC2000_DB3_B](../data/fvc/FVC2000_DB3_B/) | 1 | 448 × 478 | 80 |
| [FVC2002_DB2_B](../data/fvc/FVC2002_DB2_B/) | 2 | 300 × 300 | 80 |
| [FVC2004_DB1_B](../data/fvc/FVC2004_DB1_B/) | 3 | 640 × 480 | 80 |

파일명 `101_2.tif`에서 `101`은 손가락 번호, `2`는 해당 손가락의 촬영 번호입니다. 손가락 번호는 같은 DB 안에서 비교합니다.

DLL의 `iType` 매핑은 FVC용 1·2·3과 KISA 안내서의 센서용 5·7·8·9를 포함합니다. 평가 앱과 일괄 평가 도구는 위 세 FVC 크기를 읽습니다. [입력 규격](../include/image_format.h)

저장소의 `FVC2002_DB2_B/` 폴더에 있는 80장은 동봉된 `FVC2002_DB3_B.zip`의 TIFF와 바이트 단위로 일치합니다. 일괄 평가 CSV에는 저장소의 실제 폴더명이 기록됩니다.
