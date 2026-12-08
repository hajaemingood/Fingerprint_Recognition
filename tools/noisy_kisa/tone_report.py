"""Audit paired decisions, input classification and the deployed reference after selection."""
import csv
import gzip
import json
from collections import Counter, defaultdict
from statistics import mean, median

import projection_noise_report as archived
from dist_screen import counts, audit_gz
from tone_features import CFG, CODE, DIST, LOCK, OUT, PREV_DLL, ROOT, WORK, read, save, sha
from tone_native import BUILD, HEADER, HISTORY, LIB, MODEL
from tone_screen import ARMS


def paired_audit():
    path = OUT/'development-pairs.csv.gz'
    receipt = audit_gz(path, 28800)
    assert {k:str(v) for k,v in receipt.items()} == read(OUT/'archive.csv')[0]
    groups = defaultdict(list)
    errors = defaultdict(Counter)
    per_capture = []
    with gzip.open(path, 'rt', newline='') as stream:
        for row in csv.DictReader(stream):
            a,b,i,j,cut = (int(row[k]) for k in ('hold_a','hold_b','i','j','op'))
            f,g = (101+x//8 for x in (i,j))
            assert i < j and {f,g} <= {a,b} <= set(CFG['development'])
            mode,seed,direction = (row[k] for k in ('mode','seed','direction'))
            old = int(row['dist']) >= cut
            for arm in ARMS:
                score = int(row[arm])
                groups[arm,mode,seed,direction,a,b].append((i,j,score,cut))
                if direction != 'both' or arm not in ARMS[2:]:
                    continue
                key = arm,mode,seed,f,g
                accepted = score >= cut
                same = f == g
                stats = errors[key]
                stats['observations'] += 1
                stats['dist_errors'] += old != same
                stats['candidate_errors'] += accepted != same
                if accepted != old:
                    kind = ('recovered_' if accepted == same else 'new_') + ('fr' if same else 'fa')
                    stats[kind] += 1
                    per_capture.append(dict(arm=arm, mode=mode, seed=seed, hold_a=a, hold_b=b,
                        finger_a=f,shot_a=i%8+1,finger_b=g,shot_b=j%8+1,change=kind,
                        fixed_cutoff=cut,dist=int(row['dist']),candidate=score,
                        dist_texture=row['dist_texture'], dist_minutiae=row['dist_minutiae'],
                        texture=row[arm+'_texture'],minutiae=row[arm+'_minutiae']))
    pooled = defaultdict(list)
    def check(rows, values):
        for k,v in counts(values).items():
            assert abs(float(rows[k])-v) < 1e-10, (k, rows, v)
    for r in read(OUT/'cells.csv'):
        key = tuple(r[k] for k in ('arm','mode','seed','direction'))
        items = groups.pop((*key,int(r['hold_a']),int(r['hold_b'])))
        assert len(items) == len({(i,j) for i,j,_,_ in items}) == 120
        check(r,items)
        pooled[key].extend(items)
    assert not groups
    summaries = defaultdict(list)
    for r in read(OUT/'pooled.csv'):
        key = tuple(r[k] for k in ('arm','mode','seed','direction'))
        items = pooled.pop(key)
        assert len(items) == 1200
        check(r,items)
        summaries[r['arm'],r['mode'],r['direction']].append(r)
    assert not pooled
    overview = []
    for (arm,mode,direction), rows in summaries.items():
        overview.append(dict(arm=arm,mode=mode,direction=direction,seeds=len(rows),
            mean_eer_pct=mean(float(r['eer_pct']) for r in rows),
            **{k:sum(int(r[k]) for r in rows) for k in ('genuine','impostor','fa','fr','extract_failures','compare_failures')}))
    save(OUT/'condition-summary.csv',overview)
    cols = ('observations','dist_errors','candidate_errors','new_fa','recovered_fa','new_fr','recovered_fr')
    save(OUT/'finger-errors.csv',[dict(arm=a,mode=m,seed=s,finger_a=f,finger_b=g,
        **{k:v[k] for k in cols}) for (a,m,s,f,g),v in sorted(errors.items())])
    save(OUT/'changed-primary.csv',per_capture)
    for row in read(OUT/'selection.csv'):
        arm = row['arm']
        primary = [r for r in overview if r['arm']==arm and r['direction']=='both']
        noise = [r['mean_eer_pct'] for r in primary if r['mode']!='clean']
        assert len(noise)==6 and abs(mean(noise)-float(row['noise']))<1e-10
        for k in ('fa','fr'):
            assert sum(r[k] for r in primary)==int(row[k])
    for arm in ARMS:
        for fold,base in summaries.items():
            if fold != (arm,'clean','both'):continue
            rotation = summaries[arm,'rot0','probe'][0]
            assert all(rotation[k]==base[0][k] for k in ('eer_pct','eer_threshold','fa','fr'))
    # A zero-degree operation must also preserve each integer score, even away from the cutoff.
    with gzip.open(path,'rt',newline='') as stream:
        identity = {}
        for r in csv.DictReader(stream):
            if r['mode'] in ('clean','rot0'):
                key = tuple(r[k] for k in ('hold_a','hold_b','i','j'))
                values = tuple(r[k] for k in ARMS)
                if r['mode']=='clean':identity[key]=values
                else:assert identity.pop(key)==values
        assert not identity


def activation_summary():
    labels = defaultdict(list)
    for r in read(OUT/'development-features.csv'):
        if int(r['seed']) in CFG['dev_seeds'] or r['mode']=='clean':
            labels[r['mode']].append(r)
    stats = defaultdict(Counter)
    for r in read(OUT/'activation.csv'):
        for k in ('images','base_eligible','applied'):
            stats[r['arm'],r['mode']][k] += int(r[k])
    rows = []
    for (arm,mode),counts_by_arm in stats.items():
        subset = labels[mode]
        values = [int(r['slope']) for r in subset if int(r['valid'])]
        rows.append(dict(arm=arm,mode=mode,unique_capture_seed=len(subset),valid=len(values),
            slope_min=min(values,default=''),slope_median=median(values) if values else '',
            slope_max=max(values,default=''),**counts_by_arm))
    save(OUT/'classification.csv',rows)


def verify_build():
    before = json.loads((OUT/'research-build.json').read_text())
    assert before['dist']==sha(DIST)==CFG['reference']
    assert sha(DIST.with_name('onnxruntime.dll'))==before['runtime']==LOCK['runtime']
    assert before['dll']==sha(LIB) and before['runtime']==sha(LIB.with_name('onnxruntime.dll'))
    assert before['coefficients']==sha(HEADER)==LOCK['coefficients'] and before['model']==sha(MODEL)==LOCK['model']
    assert sha(PREV_DLL)==CFG['prior_gate_dll']
    assert before['source']==sha(WORK/'source/src/api/kisa_api.cpp')
    assert before['overlay']==sha(CODE/'tone_native.py') and before['quality']==sha(CODE/'tone_detail.h')
    for name,n,col,diff in [('native-parity',115200,'pairs','score_differences'),('legacy',28800,'comparisons','differences'),
                            ('unaffected-scores',20280,'pairs','differences')]:
        rows=read(OUT/(name+'.csv'))
        assert sum(int(r[col]) for r in rows)==n and not any(int(r[diff]) for r in rows),(name,n)
    extracts=read(OUT/'native-extractions.csv')
    assert sum(int(r['images']) for r in extracts)==960
    for r in extracts:
        path=ROOT/r['path']
        assert r['sha256']==sha(path) and json.loads(path.with_suffix('.json').read_text())['source']=='direct KISA extraction'
    decision=json.loads((OUT/'decision.json').read_text())
    assert decision['winner'] is None and all(r['passed']=='0' for r in read(OUT/'selection.csv'))
    for key,file in [('selection','selection.csv'),('protocol','protocol.json'),('features','development-features.csv')]:
        assert decision[key]==sha(OUT/file)
    files=[DIST,DIST.with_name('onnxruntime.dll'),PREV_DLL,MODEL,HEADER,HISTORY/'build-sources.zip',
           LIB,LIB.with_name('onnxruntime.dll'),WORK/'tone-probe.exe',OUT/'protocol.json',OUT/'decision.json',
           *sorted(CODE.glob('tone_*.*'))]
    save(OUT/'reproduction.csv',[dict(path=str(p.relative_to(ROOT)),sha256=sha(p),bytes=p.stat().st_size) for p in files])


def trim_intermediates():
    rows=[]
    for name in ('deepprint_model.rc.obj','objects.a'):
        path=BUILD/'CMakeFiles/IndustryAlgorithm.dir'/name
        assert path.absolute()==path.resolve() and WORK.resolve() in path.resolve().parents
        if path.is_file():rows.append(dict(path=str(path.relative_to(ROOT)),bytes=path.stat().st_size,sha256=sha(path)))
    if rows:
        save(OUT/'build-intermediates.csv',rows)
        for r in rows:
            p=ROOT/r['path']
            assert sha(p)==r['sha256']
            p.unlink()


if __name__=='__main__':
    paired_audit()
    activation_summary()
    verify_build()
    archived.OUT=OUT
    archived.historical()
    trim_intermediates()
    print('Development archive and DLL comparisons verified. Deployed reference reaggregated.')
