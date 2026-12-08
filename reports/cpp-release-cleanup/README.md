# C++ 수업 제출본 정리

기준은 전체 10-ID에서 검증한 배포 DLL `9294c8d4e4217ed4a611a549878337010e4e34a997cf6770d004641abf41274e`다. 정식 소스와 제출본은 [C++ 빌드·평가 안내](../../docs/course.md)에 정리했다.

과거 실험과 시연에서 생성된 파일 12,231개, 논리 크기 838,237,629바이트(799.41 MiB)를 정리했다. 가장 큰 항목은 탈락 NL-means의 CMake 객체와 템플릿 캐시, 이전 가우시안·스페클 빌드였다. 이 수치는 폐기한 과거 산출물의 크기다. 복구 패치 558,431바이트와 새 빌드·제출본 용량은 별도다. [삭제 명세](removal.csv) · [복구 검증 해시](outcome.json)

확정 배포본, 승인·복구 DLL, 모델·계수, 원본 240장, 기존 입력과 쌍별 점수는 보존했다. 마지막 NL-means 실험은 보고서의 DLL 링크와 검증 명령이 계속 작동하도록 DLL·런타임을 원래 위치에 보관했다. MCC의 입력·비교 CSV와 소스를 보존했고, 진단 실행 파일은 해당 실험의 컴파일 명령으로 복구할 수 있다. 연구 Python과 과거 실험 자료는 원래 연구 경로에 보관하고 제출용 소스 목록에서 제외했다. 기존 시연 보고서 중 PDF 예시를 포함한 `reports/test3.html`을 남겼다.

## C++ 제출본 검증

제출용 소스 334개 파일(모델·원본·SDK 포함, 322.25 MiB)을 별도 경로에서 빌드했다. Python이 없는 PATH에서 CTest 두 개가 통과했고, 제출본과 저장소 루트에서 빌드한 DLL 모두 기존 배포 DLL과 SHA-256이 일치했다. 로컬 GUI의 주 창 구동도 확인했다. [빌드·패키지 검증 기록](build-verification.json)

제출본에 동봉한 240장으로 노이즈를 다시 생성하고 템플릿을 추출했다. 외부 캐시 사용은 0건이었다. 촬영본 입력 7,440건 중 6,255건을 직접 추출했고 혼합 조건의 1,185건은 같은 시드에서 이미 추출한 입력과 SHA-256이 같아 그 템플릿을 재사용했다. 세 DB 전체 93셀·293,880쌍의 점수 차이와 추출·비교 실패는 모두 0건이었다. 원본 EER은 0.9739%, 양측 노이즈 평균은 2.2635%다. 기존 템플릿을 사용하는 별도 실행에서는 새 빌드와의 혼용도 양방향 18,960쌍에서 검증했다. [원본 재생성 결과](../cpp-release-rebuilt-inputs/summary.csv) · [조건별 지표와 추출 건수](../cpp-release-rebuilt-inputs/cells.csv) · [기존 템플릿 호환성](../cpp-release-verification/README.md)

## 가우시안·스페클 실험 DLL 복원

저장소 루트에서 빈 복원 폴더에 기준 DLL을 복사한 뒤 Git 바이너리 패치를 적용한다. 같은 절차로 원래 DLL의 SHA-256과 일치함을 확인하고 과거 빌드 폴더를 정리했다. 런타임은 배포본과 같은 파일이다.

```cmd
mkdir build\restored-gaussian-speckle
copy /b dist\IndustryAlgorithm.dll build\restored-gaussian-speckle\IndustryAlgorithm.dll
git apply --binary --directory=build/restored-gaussian-speckle reports/cpp-release-cleanup/gaussian-speckle.patch
copy /b dist\onnxruntime.dll build\restored-gaussian-speckle\onnxruntime.dll
certutil -hashfile build\restored-gaussian-speckle\IndustryAlgorithm.dll SHA256
```

복원 DLL의 SHA-256은 `162482ecef17747235baad8e4d768289b5af713732d14f4ef36716dd83e06f43`이다.
