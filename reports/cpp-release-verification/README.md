# C++ 리팩토링과 기존 템플릿 호환성 검증

정식 C++ 소스로 빌드한 DLL을 세 DB 전체 10-ID에서 동결된 배포본과 대조했다. 각 조건에서 본인 280쌍과 타인 2,880쌍을 비교했다. 전체 93셀, 293,880쌍의 정수 KISA 점수가 같았고 추출·비교 실패는 0건이었다. 고정 임계값과 셀별 EER 임계값도 기존 기록과 일치했다. [DB별 EER](summary.csv) · [셀별 지표와 추출 경로](cells.csv) · [DLL·런타임 해시](package.csv)

별도로 원본 240장의 기존 템플릿과 새 C++ 빌드가 추출한 템플릿을 대조했다. 기존 등록과 새 인증 9,480쌍, 새 등록과 기존 인증 9,480쌍 모두 기존 점수와 일치했다. 전체 평가의 촬영본 입력 7,440건 가운데 330건은 등록·인증 API 양쪽에서 새로 추출했고, 5,925건은 기존 파일에서 템플릿을 읽었으며, 혼합 조건의 1,185건은 같은 시드에서 이미 검증한 바이트를 사용했다. [동결된 입력·템플릿·점수 해시](../../tests/fixtures/full-fvc/reference.csv)

연구 작업공간의 Windows 명령 프롬프트에서 다음과 같이 재현한다. 결과를 기록할 새 폴더를 지정한다. 원본만 들어 있는 수업 제출본에서는 마지막 두 캐시 경로를 생략한다. [수업 제출본 사용법](../../docs/course.md)

```cmd
set "REFLECT_CACHE=build\fvc2004-reflection-typicality\templates\9294c8d4e4217ed4a611a549878337010e4e34a997cf6770d004641abf41274e"
set "SENSOR_CACHE=build\fvc2004-repair-crosscheck-study\templates\218d79d654db8e3821f878c19c9868793af854d6334bdfd4ee6cac35c4c04ccd"
build\local-demo\verify_fvc.exe build\local-demo\IndustryAlgorithm.dll build\full-fvc-cached-results "%REFLECT_CACHE%" "%SENSOR_CACHE%"
```
