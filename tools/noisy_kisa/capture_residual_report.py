"""Check recorded pair evidence and generate the Korean deployment review."""
import csv
import gzip
from collections import Counter,defaultdict
from statistics import mean

from capture_residual_build import (BUILD,CFG,CODE,DB,DIST,FINAL,GATE,HEADER,LAST,LIB,LOCK,MODEL,OUT,PREVIOUS,ROOT,SENSOR,WORK,
                                    data,read,save,sha)
from dist_screen import audit_gz,counts
from goal_banks import EVEN,input_rows


def input_audit():
    records=[]
    for r in read(GATE/'banks.csv')+read(GATE/'rotation-banks.csv'):
        db,m,s=(r['db'],r['mode'],int(r['seed'])) if 'db' in r else (SENSOR,'rot'+r['angle'],0)
        manifest,images=input_rows(db,m,s)
        selected=[x for x in images if int(x['finger']) in CFG['dev_ids']]
        p=ROOT/r['bank']
        receipt=data(p.with_suffix('.json'))
        assert receipt['sha256']==sha(p)==r['sha256']
        expected=[x['tiff_sha256'] for x in selected]
        assert all(sha(ROOT/x['path'])==h for x,h in zip(selected,expected))
        assert receipt['identity'][1:5]==[db,m,s,EVEN] and receipt['identity'][-1]==expected
        assert receipt['identity'][0][-1]==sha(manifest)
        records.append(dict(db=db,mode=m,seed=s,uses='training' if s==13513 else 'development',
            images=len(selected),manifest=str(manifest.relative_to(ROOT)),manifest_sha256=sha(manifest),bank_sha256=r['original_sha256'],
            tagged_bank_sha256=r['sha256']))
    save(OUT/'development-inputs.csv',records)


def development_audit():
    for receipt in read(OUT/'archives.csv'):
        assert {k:str(v) for k,v in audit_gz(OUT/receipt['path'],int(receipt['rows'])).items()}==receipt
    groups=defaultdict(list);finger=defaultdict(Counter);conditions=defaultdict(list)
    with gzip.open(OUT/'development-pairs.csv.gz','rt',newline='') as f:
        for r in csv.DictReader(f):
            key=tuple(r[k] for k in ('arm','mode','seed','direction','hold_a','hold_b'))
            a,b,i,j=(int(r[k]) for k in ('finger_a','finger_b','shot_a','shot_b'))
            before,after,cut=(int(r[k]) for k in ('dist','score','cutoff'))
            groups[key].append(((a-101)*8+i-1,(b-101)*8+j-1,after,cut))
            if r['direction']=='both' and r['arm'] in ('half','pair'):
                for subject in {a,b}:
                    stats=finger[r['arm'],subject]
                    if a==b:
                        stats['genuine']+=1;stats['baseline_fr']+=before<cut;stats['fr']+=after<cut
                    else:
                        stats['impostor']+=1;stats['baseline_fa']+=before>=cut;stats['fa']+=after>=cut
    pooled=defaultdict(list)
    for r in read(OUT/'cells.csv'):
        key=tuple(r[k] for k in ('arm','mode','seed','direction','hold_a','hold_b'))
        obs=groups.pop(key)
        assert len(obs)==len({(i,j) for i,j,_,_ in obs})==120
        assert all(abs(float(r[k])-v)<1e-10 for k,v in counts(obs).items())
        pooled[key[:4]].extend(obs)
    assert not groups
    for r in read(OUT/'pooled.csv'):
        key=tuple(r[k] for k in ('arm','mode','seed','direction'))
        obs=pooled.pop(key)
        assert len(obs)==1200 and all(abs(float(r[k])-v)<1e-10 for k,v in counts(obs).items())
        conditions[r['arm'],r['mode'],r['direction']].append(r)
    assert not pooled
    summary=[]
    for (arm,m,d),sub in conditions.items():
        summary.append(dict(arm=arm,mode=m,direction=d,eer_pct=mean(float(r['eer_pct']) for r in sub),
            fa=sum(int(r['fa']) for r in sub),fr=sum(int(r['fr']) for r in sub)))
    save(OUT/'condition-summary.csv',summary)
    save(OUT/'by-development-finger.csv',[dict(arm=arm,finger=f,**c,delta_fa=c['fa']-c['baseline_fa'],delta_fr=c['fr']-c['baseline_fr'])
        for (arm,f),c in sorted(finger.items())])
    return summary


def trim():
    files=[BUILD/'CMakeFiles/IndustryAlgorithm.dir'/n for n in ('deepprint_model.rc.obj','objects.a')]
    if FINAL.is_file():
        files.extend(p for p in [LIB,LIB.with_name('onnxruntime.dll')] if p.is_file() and sha(p)==sha(FINAL.with_name(p.name)))
    records=[]
    for p in files:
        assert WORK.resolve() in p.resolve().parents and p.absolute()==p.resolve()
        if p.is_file():records.append(dict(path=str(p.relative_to(ROOT)),size=p.stat().st_size,sha256=sha(p)))
    if records:
        save(OUT/'build-intermediates.csv',records)
        for r in records:
            p=ROOT/r['path'];assert sha(p)==r['sha256'];p.unlink()


def compare_previous_strength():
    previous=LAST/(SENSOR+'-final-pairs.csv.gz')
    receipt=next(r for r in read(LAST/'final-archive-audit.csv') if r['path']==previous.name)
    assert {k:str(v) for k,v in audit_gz(previous,int(receipt['rows'])).items()}==receipt
    def records(path,threshold):
        with gzip.open(path,'rt',newline='') as f:
            for r in csv.DictReader(f):
                if (r['split'],r['coefficients'],r['direction'])==('held-5','package','both'):
                    key=tuple(r[k] for k in ('mode','seed','finger_a','shot_a','finger_b','shot_b'))
                    yield key,(int(r['dist']),int(r['final']),int(r[threshold]))
    old=dict(records(previous,'cutoff'))
    changed=defaultdict(Counter)
    for key,(base,half,cut) in records(OUT/(SENSOR+'-pairs.csv.gz'),'cutoff'):
        base100,full,op=old.pop(key);assert base==base100 and cut==op
        q=changed[key[:2]];q['pairs']+=1
        if (half>=cut)!=(full>=cut):
            same=key[2]==key[4]
            outcome=('recovered_' if (half>=cut)==same else 'new_')+('fr' if same else 'fa')
            q[outcome]+=1
    assert not old and sum(c['pairs'] for c in changed.values())==24180
    save(OUT/'held-strength-comparison.csv',[dict(mode=m,seed=s,**{k:c[k] for k in ('pairs','new_fa','recovered_fa','new_fr','recovered_fr')})
        for (m,s),c in changed.items()])


def report():
    decision=data(OUT/'decision.json');winner=decision['winner']
    assert sha(DIST)==CFG['dist'] and sha(PREVIOUS)==CFG['previous'] and sha(DIST.with_name('onnxruntime.dll'))==LOCK['runtime']
    assert decision['selection']==sha(OUT/'selection.csv') and decision['protocol']==sha(OUT/'protocol.json')
    input_audit()
    condition=development_audit();sel=read(OUT/'selection.csv')
    if winner:
        from capture_residual_final import audit_final
        audit_final()
        if winner=='half':compare_previous_strength()
        summaries=read(OUT/'final-summary.csv')
    else:
        summaries=[r for r in read(LAST/'final-summary.csv') if r['arm']=='dist']
        save(OUT/'deployed-reference.csv',summaries)
    use='final' if winner else 'dist'
    names={'dist':'배포본 · 0%','full':'직전 규칙 · 100%','half':'A · 50% 복원','pair':'B · 다른 촬영본 학습'}
    lines=['# FVC2004 복원 강도와 다른 촬영본을 활용한 보정','',
           ('최종 검증 후보는 '+names[winner]+'다.' if winner else '두 후보 모두 개발 승격 기준에서 탈락했다. 현재 배포본을 유지한다.'),
           '','## 개발 평가','',
           '| 방법 | 원본 EER | 양측 6조건 | 시드 13217 / 13219 | 고정점 오수락 / 오거부 |',
           '|---|---:|---:|---:|---:|']
    for r in sel:
        lines.append(f"| {names[r['arm']]} | {float(r['clean']):.4f}% | {float(r['noise']):.4f}% | {float(r['noise_13217']):.4f}% / {float(r['noise_13219']):.4f}% | {r['fa']} / {r['fr']} |")
    base=sel[0]
    lines+=['','각 폴드는 학습 손가락 3개와 검증 손가락 2개다. 본인 촬영본 쌍은 서로 다른 학습 집합에서 최대 네 번 등장한다. 운영 임계값은 학습 측 원본의 배포본 점수에서 정했고 동점은 수락했다. EER은 조건·시드별로 폴드 예측을 합쳐 계산했다. [프로토콜](protocol.json) · [셀별 지표·두 임계값](cells.csv) · [시드별 EER](pooled.csv) · [승격 여부](selection.csv)','']
    for r in sel[2:]:
        diffs=', '.join(f"{title} {float(r[k])-float(base[k]):+.4f}%p" for k,title in [('clean','원본'),('noise_13217','시드 13217'),('noise_13219','시드 13219')])
        verdict='통과' if int(r['passed']) else '탈락 ('+r['reason']+')'
        lines.append(f"- {names[r['arm']]}는 {verdict}. 배포 대비 {diffs}, 오수락 {int(r['fa'])-int(base['fa']):+d}건, 오거부 {int(r['fr'])-int(base['fr']):+d}건.")
    lines+=['','A는 보정 전후 특징 벡터의 차이에 0.5를 곱한 후 배포 계수와 분기 제한을 적용했다. B는 배포 계수 다음에 분기별 랭크 4 잔차를 적용했다. 각 학습 손가락에서 모든 촬영 번호의 원본·시드 13513의 여섯 변형을 사용했다. 1스텝당 54개 삼중쌍, 120스텝으로 총 6,480개 삼중쌍 관측을 학습했다. 임의로 고른 다른 촬영본의 본인과 타인을 비교하는 마진 손실, 고정 투영 기저, 0으로 초기화한 출력 계수, L2 규제를 사용했다. 모든 개발 폴드의 학습 ID·계수 해시와 손실은 저장했다. [학습 기록](training.csv) · [스텝별 손실](training-loss.csv)',
        '','| FVC2004 개발 조건 | 배포 EER | 100% | 50% | 다른 촬영본 학습 |','|---|---:|---:|---:|---:|']
    for m,d in [('g40','both'),('mixed','both'),('speckle','both'),('impulse','both'),('g40','enroll'),('g40','probe')]:
        values=[next(r for r in condition if (r['arm'],r['mode'],r['direction'])==(a,m,d)) for a in names]
        lines.append(f'| {m} · {d} | '+' | '.join(f"{v['eer_pct']:.4f}%" for v in values)+' |')
    lines+=['','조건별 신규·회복 오류는 촬영 번호와 복원 전후 분기 점수를 포함한다. 손가락별 표의 타인 쌍은 두 손가락에 각각 귀속한다. [조건·회전 결과](condition-summary.csv) · [손가락별 운영점](by-development-finger.csv) · [조건·쌍별 오류 변화](changed-fingers.csv) · [판정이 바뀐 촬영본](development-changed.csv.gz) · [압축 행 수·해시](archives.csv)']
    for arm in ('half','pair'):
        rows=[r for r in read(OUT/'by-development-finger.csv') if r['arm']==arm]
        lines+=['',names[arm]+'의 손가락별 오거부 변화는 '+', '.join(f"{r['finger']}번 {int(r['delta_fr']):+d}건" for r in rows)+'이다.']
    lines+=['','A의 양측 σ=40에서는 배포 오거부 5건을 회복했으나 8건이 새로 발생했고, 오수락 2건을 회복했다. 양측 혼합에서는 오거부 6건을 회복하고 1건이 생겼다. 원본과 양측 6조건 전체에서 신규 타인 오수락은 0건이었다. B는 두 개발 시드 모두에서 노이즈 EER이 상승했다. 고정 운영점에서는 108번 본인 오거부가 1건 줄었지만 110번에서 7건 늘었다. [개발 입력·시드·해시](development-inputs.csv)']
    reg=read(OUT/'regression.csv');compat=read(OUT/'compatibility.csv')
    assert all(int(r['differences'])==0 for r in reg+compat)
    lines+=['','## 기준·회귀 검증','',
        '기능 해제 빌드와 dist에 세 DB의 개발 원본·양측 σ=40을 입력해 240개 템플릿과 4,680개 점수가 일치함을 확인했다. 0%·100%·B 영행렬은 각각 배포본·직전 폴드 기록·배포본을 재현했다. 직전 고정 바이너리도 개발 5-ID의 13개 셀에서 검증했다. 네 설정의 실제 KISA 점수 115,200건을 별도 벡터 계산과 대조했다. [기준 자산 해시](assets.csv) · [기능 해제 대조](off-parity.csv) · [0·100% 및 B 영행렬](control-parity.csv)',
        '',f"후보 각각에서 FVC2000·2002의 개발 원본과 양측 6조건 {sum(int(r['pairs']) for r in reg if r['arm']=='half' and r['left']==r['right']):,}쌍, 교차 센서 양방향 {sum(int(r['pairs']) for r in reg if r['arm']=='half' and r['left']!=r['right']):,}쌍의 실제 점수가 배포본과 일치했다. 기존·새 템플릿의 양방향 비교도 후보별 {sum(int(r['pairs']) for r in compat if r['arm']=='half'):,}건이 독립 계산과 일치했다. [다른 센서 회귀](regression.csv) · [양방향 호환성](compatibility.csv)",
        '','## 목표와 보류 결과','']
    if not winner:lines.append('새 보류 채점은 수행하지 않았다. 아래는 직전 검증의 현재 배포본 점수에서 가져온 비교 기준이다. [재사용한 결과](deployed-reference.csv)')
    else:lines.append('동결 후 직접 측정한 결과와 배포 비교는 최종 결과표에 담았다. [최종 집계](final-summary.csv) · [조건별 운영점과 EER](final-cells.csv) · [보류 직접 채점](held-score-audit.csv)')
    for split,coef,title,name in [('held-5','package','보류 5-ID · 배포 계수','held-package'),
                                ('all-10','package','전체 10-ID · 배포 계수','all10-package'),
                                ('held-5','fair','보류 5-ID · 보류 제외 센서 계수','held-fair')]:
        group=[r for r in summaries if (r['split'],r['coefficients'])==(split,coef)]
        save(OUT/(name+'-summary.csv'),group)
        lines+=['','### '+title,'','| DB | 원본 EER · 배포 → 후보 | 양측 노이즈 EER · 배포 → 후보 | 오수락 · 배포 → 후보 | 오거부 · 배포 → 후보 |','|---|---:|---:|---:|---:|']
        for r in (v for v in group if v['arm']==use):
            b=next(v for v in group if v['db']==r['db'] and v['arm']=='dist')
            lines.append(f"| {r['db']} | {float(b['clean']):.4f}% → {float(r['clean']):.4f}% | {float(b['noise']):.4f}% → {float(r['noise']):.4f}% | {b['fa']} → {r['fa']} | {b['fr']} → {r['fr']} |")
    r=next(r for r in summaries if (r['arm'],r['db'],r['split'],r['coefficients'])==(use,'macro','held-5','package'))
    for k,title,target in [('clean','원본',.5),('noise','양측 노이즈',1.5)]:
        diff=float(r[k])-target
        lines+=['', f'{title} 목표 {target:.1f}% 미만은 '+(f'미달이며 목표선까지 {diff:.4f}%p다.' if diff>=0 else f'달성했으며 목표선보다 {-diff:.4f}%p 낮다.')]
    if winner:
        old=next(x for x in summaries if (x['arm'],x['db'],x['split'],x['coefficients'])==('dist','macro','held-5','package'))
        locked=data(OUT/'frozen.json')
        if winner=='half':
            lines+=['',f"개발 5-ID로 복원 행렬을 다시 추정해 직전 100% 계수와 해시가 같음을 확인했다. 잡음 지표 {locked['cut']} 이상에서 복원을 적용했다. 최종 FVC2004 배포 계수 운영 임계값은 {locked['operating'][SENSOR]['package']/1000:.3f}이다. [동결 전 개발 대조](frozen-development-parity.csv)"]
        lines+=['',f"배포 계수·보류 5-ID 고정 운영점에서 오수락은 {old['fa']} → {r['fa']}, 오거부는 {old['fr']} → {r['fr']}이다. [최종 변화](final-error-shifts.csv) · [별도 방향·각도·조건 결과](final-conditions.csv)",
            '','### FVC2004에서 복원 강도를 바꾼 효과','',
            '| 보류 5-ID · 배포 계수 | 원본 EER | 양측 6조건 EER | 고정점 오수락 | 고정점 오거부 |','|---|---:|---:|---:|---:|']
        reused=read(LAST/'final-summary.csv')
        assert data(LAST/'frozen.json')['operating']==data(OUT/'frozen.json')['operating']
        for name,source,tag in [('배포 0%',summaries,'dist'),('직전 100% · 기존 기록',reused,'final'),('이번 후보',summaries,'final')]:
            val=next(x for x in source if (x['arm'],x['db'],x['split'],x['coefficients'])==(tag,SENSOR,'held-5','package'))
            lines.append(f"| {name} | {float(val['clean']):.4f}% | {float(val['noise']):.4f}% | {val['fa']} | {val['fr']} |")
        if winner=='half':
            changes=read(OUT/'held-strength-comparison.csv')
            statements=[f"{txt} {sum(int(x[k]) for x in changes)}건" for k,txt in [('new_fa','신규 오수락'),('recovered_fa','회복 오수락'),('new_fr','신규 오거부'),('recovered_fr','회복 오거부')]]
            lines+=['','100%에서 50%로 줄였을 때 같은 보류 24,180쌍에서 '+', '.join(statements)+'이었다. [강도별 판정 변화](held-strength-comparison.csv)']
        sub=read(OUT/'final-conditions.csv')
        lines+=['','| 양측 조건 | 배포 → 후보 EER | 배포 → 후보 오수락 | 배포 → 후보 오거부 |','|---|---:|---:|---:|']
        for m in ('clean','g5','g20','g40','impulse','speckle','mixed'):
            a,b=[next(x for x in sub if (x['db'],x['coefficients'],x['arm'],x['direction'],x['mode'])==(SENSOR,'package',tag,'both',m))
                 for tag in ('dist','final')]
            lines.append(f"| {m} | {float(a['eer_pct']):.4f}% → {float(b['eer_pct']):.4f}% | {a['fa']} → {b['fa']} | {a['fr']} → {b['fr']} |")
        for name,title,roles in [('one-sided','한쪽 σ=40',[('g40','enroll'),('g40','probe')]),
                               ('rotation','인증 영상 회전',[(f'rot{a}','probe') for a in (-15,-10,-5,0,5,10,15)])]:
            keep=[x for x in sub if (x['mode'],x['direction']) in roles]
            save(OUT/(name+'.csv'),keep)
            lines+=['','### FVC2004 보류 · '+title,'','| 조건 | 배포 EER | 후보 EER | 배포 → 후보 오수락 | 배포 → 후보 오거부 |','|---|---:|---:|---:|---:|']
            for m,direction in roles:
                a,b=[next(x for x in keep if (x['db'],x['coefficients'],x['arm'],x['direction'],x['mode'])==(SENSOR,'package',tag,direction,m)) for tag in ('dist','final')]
                label=('등록만' if direction=='enroll' else '인증만') if name=='one-sided' else m[3:]+'°'
                lines.append(f"| {label} | {float(a['eer_pct']):.4f}% | {float(b['eer_pct']):.4f}% | {a['fa']} → {b['fa']} | {a['fr']} → {b['fr']} |")
            lines+=['',f"[세 DB의 {title} 결과]({name}.csv)"]
        lines+=['','양측 σ=40에서 EER은 낮아졌지만 배포 원본에서 정한 운영점의 오거부는 8건 늘었다. 혼합에서도 오거부가 1건 늘었다. 개발에서 통과한 오류 감소가 보류 손가락에서는 반복되지 않아 현재 배포본 유지를 권한다. 최종 결과로 후보를 다시 고르지 않았다. [보류 촬영본별 변경 점수](FVC2004_DB1_B-changed.csv.gz)',
           '','보류 주 지표는 고정 DLL로 각 셀의 TIFF를 직접 추출·비교한 72,540쌍이다. 같은 DLL로 해시가 일치하는 템플릿을 다시 채점한 결과와 쌍 단위로 대조했다. 전체 10-ID 및 보조 조건의 패키지 점수는 검증한 입력 템플릿을 재사용해 고정 DLL로 직접 채점했다. FVC2000과 FVC2002에서는 각 DB의 보류 24,180쌍과 전체 10-ID 97,960쌍 모두 배포본과 점수가 같았다. fair 결과는 기존 보류 전용 센서 계수를 적용한 분기 벡터에 동일한 동결 규칙을 적용해 별도 계산했다. fair의 배포 기준은 기존 보류 DLL로 직접 재채점했다. [보류 센서 계수](held-calibrators.csv) · [최종 입력](final-inputs.csv) · [압축 점수 검증](final-archives.csv) · [동결한 소스·계수·운영점](frozen.json)']
    lines+=['','과거 배포 계수 학습에는 평가 ID가 포함됐고, 공통 백본은 원본 240장을 사용했다. fair는 센서 계수 학습에서 보류 ID를 제외한 별도 결과다. 기존 보류 ID의 과거 평가 이력이 있으며 결과의 적용 범위는 기존 세 DB다.',
        '','## 산출물과 Windows 명령 프롬프트 재현','']
    binary=FINAL if winner else LIB
    assert sha(binary)==data(OUT/('frozen-build.json' if winner else 'development-build.json'))['dll']
    lines += [f"{'고정 후보' if winner else '폴드 설정을 주입하는 개발 검증용'} DLL은 `{binary}`, 런타임은 `{binary.with_name('onnxruntime.dll')}`이다. DLL SHA-256은 `{sha(binary)}`다. [원시 쌍별 점수](development-pairs.csv.gz) · [빌드 옵션](development-build.json) · [재현 파일 해시](reproduction.csv)",
        '','저장소 루트에서 아래 명령을 순서대로 실행한다. 기존 입력과 해시가 확인된 배포 추출 캐시를 재사용한다.','','```bat',
        'python -B -u tools\\noisy_kisa\\capture_residual_build.py off',
        'python -B -u tools\\noisy_kisa\\capture_residual_build.py development',
        'python -B -u tools\\noisy_kisa\\capture_residual_dev.py']
    if winner:lines+=['python -B -u tools\\noisy_kisa\\capture_residual_freeze.py',
                     'python -B -u tools\\noisy_kisa\\capture_residual_held.py',
                     'python -B -u tools\\noisy_kisa\\capture_residual_final.py']
    lines+=['python -B -u tools\\noisy_kisa\\capture_residual_report.py','```','']
    assets=[DIST,PREVIOUS,binary,binary.with_name('onnxruntime.dll'),MODEL,HEADER,OUT/'protocol.json',OUT/'decision.json',
            *sorted(CODE.glob('capture_residual*.py')),CODE/'capture_rank.cpp',WORK/'capture-rank.dll']
    save(OUT/'reproduction.csv',[dict(path=str(p.relative_to(ROOT)),sha256=sha(p),bytes=p.stat().st_size) for p in assets])
    (OUT/'README.md').write_text('\n'.join(lines),encoding='utf-8')
    trim()
    print('Verified pair archives and protected binaries; report written.')


if __name__=='__main__':report()
