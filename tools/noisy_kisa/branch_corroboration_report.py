"""Reaggregate the pair archives and cross-check independently extracted held scores."""
import csv
import gzip
import hashlib
import math
import statistics
import struct
import time
from collections import Counter,defaultdict
from itertools import combinations
from zipfile import ZipFile,ZIP_DEFLATED

from branch_corroboration import CONFIG,DB,GATE,OUT,ROOT,fuse,read,save,sha
from branch_corroboration_native import BUILD,CODE,DIST,FINAL,HEADER,HISTORY,LOCK,MAT,MODEL,WORK,data
from dist_screen import audit_gz,counts
from noise_gate_screen import compare_raw,matcher,payload


def audit():
    cells=read(OUT/'final-cells.csv')
    fresh={(r['db'],r['mode'],r['seed']):r for r in read(OUT/'direct-held.csv')}
    checked=[];changes=defaultdict(Counter);changed_captures=[]
    for receipt in read(OUT/'final-archive-audit.csv'):
        p=OUT/receipt['path']
        assert {k:str(v) for k,v in audit_gz(p,int(receipt['rows'])).items()}==receipt
        groups=defaultdict(list)
        with gzip.open(p,'rt',newline='') as f:
            for r in csv.DictReader(f):
                key=tuple(r[k] for k in ('db','split','coefficients','mode','seed','direction'))
                i=(int(r['finger_a'])-101)*8+int(r['shot_a'])-1
                j=(int(r['finger_b'])-101)*8+int(r['shot_b'])-1
                cut=int(r['cutoff']);a,b=int(r['dist']),int(r['final'])
                assert i<j and (a>=cut)==int(r['dist_accept']) and (b>=cut)==int(r['final_accept'])
                groups[key].append((i,j,a,b,cut))
                if (key[0],key[1],key[2],key[5])==(DB,'held-5','package','both') and (a>=cut)!=(b>=cut):
                    same=i//8==j//8
                    outcome=('recovered_' if (b>=cut)==same else 'new_')+('fr' if same else 'fa')
                    v=changes[key[3],r['finger_a'],r['finger_b']]
                    v[outcome]+=1
                    restored=fuse(float(r['t1']),float(r['m1']))
                    if outcome=='new_fr' and restored>=cut:
                        v['new_fr_crossed_due_to_minutiae_limit']+=1
                    changed_captures.append(dict(**r,outcome=outcome,score_before_minutiae_limit=restored))
        for key,items in groups.items():
            db,split,coef,m,s,d=key
            assert len(items)==len({(i,j) for i,j,*_ in items})==(3160 if split=='all-10' else 780)
            matches=[r for r in cells if tuple(r[k] for k in ('db','split','coefficients','mode','seed','direction'))==key]
            assert len(matches)==2
            for r in matches:
                sample=[(i,j,a if r['arm']=='dist' else b,cut) for i,j,a,b,cut in items]
                assert all(abs(float(r[k])-v)<1e-10 for k,v in counts(sample).items())
            if (split,coef,d)==('held-5','package','both'):
                digest=hashlib.sha256()
                for i,j,_,b,_ in sorted(items):digest.update(struct.pack('<BBH',i,j,b))
                verified=fresh.pop((db,m,s))
                assert verified['score_sha256']==digest.hexdigest()
                checked.append(dict(db=db,mode=m,seed=s,pairs=len(items),differences=0,score_sha256=digest.hexdigest()))
    assert not fresh and len(checked)==93 and sum(r['pairs'] for r in checked)==72540
    save(OUT/'held-score-audit.csv',checked)
    keys=('new_fr','recovered_fr','new_fa','recovered_fa','new_fr_crossed_due_to_minutiae_limit')
    save(OUT/'held-fvc2004-changed-fingers.csv',[dict(mode=m,finger_a=a,finger_b=b,**{k:v[k] for k in keys})
        for (m,a,b),v in sorted(changes.items())])
    save(OUT/'held-fvc2004-changed-captures.csv',changed_captures)
    supplementary=[]
    groups=defaultdict(list)
    for r in cells:
        if r['db']==DB and (r['split'],r['coefficients'])==('held-5','package'):
            groups[r['mode'],r['direction'],r['arm']].append(r)
    for (mode,direction,arm),sub in groups.items():
        supplementary.append(dict(mode=mode,direction=direction,arm=arm,
            eer=statistics.mean(float(r['eer_pct']) for r in sub),fa=sum(int(r['fa']) for r in sub),fr=sum(int(r['fr']) for r in sub)))
    save(OUT/'held-fvc2004-conditions.csv',supplementary)
    seeds=[]
    for seed in CONFIG['final_seeds']:
        selected=[r for r in cells if (r['db'],r['split'],r['coefficients'],r['direction'],r['seed'])==
                  (DB,'held-5','package','both',str(seed))]
        assert len(selected)==12
        a,b=[statistics.mean(float(r['eer_pct']) for r in selected if r['arm']==arm) for arm in ('dist','final')]
        seeds.append(dict(seed=seed,dist=a,candidate=b,delta_pp=b-a))
    save(OUT/'held-fvc2004-seeds.csv',seeds)
    return supplementary


def timing():
    refs=read(OUT/'final-inputs.csv')
    records=[]
    for m,s in [('clean',0),('g40',10501)]:
        r=next(x for x in refs if (x['db'],x['mode'],int(x['seed']))==(DB,m,s))
        samples={'dist':(matcher(DIST),payload(ROOT/r['original'])),'final':(matcher(FINAL),payload(ROOT/r['bank']))}
        durations=defaultdict(list)
        for turn in range(7):
            for label in (('dist','final') if turn%2==0 else ('final','dist')):
                dll,frames=samples[label]
                for i,j in combinations(sorted(i for i in frames if 101+i//8 in CONFIG['final_ids']),2):
                    t=time.perf_counter_ns()
                    compare_raw(dll.KISA_Compare,frames[i],frames[j])
                    elapsed=(time.perf_counter_ns()-t)/1000
                    if turn:durations[label].append(elapsed)
        for label,values in durations.items():
            values.sort();records.append(dict(db=DB,mode=m,seed=s,arm=label,comparisons=len(values),
                median_us=statistics.median(values),p95_us=values[math.ceil(.95*len(values))-1],
                method='single-threaded wall time per KISA_Compare including identical ctypes wrapper; one warmup and six timed passes'))
    save(OUT/'compare-timing.csv',records)
    return records


def compact_build():
    # Keep the frozen package, remove only its verified copies and regenerable linker objects.
    records=[]
    paths=[BUILD/'CMakeFiles/IndustryAlgorithm.dir'/n for n in ('deepprint_model.rc.obj','objects.a')]
    for name in (FINAL.name,'onnxruntime.dll'):
        duplicate=BUILD/name
        if duplicate.is_file() and sha(duplicate)==sha(FINAL.with_name(name)):paths.append(duplicate)
    for p in paths:
        assert p.absolute()==p.resolve() and WORK.resolve() in p.resolve().parents
        if p.is_file():records.append(dict(path=str(p.relative_to(ROOT)),bytes=p.stat().st_size,sha256=sha(p)))
    if records:
        save(OUT/'build-intermediates.csv',records)
        for r in records:
            p=ROOT/r['path'];assert sha(p)==r['sha256'];p.unlink()


def archive_source():
    build=data(OUT/'frozen-build.json')
    package=OUT/'source-overlay.zip'
    directory=WORK/'source/src/api'
    base=ROOT/'build/fvc2004-noise-gate/source/src/api/kisa_api.cpp'
    assert sha(directory/'kisa_api.cpp')==build['api'] and sha(base)==build['base_api']
    assert sha(CODE/'branch_corroboration_native.py')==build['source_generator']
    files={'base-api/kisa_api.cpp':base,'src/api/kisa_api.cpp':directory/'kisa_api.cpp',
           'src/api/noise_gate_quality.h':directory/'noise_gate_quality.h','src/api/gate_weights.h':directory/'gate_weights.h'}
    with ZipFile(package,'w',compression=ZIP_DEFLATED) as z:
        for name,p in files.items():z.write(p,name)
    with ZipFile(package) as z:
        for name,p in files.items():assert z.read(name)==p.read_bytes()
    return package


def report():
    lock=data(OUT/'frozen.json')
    assert sha(FINAL)==lock['dll'] and sha(DIST)==CONFIG['reference'] and sha(DIST.with_name('onnxruntime.dll'))==LOCK['runtime']
    assert sha(FINAL.with_name('onnxruntime.dll'))==lock['runtime']
    info=audit_gz(OUT/'development-pairs.csv.gz',28800)
    assert {k:str(v) for k,v in info.items()}==read(OUT/'archive.csv')[0]
    supp=audit();times=timing()
    summary=read(OUT/'final-summary.csv')
    file_list=[DIST,DIST.with_name('onnxruntime.dll'),FINAL,FINAL.with_name('onnxruntime.dll'),MODEL,HEADER,MAT,
               GATE/'final-weights.h',HISTORY/'build-sources.zip',archive_source(),OUT/'protocol.json',OUT/'frozen.json',OUT/'selection.csv',
               *sorted(CODE.glob('branch_corroboration*.py'))]
    save(OUT/'reproduction.csv',[dict(path=str(p.relative_to(ROOT)),bytes=p.stat().st_size,sha256=sha(p)) for p in file_list])
    def label(r):return (r['db'],r['split'],r['coefficients'],r['arm'])
    index={label(r):r for r in summary}
    ref=index['macro','held-5','package','dist'];final=index['macro','held-5','package','final']
    lines=['# FVC2004 복원 전후 질감·특징점 점수 검증','',
        f"개발 단계에서 통과한 규칙은 복원 뒤 질감 점수가 오르지 않은 쌍의 특징점 점수 상승분을 제거한다. 보류 5-ID·배포 계수의 세 DB 평균 원본 EER은 배포 {float(ref['clean']):.4f}%에서 후보 {float(final['clean']):.4f}%, 양측 노이즈는 {float(ref['noise']):.4f}%에서 {float(final['noise']):.4f}%였다. 이번 실행에서 배포 DLL은 교체하지 않았다.",'',
        '## FVC2004 개발 결과','',
        '| 규칙 | 원본 | 양측 σ=40 | 양측 스페클 | 양측 6조건 | 시드 13217 / 13219 | 오수락 / 오거부 |',
        '|---|---:|---:|---:|---:|---:|---:|']
    names=dict(dist='배포본',magnitude='직전 잡음 세기 기준 복원',sign='질감 상승 시 특징점 상승 허용',cap='특징점 상승분을 질감 상승폭으로 제한')
    for r in read(OUT/'selection.csv'):
        nums=[f"{float(r[k]):.3f}%" for k in ('clean','g40','speckle','noise')]
        lines.append(f"| {names[r['arm']]} | "+' | '.join(nums)+f" | {float(r['noise_13217']):.3f}% / {float(r['noise_13219']):.3f}% | {r['fa']} / {r['fr']} |")
    lines+=['','개발은 짝수 손가락 5개에서 가능한 세 개 학습·두 개 검증 조합 10개를 사용했다. 운영 임계값은 각 학습 폴드의 배포 원본으로 고정했다. 개발 표는 폴드 관측 건수이며 같은 본인 쌍이 여러 폴드에 들어간다. 보정 계수와 촬영본별 적용 조건은 직전 실험의 잡음 세기 후보에서 가져왔다. 새 규칙에는 추가 학습 계수가 없다. 원본과 시드별 6조건 평균, 고정 운영점의 두 오류, σ=40과 스페클을 모두 확인했다. 더 강하게 상한을 둔 규칙은 오거부가 배포본보다 1건 많아 탈락했다. [프로토콜](protocol.json) · [폴드별 지표](cells.csv) · [선정 근거](selection.csv)',
        '','σ=40 · 시드 13217의 102번 2회차–110번 7회차는 배포 805점, 직전 복원 823점, 채택 규칙 802점이었다. 821점 임계값에서 오수락이 회복됐다. 혼합 · 시드 13219의 102번 2회차–106번 4회차는 질감과 특징점이 모두 상승해 새 규칙도 845점으로 오수락했다(임계값 839점). 직전 복원에 비해 전체 개발 오수락 3건이 회복됐고 본인 오거부 17건이 추가됐다. 배포본과 비교하면 오수락은 2건 신규·3건 회복, 오거부는 18건 신규·26건 회복이었다. [촬영본별 변화](changed-pairs.csv) · [개발 쌍별 점수](development-pairs.csv.gz) · [압축 해시](archive.csv)',
        '','## 고정 DLL의 최종 결과','',
        '| 모집단 · 계수 | DB | 배포 원본 → 후보 | 배포 양측 노이즈 → 후보 | 배포 → 후보 오수락 | 배포 → 후보 오거부 |',
        '|---|---|---:|---:|---:|---:|']
    for r in summary:
        if r['arm']!='final':continue
        old=index[r['db'],r['split'],r['coefficients'],'dist']
        lines.append(f"| {r['split']} · {r['coefficients']} | {r['db']} | {float(old['clean']):.4f}% → {float(r['clean']):.4f}% | {float(old['noise']):.4f}% → {float(r['noise']):.4f}% | {old['fa']} → {r['fa']} | {old['fr']} → {r['fr']} |")
    lines+=['',f"보류 5-ID·배포 계수 기준 두 목표 모두 미달이다. 원본 0.5%까지 {float(final['clean'])-.5:.4f}%p, 양측 노이즈 1.5%까지 {float(final['noise'])-1.5:.4f}%p 남았다. 시드 → 6조건 → 세 DB 순서로 동일 가중했다. 원본은 세 DB만 동일 가중했다. [셀별 EER·운영점·실패 수](final-cells.csv) · [최종 집계](final-summary.csv) · [판정 변화](final-error-shifts.csv)",
        '','### 보류 FVC2004 · 배포 계수','',
        '| 조건 | 방향 | 배포 EER | 후보 EER | 배포 → 후보 오수락 | 배포 → 후보 오거부 |','|---|---|---:|---:|---:|---:|']
    for r in supp:
        if r['arm']!='final':continue
        b=next(x for x in supp if (x['mode'],x['direction'],x['arm'])==(r['mode'],r['direction'],'dist'))
        lines.append(f"| {r['mode']} | {r['direction']} | {b['eer']:.4f}% | {r['eer']:.4f}% | {b['fa']} → {r['fa']} | {b['fr']} → {r['fr']} |")
    lines+=['','한쪽 σ=40과 인증 회전은 양측 평균에서 분리했다. 회전 0°는 각 보류 촬영본 쌍에서 원본 점수와 일치했다. 교차 분할 회귀 항목은 전체 10-ID 진단에서만 추출했다. [보류 조건별 결과](held-fvc2004-conditions.csv) · [교차 분할 진단](final-focus.csv) · [기존 등록·인증 템플릿 호환성](final-compatibility.csv)',
        '','배포 계수의 보류 FVC2004 오수락은 155건으로 같았지만 오거부가 565건에서 586건으로 늘었다. 순증 21건 중 18건은 양측 σ=40, 3건은 혼합에서 발생했다. 101번은 새 오거부 13건, 회복 0건이었다. 반복 시드가 포함된 관측 건수다. 6조건 평균 EER은 다섯 시드 중 세 개에서 낮아지고 두 개에서 올랐다. 보류 ID를 센서 계수 학습에서 제외한 비교에서도 세 DB 노이즈 EER이 3.433%에서 3.452%로 악화됐다. 이 결과로는 배포 교체를 권하지 않는다. [촬영 조건·손가락별 변화](held-fvc2004-changed-fingers.csv) · [보류 시드별 결과](held-fvc2004-seeds.csv)',
        '','최종 설정 고정 후 오류가 생긴 위치를 확인했다. 배포본이 맞히고 후보가 거부한 본인 비교 26건 중 25건은 특징점 상승 제한을 적용하기 전의 복원 점수부터 임계값 미만이었다. 나머지 1건만 제한을 적용할 때 임계값 아래로 이동했다. 101번 신규 오거부 13건에는 모두 1회차 촬영본이 포함됐다. 이는 해당 자료에서 확인한 오류 경로이며 이 결과로 후보를 다시 선택하지 않았다. [오류 건별 복원 점수·제한 적용 점수](held-fvc2004-changed-captures.csv)',
        '','## 검증과 해석','',
        f"개발 DLL의 115,200개 KISA 점수를 보관 분기 점수로 독립 계산한 값과 대조했다. 그 뒤 복원 적용 임계값 {lock['cut']}과 규칙 하나를 고정했다. 보류 5-ID·최종 5시드는 이 시점 이후에 열었다. 별도 검증에서는 최종 DLL로 원본·양측 노이즈 93셀의 보류 영상 3,720개를 다시 추출했다. 72,540쌍을 직접 비교한 점수가 모두 주 평가와 일치했다. 전체 10-ID의 293,880쌍과 보조 조건의 패키지 점수도 최종 KISA_Compare로 계산했다. 여기에 사용한 템플릿은 이전 고정 추출기와의 동일성·입력 해시를 확인해 재사용했다. FVC2000·FVC2002 패키지에는 쌍별 점수 변화가 없었다. [개발 점수 대조](native-parity.csv) · [보류 직접 추출·채점](direct-held.csv) · [쌍별 점수 대조](held-score-audit.csv) · [최종 점수 압축 검증](final-archive-audit.csv)",
        '','package는 배포 계수 그대로의 결과다. fair는 보류 손가락을 학습에서 제외한 기존 센서별 계수로 배포·복원 분기 점수를 직접 계산한 뒤 같은 고정 규칙을 적용한 별도 비교다. 공통 백본은 원본 240장을 사용했고 배포 계수도 과거 평가 ID를 사용했다. 보류 ID에 과거 평가 이력이 있으므로 기존 세 DB에 한해 해석한다.',
        '','## 비용과 재현','',
        '| FVC2004 | 배포 비교시간 중앙값 / 95백분위 | 후보 비교시간 중앙값 / 95백분위 |','|---|---:|---:|']
    for m in ['clean','g40']:
        a,b=[next(r for r in times if r['arm']==label and r['mode']==m) for label in ('dist','final')]
        lines.append(f"| {m} | {a['median_us']:.1f} / {a['p95_us']:.1f} µs | {b['median_us']:.1f} / {b['p95_us']:.1f} µs |")
    lines+=['','캐시된 템플릿으로 같은 780쌍을 1회 예열 후 6회 측정했다. 시간에는 같은 Python 호출부가 포함된다. 템플릿은 2,056바이트다. [시간 측정](compare-timing.csv) · [보류 재추출 소요시간](direct-held-timing.csv)',
        '',f"후보는 `{lock['path']}`, 런타임은 같은 폴더의 `onnxruntime.dll`이다. 후보 SHA-256은 `{lock['dll']}`이며 배포본 SHA-256은 `{CONFIG['reference']}`다. 기존 `log/fvc-dist-study/build-sources.zip`의 배포 소스에 변경된 API·헤더를 결합해 빌드했다. [고정 기록](frozen.json) · [빌드 옵션](frozen-build.json) · [실제 빌드한 소스 변경분](source-overlay.zip) · [재현 자산과 해시](reproduction.csv)",
        '','저장소 루트의 Windows 명령 프롬프트에서 다음 순서로 실행한다.','','```bat',
        'python -B -u tools\\noisy_kisa\\branch_corroboration.py',
        'python -B -u tools\\noisy_kisa\\branch_corroboration_native.py development',
        'python -B -u tools\\noisy_kisa\\branch_corroboration_native.py freeze',
        'python -B -u tools\\noisy_kisa\\branch_corroboration_final.py',
        'python -B -u tools\\noisy_kisa\\branch_corroboration_held.py',
        'python -B -u tools\\noisy_kisa\\branch_corroboration_report.py','```','']
    (OUT/'README.md').write_text('\n'.join(lines),encoding='utf-8')
    compact_build()
    print('Held score digests, archives and deployment verified.',flush=True)


if __name__=='__main__':report()
