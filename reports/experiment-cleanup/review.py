from inventory import *
from plan import candidate,rel

def main():
    registry=read(out/'candidate-register.csv')
    manifest=read(out/'cleanup-manifest.csv')
    by_tag={r['candidate']:r for r in registry}
    for tag,r in by_tag.items():
        source=(root/'log'/candidate(tag)[3]).resolve()
        assert source.is_file()
        r['score_evidence']=rel(source)
    for r in manifest:
        if r['group']=='candidate-dll':
            tag=Path(r['path']).parent.name
            r['evidence']=by_tag[tag]['score_evidence']+' | '+by_tag[tag]['delta']
    put(out/'candidate-register.csv',registry)
    put(out/'cleanup-manifest.csv',manifest)
    lines=['# 과거 후보 38개의 결과와 재현 근거','',
           '명령은 저장소 루트에서 실행한다. 아래 드라이버는 과거 실험의 입력·선택 파일을 사용한다. 정확한 바이너리 복원이 필요하면 각 후보의 delta와 공통 ONNX를 사용한다. OUT은 새로 준비한 출력 폴더다. 런타임은 dist/onnxruntime.dll에서 복사한다.','',
           '개별 빌드 시점의 미커밋 소스 패치는 미확인이다. 각 후보의 복원 패치는 전체 DLL의 SHA-256으로 검증했다. [소스와 패치 기준](README.md) · [설정·해시 CSV](candidate-register.csv)','']
    for r in registry:
        lines+=['## '+r['candidate'],'',r['settings']+'. '+r['decision']+'.','',
                f"- 결과와 당시 판단. [점수 CSV](../../{r['score_evidence']}) · [판단 기록](../../{r['decision_evidence']})",
                f"- 드라이버 커밋 `{r['driver_commit']}`. 기록된 과거 체크아웃 `{r['historical_checkout']}`.",
                f"- 모델 SHA-256 `{r['model_sha256']}`. DLL SHA-256 `{r['dll_sha256']}`. 런타임 SHA-256 `{r['runtime_sha256']}`.",
                f"- 드라이버 또는 평가 명령 `{r['recipe']}`.",
                f"- 바이트 단위 복원 명령 `{r['restore']}`.",""]
    (out/'candidates.md').write_text('\n'.join(lines),encoding='utf-8')
    assets=[root/'tools/noisy_kisa/capture.cpp',root/'tools/noisy_kisa/id_noise.h',k/'research/noisy_capture.exe',k/'research/onnxruntime.dll',
            root/'log/noisy-kisa/originals.csv',root/'log/weight-tuning-20261124-164133/dll-verification/split.csv',root/'tools/noisy_kisa/build-candidate.ps1',
            root/'build/fvc-noise-candidate/CMakeCache.txt',root/'build/fvc-goal-roi/CMakeCache.txt',
            *[k/f'manifest-{s}.csv' for s in (13523,13537,13553,13567)]]
    put(out/'reproduction-inputs-before.csv',(dict(path=rel(p),sha256=sha(p)) for p in assets))

if __name__=='__main__':main()
