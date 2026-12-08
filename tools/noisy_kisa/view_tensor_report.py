"""Re-read pair archives, reconstruct operating points, and report promotion decisions."""
from collections import Counter,defaultdict
from itertools import groupby
from zipfile import ZipFile,ZIP_DEFLATED
from view_tensor_stages import *

def archived_current():
    folder=HISTORY/'final'
    cells={(r['db'],r['split'],r['coefficients'],r['mode'],r['seed']):r for r in read(folder/'cells.csv')
           if r['arm']=='final' and r['direction']=='nn'}
    verified=[];remaining=cells.copy()
    for receipt in read(folder/'archives.csv'):
        path=folder/receipt['path'];digest=screen.audit_gz(path,int(receipt['rows']))
        assert digest['sha256']==receipt['sha256'] and digest['uncompressed_sha256']==receipt['uncompressed_sha256']
        with gzip.open(path,'rt',newline='') as f:
            fields=('db','split','coefficients','mode','seed')
            for key,group in groupby((r for r in csv.DictReader(f) if r['direction']=='nn'),key=lambda r:tuple(r[k] for k in fields)):
                rows=list(group);items=[]
                for r in rows:
                    i,j=[8*(int(r['finger_'+side])-101)+int(r['shot_'+side])-1 for side in ('a','b')]
                    assert i<j and (r['split']=='all-10' or i//8%2==j//8%2==0)
                    items.append((i,j,int(r['final']),int(r['fixed'])))
                assert len(items)==(3160 if key[1]=='all-10' else 780)
                old=remaining.pop(key)
                assert all(abs(float(old[k])-v)<1e-9 for k,v in counts(items).items())
                verified.append(dict(zip(fields,key),pairs=len(items),arm='final',source_sha256=digest['sha256'],eer_pct=old['eer_pct']))
    assert not remaining and len(verified)==279
    summary=[r for r in read(folder/'summary.csv') if r['arm']=='final']
    for r in summary:
        if r['db']=='macro':
            rr=[x for x in summary if x['db']!='macro' and (x['split'],x['coefficients'])==(r['split'],r['coefficients'])]
            calc={k:mean(float(x[k]) for x in rr) for k in ('clean','noise')}
        else:
            rr=[x for x in cells.values() if (x['db'],x['split'],x['coefficients'])==(r['db'],r['split'],r['coefficients'])]
            assert len(rr)==31
            calc={'clean':float(next(x['eer_pct'] for x in rr if x['mode']=='clean')),
                  'noise':mean(mean(float(x['eer_pct']) for x in rr if x['mode']==mode) for mode in banks.NOISE)}
        assert all(abs(float(r[k])-v)<1e-9 for k,v in calc.items())
    save(OUT/'current-archive-verification.csv',verified)
    return summary

def audit_dev():
    audit=[];focus=[]
    for file in sorted(OUT.glob('FVC*/*/archive.csv')):
        folder=file.parent;db=folder.parent.name;arm=folder.name
        got=read(file)[0];path=folder/got['path']
        assert screen.audit_gz(path,int(got['rows']))==dict(got,rows=int(got['rows']))
        keys=('mode','seed','direction','hold_a','hold_b')
        cells={tuple(r[k] for k in keys):r for r in read(folder/'cells.csv')}
        changed=0;fixed=0
        with gzip.open(path,'rt',newline='') as f:
            for key,group in groupby(csv.DictReader(f),key=lambda r:tuple(r[k] for k in keys)):
                rr=list(group);cell=cells.pop(key);items=[]
                assert len(rr)==120
                for r in rr:
                    a,i,b,j=[int(r[k]) for k in ('finger_a','shot_a','finger_b','shot_b')]
                    assert (a,i)<(b,j) and {a,b}<={int(r['hold_a']),int(r['hold_b'])}
                    ix,jx=8*(a-101)+i-1,8*(b-101)+j-1
                    cut=int(r['threshold']);score=int(r['score'])
                    assert abs(float(cell['fixed_threshold'])*1000-cut)<1e-8
                    items.append((ix,jx,score,cut))
                    old=bool(int(r['dist_accept']))==(a==b);new=bool(int(r['accept']))==(a==b)
                    changed+=old and not new;fixed+=new and not old
                    tracked=(db==DB[2] and ((a,b) in ((102,106),(104,108)) or a==b==106 and (i,j) in ((2,3),(2,5)))) or (
                        db==DB[1] and ((a,b)==(108,110) or a==b and a in (106,110)))
                    if tracked and arm in ('A','B') and r['direction']=='nn':
                        focus.append(dict(db=db,arm=arm,**{k:r[k] for k in keys+('finger_a','shot_a','finger_b','shot_b','dist','score','threshold',
                            'dist_accept','accept','dist_texture','texture','dist_minutiae','minutiae')},new_error=int(old and not new),recovered=int(new and not old)))
                assert all(abs(float(cell[k])-v)<1e-9 for k,v in counts(items).items()),(folder,key)
        assert not cells
        audit.append(dict(db=db,arm=arm,**got,new_errors_including_supplementary=changed,recovered_including_supplementary=fixed))
    save(OUT/'archive-audit.csv',audit)
    file=OUT/'focus-pairs.csv.gz'
    with gzip.open(file,'wt',newline='') as f:
        w=csv.DictWriter(f,focus[0]);w.writeheader();w.writerows(focus)
    save(OUT/'focus-archive.csv',[screen.audit_gz(file,len(focus))])
    return audit,focus

def report():
    lock=json.loads((OUT/'frozen.json').read_text())
    for r in read(OUT/'assets.csv'):assert sha(ROOT/r['path'])==r['sha256'],r['path']
    assert lock['selection_sha256']==sha(OUT/'selection.csv') and lock['protocol']==sha(PROTOCOL)
    audit,focus=audit_dev()
    rows=read(OUT/'selection.csv');gaps=[]
    lines=['# 배포 DLL 후속 실험','',f"기준은 현재 `dist/IndustryAlgorithm.dll` ({LOCK['dll']})이다. 이전 보고서에서 이 바이너리는 arm=final이다. "+
        '전 기능 해제 대조 빌드와 실제 배포본 각각에서 원본·양측 σ=40(13217)의 개발 촬영본을 직접 추출·비교했다. 세 DB 6셀·4,680쌍의 KISA 점수와 240개 템플릿 관측이 모두 일치했다. [파일 해시](assets.csv) · [대조 결과](off-parity.csv) · [사전 규약](protocol.json)','',
        '## 개발 결과','',
        '짝수 손가락 5개 중 두 개씩 보류한 10개 조합을 사용했다. 고정 운영 임계값은 각 조합의 나머지 세 손가락에 대한 현재 배포본 원본 점수에서 정했다. 새 보정기 학습은 없었다. 노이즈는 양측 6조건·2시드이며 건수는 원본을 포함한다. 개발 셀에서 고유 본인 쌍은 네 번, 타인 쌍은 한 번 평가됐다.','',
        '| DB·방식 | 원본 EER | 노이즈 평균 | 시드 13217 / 13219 | 오수락 / 오거부 |','|---|---:|---:|---:|---:|']
    for db,arms in [(DB[2],('release','center-normalized','A')),(DB[1],('release','B')),(DB[0],('release','AB-regression'))]:
        ref=read(OUT/db/'release/summary.csv')[0]
        for arm in arms:
            r=read(OUT/db/arm/'summary.csv')[0]
            lines.append(f"| {db[:7]} {arm} | {float(r['clean']):.3f}% | {float(r['noise']):.3f}% | {float(r['noise_13217']):.3f}% / {float(r['noise_13219']):.3f}% | {r['fa']} / {r['fr']} |")
            if arm in ('A','B'):
                gaps.append(dict(arm=arm,db=db,pass_gate=r['pass_gate'],reason=r['reason'],
                    **{k:float(r[k])-float(ref[k]) for k in ('clean','noise','noise_13217','noise_13219','fa','fr')}))
    save(OUT/'promotion-differences.csv',gaps)
    supplements=[]
    for db,arms in [(DB[2],('release','A')),(DB[1],('release','B')),(DB[0],('release','AB-regression'))]:
        for arm in arms:
            groups=defaultdict(list)
            for r in read(OUT/db/arm/'pooled.csv'):
                if r['direction']!='nn':groups[r['mode'],r['direction']].append(r)
            for (mode,d),rr in groups.items():
                supplements.append(dict(db=db,arm=arm,split='development',mode=mode,direction=d,seeds=len(rr),
                    eer_pct=mean(float(r['eer_pct']) for r in rr),fa=sum(int(r['fa']) for r in rr),fr=sum(int(r['fr']) for r in rr)))
    save(OUT/'development-supplementary.csv',supplements)
    for r in gaps:
        lines.append(f"\n{r['arm']} {'통과' if r['pass_gate']=='1' else '탈락'} · 원본 {r['clean']:+.3f}%p, 양측 노이즈 {r['noise']:+.3f}%p, 오수락 {r['fa']:+.0f}회, 오거부 {r['fr']:+.0f}회.")
    lines.extend(['','## FVC2004 위치 변화',''])
    sh=read(OUT/'A-clean-shot-errors.csv');pp=read(OUT/'A-clean-pair-sensitivity.csv')
    fr=[r for r in pp if r['base_fr']=='1'];hits=sum(r['high_a']=='1' or r['high_b']=='1' for r in fr)
    lines.append(f'중앙 위치의 40개 개발 원본 벡터는 모두 배포 템플릿과 바이트 단위로 일치했다. 좌우 3% 이동 전후 두 분기의 평균 코사인 손실이 큰 상위 10장에 닿는 원본 오거부는 5-ID 임계값 0.855에서 {hits}/{len(fr)}쌍이었다. 겹침은 연관성 진단이다. 학습이나 선별에는 사용하지 않았다.')
    for label,col in [('질감','texture'),('특징점','minutiae')]:
        vals=[float(r[k+'_'+col]) for r in sh for k in ('left','right')]
        norms=[float(r[col+'_center_norm']) for r in sh]
        lines.append(f'\n{label} 중앙 대비 좌우 뷰 코사인은 평균 {mean(vals):.4f}, 최솟값 {min(vals):.4f}였다. 원본 분기 노름은 {min(norms):.4f}~{max(norms):.4f}이며 풀링 후 각 촬영본의 중앙 분기 노름을 복원했다.')
    lines.extend(['','[촬영본과 오거부](A-clean-shot-errors.csv) · [분기·조건별 유사도](A-view-stability.csv) · [780쌍의 좌우 점수](A-clean-pair-sensitivity.csv) · [중앙/정규화 대조](A-center-parity.csv) · [구형·신형 템플릿 교차검증](A-template-compatibility.csv)','',
            '| 추적 대상 | 비교 관측 | 신규 오류 | 회복 |','|---|---:|---:|---:|'])
    for db,a,b,ij in [(DB[2],102,106,None),(DB[2],104,108,None),(DB[2],106,106,(2,3)),(DB[2],106,106,(2,5)),
                        (DB[1],108,110,None),(DB[1],106,106,None),(DB[1],110,110,None)]:
        take=[r for r in focus if (r['db'],int(r['finger_a']),int(r['finger_b']))==(db,a,b) and (not ij or tuple(int(r[k]) for k in ('shot_a','shot_b'))==ij)]
        suffix=f' 촬영 {ij[0]}–{ij[1]}' if ij else ''
        lines.append(f"| {db[:7]} {a}–{b}{suffix} | {len(take)} | {sum(r['new_error'] for r in take)} | {sum(r['recovered'] for r in take)} |")
    blocks=[r for r in read(OUT/'B-block-diagnostics.csv') if not r['mode'].startswith('rot')]
    n=sum(int(r['base_blocks']) for r in blocks)
    lines.extend(['','## FVC2002 방향 추정','',f"개발 원본·양측 노이즈 520장 관측에서 {n:,}개 블록을 처리했다. 적용 블록 마스크 차이는 0개였다. 처리 블록 기준 평균 방향 변화는 {sum(float(r['mean_angle_deg'])*int(r['base_blocks']) for r in blocks)/n:.2f}°, 배포 필터와 달라진 화소는 {sum(int(r['changed_pixels']) for r in blocks):,}개다.",'',
                  '| 조건 | 배포 → B EER | 오수락 | 오거부 |','|---|---:|---:|---:|'])
    for m,d in [('clean','nn'),('g40','nn'),('g40','enroll'),('g40','probe'),('mixed','nn')]:
        groups=[[x for x in read(OUT/DB[1]/arm/'pooled.csv') if (x['mode'],x['direction'])==(m,d)] for arm in ('release','B')]
        er=[mean(float(x['eer_pct']) for x in g) for g in groups]
        fa,fr=([sum(int(x[k]) for x in g) for g in groups] for k in ('fa','fr'))
        lines.append(f'| {m} {d} | {er[0]:.3f}% → {er[1]:.3f}% | {fa[0]} → {fa[1]} | {fr[0]} → {fr[1]} |')
    rr=read(OUT/'B-g40-mixed.csv')
    lines.extend(['',f"σ=40 회복 {sum(r['g40_result']=='recovered' for r in rr)}건, 혼합 신규 오류 {sum(r['mixed_result']=='new error' for r in rr)}건, 동일 촬영본·폴드·시드의 교집합 {sum(r['mixed_result']=='new error' and r['g40_result']=='recovered' for r in rr)}건이다. [적용 마스크·각도·화소](B-block-diagnostics.csv) · [쌍별 대조](B-g40-mixed.csv)",'',
                  '## FVC2000 분기 진단',''])
    six=read(OUT/'C-six-captures.csv');patterns=Counter(r['pattern'] for r in six)
    lines.append(f"개발 5-ID의 임계값 0.833에서 104–106의 오수락은 6건이었다. 모두 104번의 5번째 촬영본과 연결됐다. 각 분기 원본 임계값에서 양쪽 모두 높은 경우 {patterns['both']}건, 질감만 높은 경우 {patterns['texture']}건이었다. 다른 타인 손가락 쌍의 5-ID 원본 오수락은 0건이다. 과거 전경 마스크는 전체 10-ID 원본을 0.826%에서 1.057%로 악화시켰다. 다음 진단은 104_5와 같은 손가락의 나머지 일곱 촬영본에서 전경 경계·크기와 두 분기 내 일관성을 비교하는 것이다. 다른 개발 타인 쌍에서 같은 패턴이 재현되기 전에는 가중치 변경 근거가 약하다. [6건의 분포 백분위](C-six-captures.csv) · [폴드별 분기 임계값](C-branch-cells.csv) · [다른 쌍의 오류 유형](C-error-patterns.csv) · [공통 변경 실제 DLL 회귀](C-common-regression.csv)")
    noise_patterns=[r for r in read(OUT/'C-error-patterns.csv') if r['held'] and r['mode'] in banks.NOISE and r['direction']=='nn']
    other=sum(int(r['both']) for r in noise_patterns if (r['finger_a'],r['finger_b'])!=('104','106'))
    lines.append(f"\n두 손가락 보류 폴드의 양측 노이즈 12셀에서 두 분기가 모두 높은 오수락 {sum(int(r['both']) for r in noise_patterns)}회 중 다른 ID 조합은 {other}회였다. [등록·인증 한쪽 노이즈 및 회전 별도 집계](development-supplementary.csv)")
    lines.extend(['','## 장당 추출 시간 및 호환성','','Windows 네이티브 KISA_Enroll을 한 번 예열한 뒤 개발 40장에 각각 2회 호출했다. 읽기·DLL 로드는 시간에서 제외했다. p95는 80개 관측의 nearest-rank다.','',
                  '| DB·방식 | 조건 | 중앙값 | p95 | 템플릿 |','|---|---|---:|---:|---:|'])
    for r in read(OUT/'A-timing.csv')+read(OUT/'B-timing.csv'):
        lines.append(f"| {r['db'][:7]} {r['arm']} | {r['mode']} | {float(r['median_ms']):.1f} ms | {float(r['p95_ms']):.1f} ms | {r['bytes']} B |")
    if lock['dll']:
        import dist_report
        dist_report.OUT=OUT
        actual=dist_report.audit_final()
        dist_report.supplementary_tables(actual,lines)
        summary=[r for r in read(OUT/'final/summary.csv') if r['arm']=='final']
        src='이번 고정 후보 직접 KISA 채점(보류 93셀·72,540쌍, 전체 10-ID 293,880쌍)'
        assert sha(ROOT/lock['path'])==lock['dll']
    else:
        summary=archived_current()
        src='승격 후보 없음. 유지하는 현재 배포본의 기존 직접 검증 arm=final 재사용(보류 93셀·72,540쌍, 전체 10-ID 293,880쌍)'
    lines.extend(['','## 최종 판정','',src+'이다.','',
                  '| 모집단·계수 | DB | 원본 | 양측 노이즈 |','|---|---|---:|---:|'])
    targets=[]
    for r in summary:
        clean,noise=float(r['clean']),float(r['noise'])
        lines.append(f"| {r['split']} / {r['coefficients']} | {r['db']} | {clean:.3f}% | {noise:.3f}% |")
        if r['db']=='macro':
            targets.append(dict(**r,provenance=src,clean_pass=int(clean<.5),noise_pass=int(noise<1.5),
                                clean_gap_pp=max(clean-.5,0),noise_gap_pp=max(noise-1.5,0)))
            lines.append(f"| 목표선과의 차이 | 평균 | {clean-.5:+.3f}%p | {noise-1.5:+.3f}%p |")
    save(OUT/'targets.csv',targets)
    if not lock['dll']:
        lines.append('\n현재 DLL의 이전 촬영본별 압축 점수를 다시 열어 해시·행 수를 검사하고, 세 모집단의 279개 셀 지표와 동일 가중 평균을 재계산했다. 공용 빌드 폴더의 마지막 DLL은 FVC2000 공통 코드 회귀 시험용 A+B 빌드다. [보존 점수 독립 검증](current-archive-verification.csv)')
    if lock['dll']:
        cells=read(OUT/'final/summary.csv')
        reference={(r['split'],r['coefficients'],r['db']):r for r in cells if r['arm']=='dist'}
        refhistory={(r['split'],r['coefficients'],r['db']):r for r in read(HISTORY/'final/summary.csv') if r['arm']=='final'}
        diffs=[]
        for r in summary:
            key=r['split'],r['coefficients'],r['db']
            prev=reference[key]
            assert all(abs(float(refhistory[key][k])-float(prev[k]))<1e-9 for k in ('clean','noise'))
            diffs.append(dict(split=key[0],coefficients=key[1],db=key[2],dist_clean=prev['clean'],dist_noise=prev['noise'],
                              final_clean=r['clean'],final_noise=r['noise'],clean_change_pp=float(r['clean'])-float(prev['clean']),
                              noise_change_pp=float(r['noise'])-float(prev['noise'])))
        save(OUT/'final/dist-comparison.csv',diffs)
        lines.append('\n[현재 배포본 대비 DB별·모집단별 최종 변화](final/dist-comparison.csv)')
    dll=ROOT/lock['path'] if lock['dll'] else DEPLOYED
    lines.extend(['',f'검증 결과에 해당하는 DLL은 `{dll.relative_to(ROOT)}`이며 런타임은 `{dll.with_name("onnxruntime.dll").relative_to(ROOT)}`이다. 보류 계수 결과는 같은 추출기와 별도의 보류 비교기를 조합했다. 실제 패키지 계수에는 과거 평가 ID가 포함된다. 공통 백본은 원본 240장을 사용했고 홀수 ID 역시 이전 평가에 사용됐다. 이 결론은 세 DB에 한정된다.','',
        '## 기록 및 명령','','배포 개발 점수와 임베딩은 바이너리·입력·촬영본·분기 계수가 일치하는 이전 combined 캐시를 재사용했다. A는 실측한 세 위치 벡터를 오프라인으로 풀링하고 실제 KISA로 채점했다. B·공통 회귀는 실험 DLL을 직접 실행했다. 한쪽 σ=40과 인증 회전 0°, ±5°, ±10°, ±15°는 각 DB/방식 폴더의 pooled.csv 및 cells.csv에서 방향별로 확인할 수 있다. 쌍별 점수는 동일 폴더의 pairs.csv.gz에 있다. 픽셀 변형은 메모리에서 수행했다. [후보별 차이](promotion-differences.csv) · [압축본 행 수·해시](archive-audit.csv) · [추적 촬영본](focus-pairs.csv.gz) · [공통 소스 변경](source-changes.patch) · [재현 입력 해시](reproduction.csv) · [목표 격차](targets.csv)','',
        '저장소 루트의 Windows 명령 프롬프트에서 실행한 순서다. 마지막 명령은 저장한 결과의 독립 재검증이다. 인수 없이 실행하면 같은 단계를 연이어 수행한다.','',
        '```cmd','python -B tools\\noisy_kisa\\view_tensor_run.py baseline','python -B tools\\noisy_kisa\\view_tensor_run.py views','python -B tools\\noisy_kisa\\view_tensor_run.py after-views','python -B tools\\noisy_kisa\\view_tensor_run.py report','```'])
    files=sorted(CODE.glob('*.h'))+sorted(CODE.glob('*.py'))+sorted(CODE.glob('*.cpp'))+sorted(CODE.parent.glob('view_tensor_*.py'))+[PROTOCOL,HISTORY/'build-sources.zip',OUT/'source-changes.patch',PROBE]
    files += [CODE.parent/name for name in ('goal_banks.py','dist_run.py','dist_screen.py','dist_final_run.py','dist_report.py',
                                           'development_pair_coverage.py','goal_native.cpp','goal_score.py')]
    save(OUT/'reproduction.csv',[dict(path=str(p.relative_to(ROOT)),sha256=sha(p)) for p in files])
    (OUT/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('Verified all development pair archives and wrote report',flush=True)
