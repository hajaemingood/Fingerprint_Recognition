# FVC2004 좌우 반전 결합 DLL 배포와 EER

저장소의 원본 240장(DB마다 손가락 10개 × 촬영 8장)과 그 증강본으로 평가했다. 세 DB의 동일 가중 평균 EER은 원본 **0.9739%**, 양측 노이즈 **2.2635%**다. 직전 배포본보다 각각 0.0579%p, 0.0810%p 낮다. 목표선인 0.5%와 1.5%까지 각각 0.4739%p, 0.7635%p가 남았다. [배포 DLL](../../dist/IndustryAlgorithm.dll) · [전체 데이터 버전별 집계](summary.csv)

| 전체 데이터 | 원본 EER | 양측 노이즈 6조건 평균 EER |
| --- | ---: | ---: |
| FVC2000 DB3_B | 0.8259% | 1.3123% |
| FVC2002 DB2_B (저장소 표기) | 0.6870% | 3.0705% |
| FVC2004 DB1_B | 1.4087% | 2.4077% |
| 세 DB 동일 가중 평균 | **0.9739%** | **2.2635%** |

FVC2004 전체에서 원본 EER은 1.5823%에서 1.4087%로, 양측 노이즈 평균은 2.6506%에서 2.4077%로 낮아졌다. 현 배포본에서 EER이 가장 높은 두 조건은 가우시안 σ=40(3.0486%)과 스페클(2.7946%)이다. FVC2000과 FVC2002의 전체 195,920개 비교에서는 직전 배포 점수와 차이가 0건이었다. [조건·시드별 지표](cells.csv) · [DLL 간 점수 대조](pair-verification.csv)

FVC2004 전체 97,960회 비교의 고정 운영점 855점에서 오수락은 684건에서 724건으로 증가하고, 오거부는 936건에서 824건으로 감소했다. 오수락 순증가 40건 중 37건은 109–110 쌍에서 발생했다. 시드와 조건에 걸쳐 같은 촬영본 쌍이 반복된다. [손가락·조건별 오류 변화](../fvc2004-reflection-typicality/full-errors.csv)

## 배포 검증

Windows가 실제로 로드한 DLL과 ONNX Runtime 경로를 확인했다. 설치된 DLL의 SHA-256은 `9294c8d4e4217ed4a611a549878337010e4e34a997cf6770d004641abf41274e`다. 직전 버전 `218d79d654db8e3821f878c19c9868793af854d6334bdfd4ee6cac35c4c04ccd`와 그 런타임은 기존 보관 패키지에서 해시를 검증했다. [패키지별 SHA-256](package.csv) · [복구 DLL](../../build/fvc2004-repair-crosscheck-final/IndustryAlgorithm.dll) · [런타임](../../dist/onnxruntime.dll)

FVC2004 원본 80장을 설치된 DLL의 `KISA_Enroll`로 다시 등록했다. 새 템플릿은 승인 후보로 생성해 보관한 파일과 바이트 단위로 일치한다. 세 DB의 원본·흑백 점·양측 σ=40 대표 촬영본에서 등록·인증 API도 대조했다. 다른 입력은 해시를 확인한 템플릿을 재사용했다. 설치된 DLL의 `KISA_Compare`로 각 DB·조건·시드의 전체 3,160쌍(본인 280쌍·타인 2,880쌍)을 직접 채점했다. 세 DB의 93개 셀에서 총 293,880회 비교했고 승인 후보 대비 쌍별 점수와 셀별 지표의 차이는 0건이었다. 직전 배포 점수는 보관된 쌍별 CSV에서 재사용했다. [등록 템플릿 목록](fvc2004-enrollments.csv) · [직접 호출한 API](fresh-api.csv) · [쌍별 대조 근거](../fvc2004-reflection-typicality/final-archives.csv)

EER은 DB·조건·시드별로 먼저 계산하고 노이즈 시드, 6개 조건, 3개 DB 순으로 동일 가중 평균했다. 운영 임계값은 DB 순서대로 833·743·855점이다. 전체 평가에는 반전 보정값을 정하거나 센서 계수를 학습할 때 사용한 손가락이 포함된다. 공통 백본의 미세조정에는 세 DB의 원본 240장이 쓰였다. 결과의 적용 범위는 이 세 DB다. [학습 및 검증 조건](../fvc2004-reflection-typicality/README.md)

기존 FVC2004 등록도 현 DLL로 비교할 수 있다. 반전 결합 효과는 등록과 인증에 모두 새 템플릿을 쓸 때 얻는다. 직전 DLL은 새 FVC2004 템플릿을 읽을 수 없으므로 복구에는 구 템플릿이나 원본 영상이 필요하다. 실험 당시 원본 추출 중앙값은 장당 251ms에서 517ms로 늘었다. 현재 배포본을 GUI로 실행하려면 `dist\fingerprint_compare.exe`를 직접 연다. [기존 템플릿 호환성](../fvc2004-reflection-typicality/final-compatibility.csv) · [처리시간](../fvc2004-reflection-typicality/benchmark.csv)

저장소 루트의 Windows 명령 프롬프트에서 배포 검증을 재현한다.

```bat
python -B -u log\fvc2004-reflection-deployment\verify.py
```
