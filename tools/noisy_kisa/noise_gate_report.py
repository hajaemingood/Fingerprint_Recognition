"""Audit gate activation, individual errors, package compatibility and the promotion decision."""
import csv
import ctypes as ct
import gzip
import json
from collections import Counter,defaultdict
from statistics import mean

import projection_noise_report as archived
from dist_screen import audit_gz,counts
from noise_gate_build import (BUILD,CODE,DB,DIST,EXE,HEADER,HISTORY,LIB,LOCK,MODEL,NOISE,OUT,PRIOR,ROOT,
                             SENSOR,WORK,banks,read,save,sha)
from noise_gate_screen import compare_raw,load_inputs,matcher,payload
from noise_gate_final import FINAL, MATRIX, RECEIPT, frozen


def stats():
    def values(name):
        return {(r['mode'],r['seed'],r['i']):int(r['q']) for r in read(OUT/name)}
    measured=values('image-quality.csv')
    assert measured==values('quality-from-pixels.csv') and len(measured)==760
    activation=read(OUT/'activation.csv');metrics=read(OUT/'pooled.csv');changes=read(OUT/'error-shifts.csv')
    rows=[]
    for m in ('clean',*NOISE):
        apply=[r for r in activation if r['mode']==m]
        affected=sum(int(r['active']) for r in apply);total=sum(int(r['images']) for r in apply)
        active=dict(active=affected,images=total,activation_pct=100*affected/total)
        sub=[r for r in changes if r['direction']=='both' and r['mode']==m]
        events={key:sum(int(r[key]) for r in sub) for key in ('new_fa','recovered_fa','new_fr','recovered_fr')}
        result={}
        for arm in ('dist','restore','gate'):
            p=[r for r in metrics if (r['arm'],r['mode'],r['direction'])==(arm,m,'both')]
            result[arm+'_eer']=mean(float(r['eer_pct']) for r in p)
            result[arm+'_fa']=sum(int(r['fa']) for r in p)
            result[arm+'_fr']=sum(int(r['fr']) for r in p)
        rows.append(dict(mode=m,**active,**result,**events))
    save(OUT/'conditions.csv',rows)
    shifts=defaultdict(Counter)
    patterns=defaultdict(Counter)
    with gzip.open(OUT/'development-pairs.csv.gz','rt',newline='') as stream:
        for r in csv.DictReader(stream):
            if r['direction']!='both':continue
            a,b=r['finger_a'],r['finger_b'];g=a==b
            v=shifts[r['mode'],a,b]
            old=int(r['dist_accept'])!=g;new=int(r['gate_accept'])!=g
            v['pairs']+=1;v['old_errors']+=old;v['gate_errors']+=new
            v['new_errors']+=int(new and not old);v['recovered']+=int(old and not new)
            side=int(r['gate_a'])+int(r['gate_b'])
            pattern=patterns[r['mode'],side,'genuine' if g else 'impostor']
            delta=int(r['gate'])-int(r['dist'])
            pattern['pairs']+=1;pattern['score_delta_sum']+=delta
            pattern['changed_scores']+=delta!=0
            pattern['new_errors']+=int(new and not old);pattern['recovered']+=int(old and not new)
    save(OUT/'finger-pairs.csv',[dict(mode=m,finger_a=a,finger_b=b,**v) for (m,a,b),v in shifts.items()])
    assert all(not v['changed_scores'] for (_,side,_),v in patterns.items() if side==0)
    save(OUT/'activation-errors.csv',[dict(mode=m,active_sides=side,pair_class=k,**v) for (m,side,k),v in patterns.items()])
    return rows


def compatibility():
    table,_=load_inputs()
    p,old=table[SENSOR,'g40',13217]
    tagged=next(v for v in payload(p).values() if v[4]==4)
    legacy=next(iter(payload(old).values()))
    dll=matcher(DIST)
    k=ct.c_double();err=ct.c_int();msg=ct.create_string_buffer(256)
    ret=dll.KISA_Compare(legacy,tagged,ct.byref(k),ct.byref(err),msg)
    assert ret==0 and err.value!=0
    save(OUT/'old-reader.csv',[dict(reader='dist',registration='v3',probe='tagged-v4',return_code=ret,error=err.value,
                                   message=msg.value.decode(),template_bytes=len(tagged))])


def verify():
    assert sha(DIST)==LOCK['dll'] and sha(DIST.with_name('onnxruntime.dll'))==LOCK['runtime']
    r=read(OUT/'archive.csv')[0]
    assert r=={k:str(v) for k,v in audit_gz(OUT/r['path'],int(r['rows'])).items()} and int(r['rows'])==20400
    for file,n,key in [('unaffected.csv',20280,'score_differences'),('cross-sensor.csv',9360,'score_differences'),
                       ('compatibility.csv',7200,'oracle_differences')]:
        rows=read(OUT/file)
        assert sum(int(r['pairs']) for r in rows)==n and all(r[key]=='0' for r in rows)
    clean={r['arm']:r for r in read(OUT/'pooled.csv') if r['mode']=='clean'}
    for r in read(OUT/'rotation.csv'):
        if r['angle']=='0':
            assert all(r[k]==clean[r['arm']][k] for k in ('eer_pct','eer_threshold','fa','fr'))
    independent=OUT/'pixel-oracle-primary.csv'
    if independent.is_file():
        predicted={(r['mode'],r['seed']):r for r in read(independent)}
        actual=[r for r in read(OUT/'pooled.csv') if r['arm']=='gate' and r['direction']=='both']
        assert len(predicted)==len(actual)==13
        for r in actual:
            assert all(r[k]==predicted[r['mode'],r['seed']][k] for k in ('eer_pct','fa','fr'))


def final_section():
    lock=frozen()
    assert sha(FINAL)==lock['dll'] and sha(FINAL.with_name('onnxruntime.dll'))==lock['runtime']
    assert read(OUT/'rebuild-verification.csv')[0]['rebuilt']==lock['dll']
    verified=[];error_sources=defaultdict(Counter)
    cells=read(OUT/'final-cells.csv')
    oracle={(r['split'],r['mode'],r['seed']):r for r in read(OUT/'final-pixel-oracle.csv')}
    for cell in cells:
        if (cell['db'],cell['arm'],cell['coefficients'],cell['direction'])==(SENSOR,'final','package','both'):
            check=oracle.pop((cell['split'],cell['mode'],cell['seed']))
            assert all(cell[k]==check[k] for k in ('eer_pct','eer_threshold','fa','fr'))
    assert not oracle
    for r in read(OUT/'final-archive-audit.csv'):
        assert r=={k:str(v) for k,v in audit_gz(OUT/r['path'],int(r['rows'])).items()}
        grouped=defaultdict(list)
        with gzip.open(OUT/r['path'],'rt',newline='') as f:
            for pair in csv.DictReader(f):
                i=(int(pair['finger_a'])-101)*8+int(pair['shot_a'])-1
                j=(int(pair['finger_b'])-101)*8+int(pair['shot_b'])-1
                assert i<j
                key=tuple(pair[k] for k in ('db','split','coefficients','mode','seed','direction'))
                grouped[key].append((i,j,int(pair['final']),int(pair['threshold'])))
                if (pair['db'],pair['split'],pair['coefficients'],pair['direction'])==(SENSOR,'held-5','package','both'):
                    g=i//8==j//8
                    old=int(pair['dist_accept'])!=g;new=int(pair['final_accept'])!=g
                    v=error_sources[pair['mode'],pair['finger_a'],pair['finger_b']]
                    v['pairs']+=1;v['baseline_errors']+=old;v['candidate_errors']+=new
                    v['new_errors']+=new and not old;v['recovered_errors']+=old and not new
        db=next(iter(grouped))[0]
        for cell in cells:
            if cell['db']!=db or cell['arm']!='final':continue
            key=tuple(cell[k] for k in ('db','split','coefficients','mode','seed','direction'))
            pairs=grouped.pop(key);values=counts(pairs)
            assert all(abs(float(cell[k])-v)<1e-10 for k,v in values.items())
        assert not grouped
        verified.append(dict(db=db,score_rows=r['rows'],archive_sha256=r['sha256'],discrepant_cells=0))
    save(OUT/'final-metric-audit.csv',verified)
    save(OUT/'final-fvc2004-error-sources.csv',[dict(mode=m,finger_a=a,finger_b=b,**v) for (m,a,b),v in error_sources.items()])
    final=read(OUT/'final-summary.csv');rows=[]
    for cand in final:
        if cand['arm']!='final':continue
        old=next(r for r in final if r['arm']=='dist' and all(r[k]==cand[k] for k in ('split','db','coefficients')))
        c,n=float(cand['clean']),float(cand['noise'])
        rows.append(dict(db=cand['db'],split=cand['split'],coefficients=cand['coefficients'],clean=c,noise=n,
            clean_change_pp=c-float(old['clean']),noise_change_pp=n-float(old['noise']),
            fa_change=int(cand['fa'])-int(old['fa']),fr_change=int(cand['fr'])-int(old['fr']),
            clean_pass=int(c<.5),noise_pass=int(n<1.5),clean_gap_pp=max(0,c-.5),noise_gap_pp=max(0,n-1.5)))
    save(OUT/'final-effects.csv',rows)
    conditions=[]
    for db in DB:
        for m in ['clean',*NOISE]:
            for split,label in [('held-5','package'),('all-10','package'),('held-5','fair')]:
                subset=[r for r in cells if (r['db'],r['split'],r['coefficients'],r['mode'],r['direction'])==(db,split,label,m,'both')]
                item=dict(db=db,split=split,coefficients=label,mode=m)
                for arm in ('dist','final'):
                    g=[r for r in subset if r['arm']==arm]
                    item[arm+'_eer']=mean(float(r['eer_pct']) for r in g)
                    item[arm+'_fa']=sum(int(r['fa']) for r in g);item[arm+'_fr']=sum(int(r['fr']) for r in g)
                conditions.append(item)
    save(OUT/'final-conditions.csv',conditions)
    supplementary=read(OUT/'final-cells.csv')
    small=[]
    for db in DB:
        for m,d in [('g40','enroll'),('g40','probe')]+[(f'rot{a}','probe') for a in (-15,-10,-5,0,5,10,15)]:
            group=[r for r in supplementary if (r['db'],r['split'],r['coefficients'],r['mode'],r['direction'])==(db,'held-5','package',m,d)]
            before=mean(float(r['eer_pct']) for r in group if r['arm']=='dist')
            after=mean(float(r['eer_pct']) for r in group if r['arm']=='final')
            small.append(dict(db=db,mode=m,direction=d,dist=before,final=after,delta_pp=after-before))
    save(OUT/'final-supplementary.csv',small)
    lines=['## 고정 후보의 최종 검증','',
        f"최종 잡음 임계값은 {lock['noise_threshold']}이며, 최종 후보 SHA-256은 `{lock['dll']}`이다. 개발 5-ID와 학습 시드 13513으로 같은 방식의 복원 계수를 한 번 학습하고 임계값과 바이너리를 고정했다. 판정 후 설정 변경은 없었다.",
        '', '| 모집단 | 계수 | DB | 원본 EER | 배포 대비 %p | 양측 노이즈 EER | 배포 대비 %p |',
        '|---|---|---|---:|---:|---:|---:|']
    for r in rows:
        lines.append(f"| {r['split']} | {r['coefficients']} | {r['db']} | {r['clean']:.3f}% | {r['clean_change_pp']:+.3f} | {r['noise']:.3f}% | {r['noise_change_pp']:+.3f} |")
    lines+=['','package는 고정한 최종 DLL의 실제 KISA_Compare로 직접 채점했다. 보류 5-ID는 93셀·72,540쌍, 전체 10-ID는 93셀·293,880쌍이다. 각 셀의 시드·조건·DB에 동일 가중치를 적용했다. mixed는 동일 촬영본의 TIFF SHA-256이 일치하는 최종 DLL 추출 결과를 사용했다. fair는 동일 추출·복원 결과에 보류 ID 제외 센서 보정 계수를 갖춘 기존 비교 DLL을 적용해 직접 채점한 값이다.','']
    for r in rows:
        if r['db']=='macro':
            lines.append(f"- {r['split']} / {r['coefficients']} 목표 판정은 원본 {'달성' if r['clean_pass'] else '미달'} ({r['clean_gap_pp']:.3f}%p), 양측 노이즈 {'달성' if r['noise_pass'] else '미달'} ({r['noise_gap_pp']:.3f}%p)이다.")
    h=next(r for r in rows if r['db']=='macro' and r['coefficients']=='package' and r['split']=='held-5')
    lines+=['',f"보류 5-ID의 고정 운영점에서 세 DB를 합친 오수락 변화는 {h['fa_change']:+d}건, 오거부 변화는 {h['fr_change']:+d}건이다.",
        'FVC2000·2002는 기존 배포본과 모든 최종 촬영본 쌍의 점수가 동일했다. 등록 원본·인증 0°의 모든 보류 점수도 같은 DLL의 원본 점수와 일치했다. [최종 셀별 지표](final-cells.csv) · [한쪽 노이즈와 회전](final-supplementary.csv) · [오류 변화](final-error-shifts.csv) · [쌍별 압축본 검증](final-archive-audit.csv) · [최종 구형 템플릿 호환성](final-compatibility.csv)','',
        '최종 패키지는 `build/fvc2004-noise-gate-final/IndustryAlgorithm.dll`과 같은 폴더의 `onnxruntime.dll`이다. 최종 빌드는 잡음이 임계값 미만인 FVC2004 영상에 기존 v3 형식을 그대로 쓴다. 기존 배포 DLL은 새 v4 형식을 읽을 수 없으므로 롤백 시 새로 만든 강한 노이즈 템플릿에는 새 비교기가 필요하다.','']
    lines+=['### FVC2004 보류 손가락의 변화','',
            '| 양측 조건 | 배포 EER | 후보 EER | 오수락 증감 | 오거부 증감 |','|---|---:|---:|---:|---:|']
    for r in conditions:
        if (r['db'],r['split'],r['coefficients'])==(SENSOR,'held-5','package'):
            lines.append(f"| {r['mode']} | {r['dist_eer']:.3f}% | {r['final_eer']:.3f}% | {r['final_fa']-r['dist_fa']:+d} | {r['final_fr']-r['dist_fr']:+d} |")
    lines+=['','[조건별 집계](final-conditions.csv) · [손가락 쌍별 신규·회복 오류](final-fvc2004-error-sources.csv) · [영상 픽셀과 태그의 대조](final-activation.csv)','']
    return lines


def trim():
    receipt=OUT/'build-intermediates.csv'
    previous={r['path']:r for r in read(receipt)} if receipt.is_file() else {}
    base=BUILD/'CMakeFiles/IndustryAlgorithm.dir'
    for p in (base/'deepprint_model.rc.obj',base/'objects.a'):
        assert p.absolute()==p.resolve() and WORK.resolve() in p.resolve().parents
        if p.is_file():
            key=str(p.relative_to(ROOT));previous[key]=dict(path=key,bytes=p.stat().st_size,sha256=sha(p))
    assert len(previous)==2
    save(receipt,previous.values())
    for key,r in previous.items():
        p=ROOT/key
        assert p.parent==base and p.resolve()==p.absolute()
        if p.is_file():
            assert sha(p)==r['sha256'];p.unlink()


def report():
    results=read(OUT/'selection.csv');gate=next(r for r in results if r['arm']=='gate')
    if gate['passed']=='1' and not (OUT/'final-summary.csv').is_file():
        raise RuntimeError('Native development gate passed: freeze before evaluating held cells and publishing the report.')
    verify();compatibility();conditions=stats()
    archived.OUT=OUT
    hist=archived.historical()
    notes=read(OUT/'thresholds.csv')
    cut=[int(r['threshold']) for r in notes]
    if gate['passed']=='0':
        banks.dump(OUT/'frozen.json',dict(final_candidate=None,dist_sha256=sha(DIST),selection=sha(OUT/'selection.csv'),
            protocol=sha(OUT/'protocol.json'),reason=gate['reason']))
    lines=['# FVC2004 영상 잡음에 따른 조건부 특징 복원','',
        '기준은 현재 배포 DLL이다. 직전 실험의 10개 폴드별 복원 계수를 그대로 사용했다. 달라진 부분은 각 촬영본에서 복원을 켜는 조건이다.',
        '', '## 개발 결과','', '| FVC2004 | 원본 EER | 양측 노이즈 EER | 시드 13217 / 13219 | 오수락 / 오거부 |',
        '|---|---:|---:|---:|---:|']
    names={'dist':'배포 DLL','restore':'항상 복원','gate':'조건부 복원'}
    for r in results:
        lines.append(f"| {names[r['arm']]} | {float(r['clean']):.3f}% | {float(r['noise']):.3f}% | {float(r['noise_13217']):.3f}% / {float(r['noise_13219']):.3f}% | {r['fa']} / {r['fr']} |")
    lines+=['',f"개발 판정은 {'통과' if gate['passed']=='1' else '탈락'}이다. 승격 기준 위반 항목은 {gate['reason'] or '없음'}이다. 원본 및 각 시드의 양측 6조건 평균 EER과 고정 임계값의 전체 오수락·오거부를 각각 비교했다. 원본이나 노이즈 평균 중 하나는 개선돼야 한다.",'',
        f'입력 영상 중앙 영역의 2×2 블록 대각 차분 절댓값 중앙값을 잡음 지표로 사용했다. 학습 측 세 손가락의 원본을 모두 제외할 수 있는 값 중, 원본·σ=5·20과 σ=40·스페클을 가장 잘 구분하는 임계값을 정했다. 동점이면 가장 큰 정수를 썼다. 10개 폴드의 활성화 임계값은 {min(cut)}~{max(cut)}였다. 픽셀에서 별도로 산출한 잡음 지표 760개가 DLL의 측정과 일치했다.','',
        '| 조건 | 활성 / 촬영본 관측 | 배포 EER | 조건부 EER | 배포 → 조건부 오수락 | 배포 → 조건부 오거부 |',
        '|---|---:|---:|---:|---:|---:|']
    for r in conditions:
        lines.append(f"| {r['mode']} | {r['active']} / {r['images']} | {r['dist_eer']:.3f}% | {r['gate_eer']:.3f}% | {r['dist_fa']} → {r['gate_fa']} | {r['dist_fr']} → {r['gate_fr']} |")
    lines+=['','촬영본 관측과 판정 건수는 10개 폴드의 합이다. 시드별로 동일한 촬영본이 서로 다른 폴드에 등장한다. 동일 원본에서 나온 파생본끼리는 본인 비교에 넣지 않았다. [시드·방향별 EER, FAR, FRR](cells.csv) · [신규·회복 오류](error-shifts.csv) · [손가락 쌍별 오류](finger-pairs.csv) · [촬영본 쌍별 점수](development-pairs.csv.gz) · [회전](rotation.csv)','',
        '배포본과 항상 복원의 비교 점수는 직접 재채점하여 직전 기록과 일치하는지 확인했다. 조건부 복원은 실제 실험 DLL로 비교했고 독립적으로 해당 특징 벡터만 변환해 배포 DLL로 채점한 결과와 일치했다. FVC2000·2002 템플릿 1,040개 및 20,280개 점수, 교차 센서 9,360개 점수가 배포본과 같았다.','',
        '새 비교기는 기존 v3 등록·신규 인증 및 신규 등록·기존 인증 7,200건에서 독립 계산과 일치했다. 기존 템플릿의 잡음은 알 수 없어서 해당 촬영본에는 보정을 적용하지 않는다. 태그를 포함한 FVC2004 v4 템플릿은 2,056바이트이고 이전 배포 비교기는 이 형식을 거부했다. 실험 DLL은 이미지별 잡음 재검산을 위해 1 이상인 모든 값을 기록한다.','',
        '## 현재 배포본의 목표 격차','',
        '| 모집단 | 보정 계수 | 원본 EER | 목표 격차 | 양측 노이즈 EER | 목표 격차 |','|---|---|---:|---:|---:|---:|']
    for r in hist:
        if r['db']=='macro':lines.append(f"| {r['split']} | {r['coefficients']} | {r['clean']:.3f}% | {r['clean']-.5:.3f}%p | {r['noise']:.3f}% | {r['noise']-1.5:.3f}%p |")
    lines+=['','위 배포본 수치는 저장한 직접 KISA 점수로 재집계했다. package 계수는 과거 평가 ID도 사용했고 fair는 센서 보정 학습에서 보류 ID를 제외했다. 공통 백본은 과거 원본 240장을 사용했고 홀수 ID는 과거 평가에 사용됐다. 결과 적용 범위는 기존 세 DB다. [배포본 DB별 수치](deployed-summary.csv) · [보류 점수 검산](deployed-archive-audit.csv)','']
    if gate['passed']=='1':lines.extend(final_section())
    if gate['passed']=='1':
        held=next(r for r in read(OUT/'final-effects.csv') if (r['db'],r['split'],r['coefficients'])==('macro','held-5','package'))
        old=next(r for r in hist if (r['db'],r['split'],r['coefficients'])==('macro','held-5','package'))
        lines[2:2]=[f"개발 기준을 통과한 후보의 보류 5-ID·배포 계수 결과는 원본 {float(held['clean']):.3f}%, 양측 노이즈 {float(held['noise']):.3f}%다. 현재 배포본의 노이즈 EER은 {old['noise']:.3f}%다. 보류 노이즈 성능이 악화되어 배포본 유지를 권고한다.",'']
    lines+=[
        '## 재현','', '저장소 루트의 Windows 명령 프롬프트에서 실행한다. 원본·기존 manifest, 배포 실험의 소스 스냅샷과 점수·템플릿, 직전 복원 실험의 폴드 계수 및 수치 도구를 사용한다. 복원 실험 작업 폴더를 정리한 경우 [선행 실험 재현 순서](../fvc2004-restore-ridges/README.md)로 먼저 준비한다.','', '```cmd',
        r'python -B tools\noisy_kisa\noise_gate_build.py',r'python -B tools\noisy_kisa\noise_gate_pixel_check.py',
        r'python -B tools\noisy_kisa\noise_gate_screen.py',r'python -B tools\noisy_kisa\noise_gate_oracle.py',r'python -B tools\noisy_kisa\noise_gate_rotation.py',
        *([r'python -B tools\noisy_kisa\noise_gate_final.py freeze',r'python -B tools\noisy_kisa\noise_gate_final.py replay',
           r'python -B tools\noisy_kisa\noise_gate_pixel_check.py final',r'python -B tools\noisy_kisa\noise_gate_oracle.py final',r'python -B tools\noisy_kisa\noise_gate_final.py inputs',
           r'python -B tools\noisy_kisa\noise_gate_final_score.py'] if gate['passed']=='1' else []),
        r'python -B tools\noisy_kisa\noise_gate_report.py','```','',
        '개발 실험 DLL 및 런타임은 `build/fvc2004-noise-gate/dll-build/`에 있다. 배포본과 기존 복원 실험 파일은 보호했다. [실험 바이너리 해시와 옵션](development-build.json) · [채택 판정](selection.csv) · [사전 규약](protocol.json)']
    (OUT/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    files=[p for p in CODE.glob('noise_gate*') if p.is_file()]+[DIST,DIST.with_name('onnxruntime.dll'),MODEL,HEADER,EXE,
               HISTORY/'frozen.json',PRIOR/'training.csv',OUT/'protocol.json',OUT/'selection.csv']
    if gate['passed']=='1':files.extend([FINAL,FINAL.with_name('onnxruntime.dll'),MATRIX,RECEIPT])
    save(OUT/'reproduction.csv',[dict(path=str(p.relative_to(ROOT)),sha256=sha(p)) for p in files])
    trim()


if __name__=='__main__':report()
