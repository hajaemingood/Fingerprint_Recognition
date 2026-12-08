"""Verify the frozen decision, summarize the two experiments and retain their receipts."""
import json
from statistics import mean

from dist_screen import audit_gz
from restore_ridges import (BUILD, CODE, DIST, EXE, HEADER, HISTORY, LIB, LOCK, MODEL, NOISE,
                            OUT, PROTOCOL, ROOT, WORK, banks, read, save, sha)


def archive_link_inputs():
    receipt=OUT/'build-intermediates.csv'
    previous={r['path']:r for r in read(receipt)} if receipt.is_file() else {}
    base=BUILD/'CMakeFiles/IndustryAlgorithm.dir'
    files=[base/'deepprint_model.rc.obj',base/'objects.a']
    for p in files:
        assert p.absolute()==p.resolve() and WORK.resolve() in p.resolve().parents
        if p.is_file():
            key=str(p.relative_to(ROOT))
            previous[key]=dict(path=key,bytes=p.stat().st_size,sha256=sha(p),regenerate='restore_ridges.py')
    assert len(previous)==len(files)
    save(receipt,previous.values())
    for p in files:
        if p.exists():
            assert sha(p)==previous[str(p.relative_to(ROOT))]['sha256']
            p.unlink()


def verify():
    for p in (DIST,DIST.with_name('onnxruntime.dll'),MODEL,HEADER):
        expected={DIST:'dll',DIST.with_name('onnxruntime.dll'):'runtime',MODEL:'model',HEADER:'coefficients'}[p]
        assert sha(p)==LOCK[expected]
    build_info=json.loads((OUT/'build.json').read_text())
    assert sha(LIB)==build_info['dll'] and build_info['protocol']==sha(PROTOCOL)
    archive=read(OUT/'archive.csv')[0]
    assert archive=={k:str(v) for k,v in audit_gz(OUT/archive['path'],int(archive['rows'])).items()}
    data=read(OUT/'template-and-zero-parity.csv')
    active=read(OUT/'unaffected-active.csv')
    assert sum(int(r['pairs']) for r in active)==20280 and all(int(r['differences'])==0 for r in active)
    assert sum(int(r['pairs']) for r in data)==30420
    assert all(r['template_differences']=='0' for r in data if r['study_bank'])
    cross=sum(int(r['comparisons']) for r in read(OUT/'cross-sensor.csv'))
    assert cross==9360
    return cross


def historical():
    import projection_noise_report as old
    old.OUT=OUT
    return old.historical()


def diagnostics():
    detail=read(OUT/'pooled.csv')
    change=read(OUT/'error-changes.csv')
    mse=read(OUT/'reconstruction.csv')
    groups=[]
    for mode in ['clean',*NOISE]:
        for arm in ('dist','restore','ridges'):
            sub=[r for r in detail if (r['arm'],r['mode'],r['direction'])==(arm,mode,'both')]
            events=[r for r in change if (r['arm'],r['mode'],r['direction'])==(arm,mode,'both')]
            groups.append(dict(mode=mode,arm=arm,eer=mean(float(r['eer_pct']) for r in sub),
                **{k:sum(int(r[k]) for r in sub) for k in ('fa','fr')},
                **{k:sum(int(r[k]) for r in events) for k in ('new_fa','new_fr','recovered_fa','recovered_fr')}))
    save(OUT/'condition-summary.csv',groups)
    def err(key):return mean(float(r[key]) for r in mse if r['mode']!='clean')
    return 100*(1-err('restore_mse')/err('baseline_mse'))


def report():
    cross=verify()
    rows=read(OUT/'selection.csv')
    assert {r['arm'] for r in rows}=={'dist','ridges','restore'}
    passing=[r['arm'] for r in rows if r['passed']=='1']
    if passing:raise RuntimeError('Complete native promotion and frozen final verification for '+str(passing))
    banks.dump(OUT/'frozen.json',dict(final_dll=None,dist_sha256=sha(DIST),reason='No development candidate passed',
        protocol_sha256=sha(PROTOCOL),selection_sha256=sha(OUT/'selection.csv')))
    hist=historical()
    gain=diagnostics()
    auc=json.loads((OUT/'geometry-screen.json').read_text())
    names={'dist':'배포 기준','restore':'원본 특징 복원','ridges':'특징점 사이 융선 수'}
    lines=['# FVC2004 전용 특징 복원 및 융선 수 실험','',
        '개발 10개 폴드에서 두 후보가 모두 탈락해 현재 배포본을 유지했다. 보류 평가는 기존 배포본의 촬영본 쌍별 점수를 재집계했다.','',
        '| FVC2004 개발 | 원본 EER | 양측 노이즈 EER | 13217 / 13219 | 오수락 / 오거부 | 탈락 항목 |','|---|---:|---:|---:|---:|---|']
    for r in rows:
        lines.append(f"| {names[r['arm']]} | {float(r['clean']):.3f}% | {float(r['noise']):.3f}% | {float(r['noise_13217']):.3f}% / {float(r['noise_13219']):.3f}% | {r['fa']} / {r['fr']} | {r['reason'].replace('|',', ')} |")
    lines+=['',f'원본 특징 복원은 각 폴드에서 3개 ID의 24개 촬영본과 시드 13513의 여섯 변형을 학습했다. 검증 손가락의 같은 촬영본 원본과 노이즈 특징 간 평균 제곱 오차 감소율은 {gain:.2f}%였다. 이 수치는 특징 복원 품질이고 표의 EER은 서로 다른 촬영본으로 계산했다. 새 계수는 센서 3끼리 비교할 때 원래 배포 보정기에 앞서 적용했다. 모든 복원 점수는 실제 DLL의 KISA_Compare로 얻었고 별도로 계산한 두 분기 점수와 정수 단위로 일치했다.','',
        f"융선 수는 기존 양방향 골격 정합으로 찾은 대응점 쌍의 내부 융선 개수를 비교했다. 개발 원본 임계값 ±35점 안에서 본인과 타인이 모두 있고 측정 가능한 폴드는 {auc['eligible_folds']}개였다. AUC가 높아진 폴드는 {auc['improved']}개, 평균 AUC 변화는 {str(round(auc['mean_delta_auc'],5)) if auc['mean_delta_auc'] is not None else '미산출'}였다. 측정 불가 쌍에는 배포 점수를 사용했다. 융선 후보는 오프라인으로 채점했다.",'',
        '개발 ID 102·104·106·108·110을 두 개씩 보류했다. 임계값은 각 폴드의 학습 측 세 ID에서 배포 원본으로 고정했다. 개발 검증 시드는 13217·13219다. 한 조건에서 고유 본인 쌍은 네 폴드, 타인 쌍은 한 폴드에 들어간다. 오수락과 오거부는 원본 및 양측 노이즈 전체에서 합산했다. 등록만 또는 인증만 σ=40인 네 셀은 별도로 기록했다. [폴드별 지표](cells.csv) · [조건별 변화](condition-summary.csv) · [촬영본 쌍별 압축 점수](development-pairs.csv.gz) · [반복 오류](focus-errors.csv) · [학습 계수 해시와 임계값](training.csv)','',
        f'센서 3 전용 복원 계수를 활성화한 DLL에서 FVC2000·2002의 원본 및 양측 노이즈 26개 셀 개발 촬영본 비교 20,280건의 점수가 배포본과 일치했다. 같은 1,040장 관측에서 추출한 템플릿도 바이트 단위로 같았다. 서로 다른 센서를 조합한 양방향 호출 {cross:,}건도 같았다. [동일 센서 점수](unaffected-active.csv) · [직접 추출과 무보정 비교](template-and-zero-parity.csv) · [교차 센서](cross-sensor.csv)','',
        '특징 복원에서 양측 σ=40 EER은 4.626%에서 3.583%, 스페클은 4.152%에서 3.789%로 낮아졌다. σ=5와 σ=20에서는 각각 2.617%에서 2.701%, 2.952%에서 3.119%로 높아졌다. 원본의 오수락 증가는 102–106에서 발생했다. 입력 품질을 이용한 조건부 보정은 이번 성능 측정에 포함되지 않았다.','',
        '## 기존 배포 DLL의 목표 격차','',
        '| 모집단 | 계수 | 원본 | 목표선까지 | 양측 노이즈 | 목표선까지 |','|---|---|---:|---:|---:|---:|']
    for r in hist:
        if r['db']=='macro':
            lines.append(f"| {r['split']} | {r['coefficients']} | {r['clean']:.3f}% | {r['clean']-.5:.3f}%p | {r['noise']:.3f}% | {r['noise']-1.5:.3f}%p |")
    lines+=['','보류 5-ID의 package 수치는 배포 계수에 과거 평가 ID가 포함된 결과다. fair는 센서 보정 학습에서 해당 ID를 제외한 비교다. 공통 백본 학습에는 원본 240장을 사용했고 홀수 ID는 과거 평가에 쓰였다. 이 결과의 적용 범위는 기존 세 DB다. [DB별 재집계](deployed-summary.csv) · [기존 점수 해시 및 행 수](deployed-archive-audit.csv) · [기존 배포본 회전 결과의 final 행](../fvc-dist-study/final/rotation.csv)','',
        '## Windows 명령 프롬프트 재현','',
        '```cmd',r'python -B tools\noisy_kisa\restore_ridges.py',r'python -B tools\noisy_kisa\restore_ridge_features.py',
        r'python -B tools\noisy_kisa\restore_ridges_screen.py',r'python -B tools\noisy_kisa\restore_ridges_report.py','```','',
        '실험 DLL과 동봉 런타임은 `build/fvc2004-restore-ridges/dll-build/`에 있고 현재 배포본은 `dist/IndustryAlgorithm.dll`이다. 실험 DLL의 StudyRestoreWeights는 폴드별 모델을 실행 전 설정하는 연구용 API다. [빌드 설정 및 해시](build.json) · [동결 판정](frozen.json) · [사전 규약](protocol.json)']
    (OUT/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    files=[CODE/n for n in ['restore_ridges.py','restore_ridge_features.py','restore_ridge_probe.cpp','restore_ridges_screen.py','restore_fit.cpp',
                       'restore_ridges_report.py','projection_noise_evaluate.py','projection_noise_math.cpp','dist_diagnostics.py','dist_screen.py']]
    files += [DIST,DIST.with_name('onnxruntime.dll'),LIB,LIB.with_name('onnxruntime.dll'),MODEL,HEADER,EXE,PROTOCOL,
              HISTORY/'frozen.json',HISTORY/'build-sources.zip',WORK/'ridge-probe.exe',WORK/'restore-math.dll']
    save(OUT/'reproduction.csv',[dict(path=str(p.relative_to(ROOT)),sha256=sha(p)) for p in files])
    archive_link_inputs()


if __name__=='__main__':report()
