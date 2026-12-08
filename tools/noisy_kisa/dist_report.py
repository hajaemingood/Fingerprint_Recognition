"""Verify archives, paired operating points and per-population goals; write the experiment report."""
from collections import Counter,defaultdict
import csv
import gzip
import json
from statistics import mean

from dist_run import CFG,DB,DEV,EVEN,LIBS,NOISE,OUT,PRIMARY,PROTOCOL,ROOT,WORK,read,save,sha
from dist_screen import audit_gz,counts,eer,raw

def supplementary_tables(cells,lines):
    folder=OUT/'final'
    supplements=[r for r in cells if r['direction']!='nn']
    save(folder/'supplementary.csv',supplements)
    def by_condition(rows):
        groups=defaultdict(list)
        for row in rows:
            groups[row['db'],row['coefficients'],row['arm'],row['mode'],row['direction']].append(row)
        return [dict(db=db,coefficients=coeff,arm=arm,mode=mode,direction=d,seeds=len(rr),
                     eer_pct=mean(float(x['eer_pct']) for x in rr),fa=sum(int(x['fa']) for x in rr),
                     fr=sum(int(x['fr']) for x in rr)) for (db,coeff,arm,mode,d),rr in groups.items()]
    for rotation,name,title in [(False,'one-sided','한쪽 가우시안 σ=40'),(True,'rotation','등록 원본·인증 회전')]:
        values=by_condition([r for r in supplements if r['mode'].startswith('rot')==rotation])
        save(folder/(name+'.csv'),values)
        lines.extend(['','### '+title,'','보류 5-ID에서 실제 패키지 계수로 측정한 EER이다. 각 셀은 배포 → 최종 순서다.','',
                      '| 조건 | FVC2000 | FVC2002 | FVC2004 |','|---|---:|---:|---:|'])
        cases=[(f'rot{a}','probe',f'{a:+}°' if a else '0°') for a in (-15,-10,-5,0,5,10,15)] if rotation else [
            ('g40','enroll','등록만 σ=40'),('g40','probe','인증만 σ=40')]
        for mode,d,label in cases:
            line=[label]
            for db in DB:
                v={r['arm']:r['eer_pct'] for r in values if (r['db'],r['coefficients'],r['mode'],r['direction'])==(db,'package',mode,d)}
                line.append(f"{v['dist']:.3f}% → {v['final']:.3f}%")
            lines.append('| '+' | '.join(line)+' |')
        if rotation:
            lines.extend(['','회전 중심은 ((너비−1)/2, (높이−1)/2)이고 이중 선형 보간에 흰색(255) 경계를 사용했다. 0°에서는 입력 화소를 그대로 사용했다.'])
        lines.extend(['',f'[패키지 계수 및 보류 계수별 수치](final/{name}.csv)'])

def check_baseline(cells):
    old={(r['arm'],r['split'],r['db'],r['mode'],r['seed']):r for r in read(ROOT/'log/fvc-large-study/historical-cells.csv') if r['orientation']=='nn'}
    groups={('all-10','package'):('release','all-10'),('held-5','package'):('release','held-5-package-descriptive'),
            ('held-5','fair'):('release-held-adapter','held-5')}
    result=[]
    for r in cells:
        if r['direction']!='nn' or r['arm']!='dist':continue
        key=groups[r['split'],r['coefficients']]+(r['db'],r['mode'],r['seed'])
        prior=old[key]
        assert abs(float(prior['eer_pct'])-float(r['eer_pct']))<1e-9,key
        result.append(dict(db=r['db'],split=r['split'],coefficients=r['coefficients'],mode=r['mode'],
                           seed=r['seed'],historical_eer=prior['eer_pct'],measured_eer=r['eer_pct']))
    assert len(result)==279
    save(OUT/'final/dist-historical-parity.csv',result)

def compare_direction_errors():
    folder=OUT/DB[1]/'direction'
    pairs=defaultdict(dict)
    labels=('hold_a','hold_b','seed','finger_a','shot_a','finger_b','shot_b')
    with gzip.open(folder/'pairs.csv.gz','rt',newline='') as f:
        for r in csv.DictReader(f):
            if r['direction']=='nn' and r['mode'] in ('g40','mixed'):
                pairs[tuple(r[k] for k in labels)][r['mode']]=r
    rows=[]
    for key,modes in pairs.items():
        row=dict(zip(labels,key))
        for m,r in modes.items():
            genuine=r['finger_a']==r['finger_b']
            old=bool(int(r['dist_accept']))==genuine
            new=bool(int(r['accept']))==genuine
            row[m+'_result']='recovered' if new and not old else 'new error' if old and not new else 'unchanged'
            for field in ('dist','score','threshold','dist_texture','texture','dist_minutiae','minutiae'):
                row[m+'_'+field]=r[field]
        if row['g40_result']=='recovered' or row['mixed_result']=='new error':rows.append(row)
    save(folder/'g40-mixed-pairs.csv',rows)
    return (sum(r['g40_result']=='recovered' for r in rows),sum(r['mixed_result']=='new error' for r in rows),
            sum(r['g40_result']=='recovered' and r['mixed_result']=='new error' for r in rows))

def audit_final():
    folder=OUT/'final'
    rows=read(folder/'cells.csv')
    keys=('db','split','coefficients','mode','seed','direction','arm')
    expected={tuple(r[k] for k in keys):r for r in rows}
    verified=[]
    for archive in read(folder/'archives.csv'):
        p=folder/archive['path'];assert sha(p)==archive['sha256']
        actual=audit_gz(p,int(archive['rows']))
        assert actual['uncompressed_sha256']==archive['uncompressed_sha256']
        with gzip.open(p,'rt') as f:
            from itertools import groupby
            for key,cells in groupby(csv.DictReader(f),key=lambda r:tuple(r[k] for k in keys[:-1])):
                records=list(cells)
                ids=[]
                for r in records:
                    i,j=[8*(int(r['finger_'+s])-101)+int(r['shot_'+s])-1 for s in ('a','b')]
                    assert i<j and (r['split']=='all-10' or not (i//8%2 or j//8%2))
                    ids.append((i,j))
                assert len(set(ids))==len(records)==(3160 if key[1]=='all-10' else 780)
                for arm in ('dist','final'):
                    stats=counts([(i,j,int(r[arm]),int(r['fixed'])) for (i,j),r in zip(ids,records)])
                    row=expected.pop((*key,arm))
                    assert all(abs(float(row[k])-v)<1e-9 for k,v in stats.items())
                old=[int(r['dist_accept'])==(i//8==j//8) for (i,j),r in zip(ids,records)]
                new=[int(r['final_accept'])==(i//8==j//8) for (i,j),r in zip(ids,records)]
                changed=sum(r['dist']!=r['final'] for r in records)
                if key[0]==DB[0]:assert not changed,key
                verified.append(dict(zip(keys[:-1],key),pairs=len(records),both_arms_verified=True,
                                     changed_scores=changed,new_errors=sum(a and not b for a,b in zip(old,new)),
                                     recovered_errors=sum(b and not a for a,b in zip(old,new))))
    assert not expected
    save(folder/'archive-audit.csv',verified)
    return rows

def report():
    lock=json.loads((OUT/'frozen.json').read_text())
    selected=lock['selected']
    for r in read(OUT/'protected.csv'):assert sha(ROOT/r['path'])==r['sha256']
    if lock['dll']:assert sha(ROOT/lock['path'])==lock['dll']
    from dist_final_run import held_matcher
    from dist_run import EXE,calibrated_path
    assets=[dict(role='KISA score helper',db='all',path=str(EXE.relative_to(ROOT)),sha256=sha(EXE))]
    for db in DB:
        comp,matrix=held_matcher(db)
        for role,p in [('package branch coefficients',calibrated_path(db,'package')),('held branch coefficients',matrix),('held KISA comparator',comp)]:
            assets.append(dict(role=role,db=db,path=str(p.relative_to(ROOT)),sha256=sha(p)))
    save(OUT/'evaluation-assets.csv',assets)
    allrows=read(OUT/'selection.csv');candidates={}
    for r in allrows:candidates[r['db'],r['arm']]=r
    progression=[]
    for (db,arm),r in candidates.items():
        others=[candidates[d,'release'] for d in DB if d!=db]
        clean=mean(float(x['clean']) for x in others+[r]);noise=mean(float(x['noise']) for x in others+[r])
        progression.append(dict(split='development',test_db=db,arm=arm,macro_clean=clean,clean_gap_pp=clean-.5,
                                macro_noise=noise,noise_gap_pp=noise-1.5))
    chosen=[candidates[d,selected[d]] for d in DB]
    clean,noise=(mean(float(x[k]) for x in chosen) for k in ('clean','noise'))
    progression.append(dict(split='development',test_db='all',arm='combined selected',macro_clean=clean,
                            clean_gap_pp=clean-.5,macro_noise=noise,noise_gap_pp=noise-1.5))
    save(OUT/'development-goal-gaps.csv',progression)
    focus=[];audit=[]
    for (db,arm) in candidates:
        folder=OUT/db/arm
        recorded=read(folder/'archive.csv')[0];path=folder/recorded['path']
        actual=audit_gz(path,int(recorded['rows']))
        assert actual['sha256']==recorded['sha256'] and actual['uncompressed_sha256']==recorded['uncompressed_sha256']
        buckets=defaultdict(list);errors=defaultdict(Counter)
        with gzip.open(path,'rt') as f:
            for r in csv.DictReader(f):
                a,b=int(r['finger_a']),int(r['finger_b']);i,j=int(r['shot_a']),int(r['shot_b'])
                assert (a,i)<(b,j) and {a,b}<={int(r['hold_a']),int(r['hold_b'])}
                ix=(a-101)*8+i-1;jx=(b-101)*8+j-1
                buckets[r['hold_a'],r['hold_b'],r['mode'],r['seed'],r['direction']].append((ix,jx,int(r['score']),int(r['threshold'])))
                if r['direction']!='nn':continue
                if db==DB[2] and ((a,b) in ((102,106),(104,108)) or (a==b==106 and (i,j) in ((2,3),(2,5)))) or (
                    db==DB[0] and (a,b)==(104,106)) or (db==DB[1] and ((a,b)==(108,110) or a==b and a in (106,110))):
                    key=a,b,((str(i)+'-'+str(j)) if db==DB[2] and a==b else 'all'),r['mode'],r['seed']
                    old=int(r['dist_accept'])!=(a==b);new=int(r['accept'])!=(a==b)
                    c=errors[key];c['pairs']+=1;c['base_errors']+=old;c['errors']+=new;c['new']+=new and not old;c['recovered']+=old and not new
        for row in read(folder/'cells.csv'):
            key=tuple(row[k] for k in ('hold_a','hold_b','mode','seed','direction'))
            st=counts(buckets.pop(key));assert all(abs(v-float(row[k]))<1e-9 for k,v in st.items())
        assert not buckets
        audit.append(dict(db=db,arm=arm,rows=recorded['rows'],folds_verified=True))
        focus.extend(dict(db=db,arm=arm,finger_a=a,finger_b=b,shots=ij,mode=m,seed=s,**c)
                     for (a,b,ij,m,s),c in errors.items())
    save(OUT/'development-audit.csv',audit);save(OUT/'focus-errors.csv',focus)
    tr=json.loads((OUT/DB[2]/'triangle-decision.json').read_text())
    lines=['# 배포 지문 DLL 개선 실험','',
           '배포 기준은 `dist/IndustryAlgorithm.dll`이며 SHA-256은 `'+CFG['reference_sha256']+'`이다. 실험 기능을 끈 별도 DLL과 배포 DLL에서 세 DB 원본 및 양측 σ=40(10501)을 직접 추출·채점했다. 6개 셀의 18,960쌍에서 점수와 입력별 템플릿 바이트가 일치했다. 보관된 배포 DLL의 전체 10-ID 점수를 93개 셀로 재집계했다. [대조 빌드 검증](off-parity.csv) · [배포본 재집계](dist-historical.csv) · [배포·모델·런타임·계수 해시](protected.csv)','',
           '## 개발 선별','',
           '모든 개발 후보는 배포 모델·분기 가중치·계수를 공유했다. 각 DB에서 짝수 손가락 5개 중 2개씩 보류하고 나머지 3개의 배포 원본 점수로 임계값을 구했다. 원본 및 양측 6조건 × 2시드(13217·13219)에서 동일한 고정 임계값을 비교했다. 셀당 타인 고유 640쌍은 한 번씩, 본인 고유 140쌍은 서로 다른 4개 폴드에서 평가했다. 개발 오류 건수 분모는 타인 8,320회와 본인 7,280회다. 개발 기본 패키지 계수에는 과거 전체 ID 학습 이력이 있다.','',
           '| DB | 방식 | 원본 EER | 양측 노이즈 EER | 시드 13217 / 13219 | 오수락 | 오거부 | 판정 |',
           '|---|---|---:|---:|---:|---:|---:|---|']
    labels=dict(release='배포',direction='방향성 단독',quality='방향성 + 영상 품질 조건',repair='흑백 점 복원 단독',guard='특징점 주변 복원 제한',triangle='삼각형 정합')
    for r in allrows:
        arm=r['arm'];db=r['db']
        status='기준' if arm=='release' else ('선정' if selected[db]==arm else ('통과, 차순위' if r['pass_gate']=='1' else '탈락 '+r['reason']))
        lines.append(f"| {db[:7]} | {labels[arm]} | {float(r['clean']):.3f}% | {float(r['noise']):.3f}% | {float(r['noise_13217']):.3f}% / {float(r['noise_13219']):.3f}% | {r['fa']} | {r['fr']} | {status} |")
    lines.extend(['','선정 기준은 원본과 각 개발 시드 노이즈 EER 비악화, 원본 또는 노이즈 평균의 엄격한 감소, 전체 고정 임계값 오수락과 오거부 각각의 비증가다. [사전 규약](protocol.json) · [후보별 판정](selection.csv) · [각 단독 변경의 세 DB 개발 목표 격차](development-goal-gaps.csv) · [지정 손가락·촬영본의 오류](focus-errors.csv)','',
        '### 방향성 필터와 흑백 점 진단','',
        '개발 5개 ID 전체로 정했던 기존 진단 임계값 0.743·0.855를 재현했다. 아래에서 EER은 두 개발 시드의 평균이고 오류 수는 합이다. 후보 전체와 해당 센서의 단독 변경에서 진단 조건별 실제 KISA 점수가 모두 일치했다.','',
        '| DB·조건 | 배포 → 기존 후보 EER | 오수락 | 오거부 |','|---|---:|---:|---:|'])
    for db in DB[1:]:
        rr=read(OUT/db/'five-ID-diagnostic.csv')
        for mode in dict.fromkeys(r['mode'] for r in rr):
            vals=[[r for r in rr if (r['arm'],r['mode'])==(a,mode)] for a in ('release','current')]
            e=[mean(float(r['eer_pct']) for r in grp) for grp in vals]
            fa,fr=([sum(int(r[k]) for r in grp) for grp in vals] for k in ('fa','fr'))
            lines.append(f'| {db[:7]} {mode} | {e[0]:.3f}% → {e[1]:.3f}% | {fa[0]} → {fa[1]} | {fr[0]} → {fr[1]} |')
    lines.extend(['','FVC2002의 개발 보류 두 손가락씩을 합산한 결과다. 원본은 한 번, 나머지는 두 개발 시드의 EER을 평균했다. 오수락·오거부는 폴드별 배포 원본 임계값에서 집계했다.','',
                  '| 조건 | 배포 → 방향성 단독 EER | 오수락 | 오거부 |','|---|---:|---:|---:|'])
    pooled={arm:read(OUT/DB[1]/arm/'pooled.csv') for arm in ('release','direction')}
    for m,d,label in [('clean','nn','원본'),('g40','nn','양측 σ=40'),('g40','enroll','등록만 σ=40'),
                      ('g40','probe','인증만 σ=40'),('mixed','nn','양측 혼합'),('all','nn','양측 6조건')]:
        vs=[[r for r in group if r['direction']==d and (r['mode'] in NOISE if m=='all' else r['mode']==m)] for group in pooled.values()]
        e=[mean(float(r['eer_pct']) for r in rr) for rr in vs]
        fa,fr=([sum(int(r[k]) for r in rr) for rr in vs] for k in ('fa','fr'))
        lines.append(f'| {label} | {e[0]:.3f}% → {e[1]:.3f}% | {fa[0]} → {fa[1]} | {fr[0]} → {fr[1]} |')
    recovered,regressed,overlap=compare_direction_errors()
    lines.extend(['',f'동일 촬영본·개발 보류 조합·시드에서 양측 σ=40 오류가 회복된 관측은 {recovered}건, 혼합에서 새로 틀린 관측은 {regressed}건이었다. 두 집합의 교집합은 {overlap}건이다. [해당 쌍의 전후 두 분기 점수](FVC2002_DB2_B/direction/g40-mixed-pairs.csv)'])
    diag=read(OUT/DB[1]/'direction-shots.csv')
    diag=[r for r in diag if (r['mode'],int(r['seed'])) in PRIMARY]
    lines.extend(['',f"FVC2002 개발 원본·노이즈 520장 조건 관측 중 기존 필터가 실제 픽셀을 바꾼 것은 {sum(int(r['dir_changed'])>0 for r in diag)}회, 추가 품질 조건에서 바꾼 것은 {sum(int(r['quality_changed'])>0 for r in diag)}회다. 필터 강도는 일정하게 유지했다. [촬영본별 잔차·방향 일관성·변경 픽셀 수](FVC2002_DB2_B/direction-shots.csv) · [방향성 필터 오류 비교](FVC2002_DB2_B/direction/error-location.csv)",'',
        'FVC2004 개발 원본의 임계값 0.855에서 102–106 타인 오수락 18회, 전체 본인 오거부 4회 중 106번 3회를 재현했다. 삼각형은 기존 양방향 골격 정합이 고른 대응점으로 구성했다. 대응 수·분포를 사용한 회귀와 삼각형까지 사용한 회귀를 같은 유효 쌍에서 대조했다. 회귀 학습은 매번 보류한 두 ID를 제외한 세 ID의 원본·σ=40·혼합(13513)만 사용했다.','',
        '| 보류 개발 비교 | 유효 폴드·조건 | 대응 수·분포 AUC | 삼각형 포함 AUC |','|---|---:|---:|---:|'])
    for group in ('clean','noise'):
        r=tr['results'][group];lines.append(f"| {group} | {r['fold_cells']} | {r['control']:.4f} | {r['triangle']:.4f} |")
    loc=read(OUT/DB[2]/'repair/error-location.csv')
    loc=[r for r in loc if r['mode']=='impulse']
    def weighted(group):
        subset=[r for r in loc if r['group']==group and int(r['valid'])]
        n=sum(int(r['valid']) for r in subset)
        return f"{100*sum(float(r['average'])*int(r['valid']) for r in subset)/n:.2f}% ({n}건)" if n else '해당 관측 없음'
    lines.extend(['','삼각형 선별 결과는 '+('통과' if tr['passes'] else '탈락')+'다. clean은 배포 임계값 ±35점에 본인·타인이 모두 있는 폴드만 포함한다. [점수 분포](FVC2004_DB1_B/triangle-distributions.csv) · [폴드별 AUC](FVC2004_DB1_B/triangle-auc.csv) · [학습 ID와 회귀 계수](FVC2004_DB1_B/triangle-fit.csv)','',
        f"흑백 점 조건에서 실제로 바뀐 픽셀 중 검출된 끝점·분기점 반경 4(128 격자) 안의 비율을 각 타인 쌍의 두 영상에서 구했다. 신규 오수락은 {weighted('new FA')}, 계속 거부된 타인 쌍은 {weighted('both reject')}였다. 이는 관찰된 위치 연관이며 복원 원인의 정답 표시는 없다. 제한 후보는 이 영역에서만 원 화소를 보존한다. [촬영본별 위치 통계](FVC2004_DB1_B/repair-shots.csv) · [판정별 대조](FVC2004_DB1_B/repair/error-location.csv) · [실제 변경 화소 좌표·유형·값](FVC2004_DB1_B/measurements/repair/impulse-13217-nn-pixels.csv.gz)",'',
        'FVC2000은 공통 변경에 대한 회귀 센서로 두었다. 과거 전경 마스크는 전체 원본 EER을 0.826%→1.057%로 악화시켰다. 배포 전체 10-ID 원본에서 FVC2000과 FVC2002 EER 합은 1.513%다. FVC2004가 0%가 되어도 평균은 0.504%이므로 원본 목표에 도달하려면 앞의 두 DB 중 적어도 하나도 개선해야 한다. [과거 전경 마스크 원표](../../experiments/noisy-kisa/fvc-pair-preprocessing-trial/summary.csv)'])
    devclean=raw('release',LIBS['release'],DB[0],'clean',0,'nn')
    _,cut=eer((ij,v[0]) for ij,v in devclean.items())
    errors=[(i,j) for (i,j),v in devclean.items() if i//8!=j//8 and v[0]>=cut]
    lines.append(f"FVC2000 개발 5-ID 원본 진단에서 임계값 {cut/1000:.3f}, 전체 타인 오수락 {len(errors)}회 중 104–106은 {sum((101+i//8,101+j//8)==(104,106) for i,j in errors)}회였다.")
    if lock['dll']:
        final_cells=audit_final()
        check_baseline(final_cells)
        from dist_run import ALL,TEST,cells
        bank_rows=[]
        for db in DB:
            for m,s in cells(TEST):
                suffix=f'{db}_{m}_{s}_{ALL}.bank'
                old=WORK/'banks'/'release'/suffix
                new=WORK/'banks'/('frozen-'+lock['dll'][:16])/suffix
                before,after=old.read_bytes(),new.read_bytes()
                assert len(before)==len(after)==80*2056
                changed=sum(before[i:i+2056]!=after[i:i+2056] for i in range(0,len(after),2056))
                if selected[db]=='release':assert changed==0,(db,m,s)
                bank_rows.append(dict(db=db,mode=m,seed=s,templates=80,changed_templates=changed,
                                      dist_sha256=sha(old),frozen_sha256=sha(new)))
        save(OUT/'final/template-parity.csv',bank_rows)
        summary=read(OUT/'final/summary.csv')
        lines.extend(['','## 고정 DLL 최종 검증','',
            '개발에서 선정한 변경을 단일 DLL로 다시 빌드하고 모든 개발 센서·조건에서 단독 경로와 점수를 대조한 뒤 해시와 임계값을 고정했다. 최종 5-ID·5시드 원본 및 양측 노이즈 93셀 72,540쌍을 실제 DLL로 직접 채점했고, 전체 10-ID는 별도 293,880쌍을 채점했다. 공정 보류 비교는 동일한 추출 템플릿을 최종 홀수 ID를 학습에서 제외한 기존 센서별 KISA 비교기와 조합했다. 이 비교에는 별도 보류 계수 DLL이 필요하다. 홀수 ID는 과거 실험에서 평가에 쓰였고, 공통 백본은 과거 원본 240장을 사용했다. 결론은 기존 세 DB로 한정한다.','',
            '| 모집단·계수 | DB | 배포 원본 / 노이즈 | 최종 원본 / 노이즈 | 변화 원본 / 노이즈 (%p) |','|---|---|---:|---:|---:|'])
        for split,coeff,label in [('held-5','fair','보류·보류 계수'),('held-5','package','보류·실제 패키지 계수'),('all-10','package','전체·실제 패키지 계수')]:
            for db in (*DB,'macro'):
                rr=[next(r for r in summary if (r['db'],r['split'],r['coefficients'],r['arm'])==(db,split,coeff,a)) for a in ('dist','final')]
                old,new=[[float(r[k]) for k in ('clean','noise')] for r in rr]
                lines.append(f'| {label} | {db} | {old[0]:.3f}% / {old[1]:.3f}% | {new[0]:.3f}% / {new[1]:.3f}% | {new[0]-old[0]:+.3f} / {new[1]-old[1]:+.3f} |')
                if db=='macro':
                    lines.append(f"| 목표선과의 차이 | {label} | | 원본 {new[0]-.5:+.3f}%p / 노이즈 {new[1]-1.5:+.3f}%p | {'원본 달성' if new[0]<.5 else '원본 미달'}, {'노이즈 달성' if new[1]<1.5 else '노이즈 미달'} |")
        changes=' · '.join(f"{db[:7]} {sum(r['changed_templates'] for r in bank_rows if r['db']==db):,}장" for db in DB)
        lines.extend(['',f'전체 10-ID에서 원본·양측 노이즈 31개 셀의 촬영본 관측은 DB마다 2,480장이다. 배포본과 비교해 템플릿 바이트가 달라진 관측은 {changes}이었다. [93개 셀의 템플릿 대조](final/template-parity.csv)',
                      '','### FVC2002 보류 5-ID 양측 노이즈','',
                      '실제 패키지 계수 기준이다. EER은 5시드 평균, 오류 건수는 시드 합계다.','',
                      '| 조건 | 배포 → 최종 EER | 오수락 | 오거부 |','|---|---:|---:|---:|'])
        for mode in NOISE:
            vals=[[r for r in final_cells if (r['db'],r['split'],r['coefficients'],r['mode'],r['direction'],r['arm'])==
                   (DB[1],'held-5','package',mode,'nn',arm)] for arm in ('dist','final')]
            er=[mean(float(r['eer_pct']) for r in rr) for rr in vals]
            fa,fr=([sum(int(r[k]) for r in rr) for rr in vals] for k in ('fa','fr'))
            lines.append(f'| {mode} | {er[0]:.3f}% → {er[1]:.3f}% | {fa[0]} → {fa[1]} | {fr[0]} → {fr[1]} |')
        supplementary_tables(final_cells,lines)
        lines.extend(['','등록만/인증만 σ=40과 인증 회전 0°, ±5°, ±10°, ±15°는 주평균과 분리했다. 0°는 모든 보류 쌍에서 원본과 점수가 일치했다. [최종 셀별 임계값·FAR·FRR](final/cells.csv) · [한쪽 노이즈·회전](final/supplementary.csv) · [교차 분할 진단](final/diagnostic-pairs.csv) · [최종 촬영본 쌍 점수 압축본 색인](final/archives.csv) · [압축본 독립 검증](final/archive-audit.csv)','',
            f"최종 DLL은 `{lock['path']}`이며 SHA-256은 `{lock['dll']}`이다. 런타임은 같은 폴더의 `onnxruntime.dll`이다. [고정 설정](frozen.json) · [결합 DLL 개발 일치 검증](combined-parity.csv) · [실제 비교기·센서별 계수 해시](evaluation-assets.csv)"])
    else:lines.extend(['','개발 통과 후보가 없어 배포본을 유지했다. 전체 10-ID 기존 기준 원본 1.032%, 노이즈 2.480%이며 목표선과의 차이는 0.532%p·0.980%p다.'])
    lines.extend(['','## 산출물과 재현','',
        '개발 각 DB/후보 폴더의 `cells.csv`는 폴드별 기준과 오수락·오거부 건수, 추출·비교 실패 수를 담는다. `pairs.csv.gz`는 촬영본 쌍·조건별 전후 분기 점수와 판정, `archive.csv`는 행 수와 압축 전후 해시다. 개발 및 최종 조건의 직접 점수는 실제 KISA_Compare에서 얻었다. 배포·기존 후보의 동일 해시 템플릿은 입력 확인 후 재사용했고, 삼각형 검정은 오프라인이다. 고정 모델·계수와 단일 실험 빌드 폴더를 재사용했다. [개발 압축본 검증](development-audit.csv) · [빌드 소스 스냅숏](build-sources.zip) · [실험 소스 해시](reproduction.csv)','',
        '저장소 루트의 Windows 명령 프롬프트에서 기존 manifest 입력과 모델을 사용해 실행한다.','',
        '```cmd','python -B tools\\noisy_kisa\\dist_study.py','```',
        '','고정된 후보의 빌드 옵션으로 다시 빌드하고 세 DB의 대표 촬영본을 새로 추출·비교한 뒤 저장한 점수를 검증한다. [재빌드 점수 대조](final/rebuilt-verification.csv) · [과거 배포 EER과의 셀별 대조](final/dist-historical-parity.csv)',
        '','```cmd','python -B tools\\noisy_kisa\\dist_study.py verify','```'])
    sources=list((ROOT/'tools/noisy_kisa').glob('dist_*.py'))+[ROOT/'tools/noisy_kisa/dist_probe.cpp',PROTOCOL,OUT/'geometry-settings.json']
    save(OUT/'reproduction.csv',[dict(path=str(p.relative_to(ROOT)),sha256=sha(p)) for p in sources])
    (OUT/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('verified paired scores, source and protected hashes; report ready',flush=True)

if __name__=='__main__':report()
