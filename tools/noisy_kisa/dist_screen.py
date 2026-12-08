"""Matched development comparisons with thresholds from the three complementary dist fingers."""
from collections import Counter,defaultdict
import csv
import gzip
from itertools import combinations
import json
from statistics import mean
import sys

from development_pair_coverage import FINGERS,rates
from dist_run import (BUILD,CFG,DB,DEV,EVEN,LIBS,MODES,NOISE,OUT,PRIMARY,ROOT,WORK,build,
                      collect_bank,dump,jobs_for,native,read,save,sha,version_hash)

def orientations():
    return [(m,s,'nn') for m,s in PRIMARY]+[(m,s,'probe') for m,s in MODES if m.startswith('rot')]+[
        ('g40',s,d) for s in DEV for d in ('enroll','probe')]

def raw(arm,lib,db,m,s,d,mask=EVEN,matcher=None,matrix=None):
    def bank(c,seed):
        return WORK/'banks'/arm/f'{db}_{c}_{seed}_{mask}.bank'
    a=bank('clean',0) if d=='probe' else bank(m,s)
    b=bank('clean',0) if d=='enroll' else bank(m,s)
    path=WORK/'scores'/arm/f'{db}-{m}-{s}-{d}-{mask}{"-fair" if matcher else ""}.csv.gz'
    key=[sha(a),sha(b),version_hash(matcher or lib),sha(matrix) if matrix else 'package']
    receipt=path.with_suffix('.json')
    if not(path.exists() and receipt.exists() and json.loads(receipt.read_text())==[key,sha(path)]):
        data=native(a,b,matcher or lib,db,matrix)
        path.parent.mkdir(parents=True,exist_ok=True)
        with gzip.open(path,'wt',newline='') as f:
            w=csv.writer(f);w.writerow(['i','j','score','texture','minutiae'])
            for (i,j),v in data.items():w.writerow((i,j,*v))
        dump(receipt,[key,sha(path)])
    with gzip.open(path,'rt',newline='') as f:
        result={(int(r['i']),int(r['j'])):(int(r['score']),float(r['texture']),float(r['minutiae'])) for r in csv.DictReader(f)}
    assert len(result)==(8*mask.bit_count())*(8*mask.bit_count()-1)//2
    return result

def eer(values):
    g=Counter();n=Counter()
    for (i,j),x in values:(g if i//8==j//8 else n)[x]+=1
    return rates(g,n)

def counts(items):
    e,t=eer(((i,j),v) for i,j,v,cut in items)
    g=sum(i//8==j//8 for i,j,_,_ in items);n=len(items)-g
    fa=sum(i//8!=j//8 and v>=cut for i,j,v,cut in items)
    fr=sum(i//8==j//8 and v<cut for i,j,v,cut in items)
    return dict(eer_pct=e,eer_threshold=t/1000,genuine=g,impostor=n,fa=fa,fr=fr,
                far_pct=100*fa/n,frr_pct=100*fr/g,extract_failures=0,compare_failures=0)

def cuts(db):
    orig=raw('release',LIBS['release'],db,'clean',0,'nn')
    return {(a,b):eer((ij,v[0]) for ij,v in orig.items() if all(101+i//8 not in (a,b) for i in ij))[1]
            for a,b in combinations(FINGERS,2)}

def audit_gz(path,n):
    import hashlib
    h=hashlib.sha256()
    with gzip.open(path,'rb') as f:
        count=0
        for line in f:h.update(line);count+=1
    assert count==n+1
    return dict(path=path.name,rows=n,sha256=sha(path),uncompressed_sha256=h.hexdigest())

def evaluate(arm,lib,db,alternate=None):
    folder=OUT/db/arm;folder.mkdir(parents=True,exist_ok=True)
    thresholds=cuts(db);folds=[];pooled=[];shifts=defaultdict(Counter);total=0
    path=folder/'pairs.csv.gz'
    with gzip.open(path,'wt',newline='') as f:
        w=csv.writer(f)
        w.writerow('db,arm,hold_a,hold_b,mode,seed,direction,degrees,finger_a,shot_a,finger_b,shot_b,dist,score,threshold,dist_accept,accept,dist_texture,texture,dist_minutiae,minutiae'.split(','))
        for m,s,d in orientations():
            ref=raw('release',LIBS['release'],db,m,s,d)
            pts=raw(arm,lib,db,m,s,d) if not alternate else ref
            allrows=[]
            for (a,b),cut in thresholds.items():
                items=[]
                for (i,j),(base,bt,bk) in ref.items():
                    fa,fb=101+i//8,101+j//8
                    if not {fa,fb}<={a,b}:continue
                    v,t,k=pts[i,j]
                    if alternate:v=alternate(a,b,m,s,d,i,j,base)
                    old,new=base>=cut,v>=cut
                    shift=shifts[m,s,d,fa,fb]
                    shift['new_error']+=int(new!=old and new!=(fa==fb))
                    shift['recovered']+=int(new!=old and new==(fa==fb))
                    shift['decisions']+=1
                    shift['score_changes']+=int(v!=base)
                    items.append((i,j,v,cut))
                    w.writerow([db,arm,a,b,m,s,d,int(m[3:]) if m.startswith('rot') else 0,
                                fa,1+i%8,fb,1+j%8,base,v,cut,int(old),int(new),bt,t,bk,k]);total+=1
                assert len(items)==120
                folds.append(dict(db=db,arm=arm,split='dev',hold_a=a,hold_b=b,mode=m,seed=s,direction=d,
                    degrees=int(m[3:]) if m.startswith('rot') else 0,fixed_threshold=cut/1000,
                    threshold_source='dist clean, complementary 3 IDs',**counts(items)))
                allrows.extend(items)
            pooled.append(dict(db=db,arm=arm,split='dev pooled',mode=m,seed=s,direction=d,
                    degrees=int(m[3:]) if m.startswith('rot') else 0,**counts(allrows)))
    save(folder/'archive.csv',[audit_gz(path,total)])
    save(folder/'cells.csv',folds);save(folder/'pooled.csv',pooled)
    save(folder/'error-shifts.csv',[dict(mode=m,seed=s,direction=d,finger_a=a,finger_b=b,**c)
                                   for (m,s,d,a,b),c in shifts.items()])
    main=[r for r in pooled if r['direction']=='nn']
    summary=dict(db=db,arm=arm,clean=main[0]['eer_pct'],noise=mean(r['eer_pct'] for r in main if r['mode'] in NOISE),
                 **{f'noise_{s}':mean(r['eer_pct'] for r in main if r['seed']==s) for s in DEV},
                 **{k:sum(r[k] for r in main) for k in ('fa','fr')})
    if arm!='release':
        base=read(OUT/db/'release/summary.csv')[0]
        reasons=[k for k in ('clean','noise_13217','noise_13219','fa','fr') if summary[k]>float(base[k])+1e-10]
        if not any(summary[k]<float(base[k])-1e-10 for k in ('clean','noise')):reasons.append('no_strict_improvement')
        summary.update(pass_gate=int(not reasons),reason='|'.join(reasons))
    else:summary.update(pass_gate=0,reason='reference')
    save(folder/'summary.csv',[summary]);print(summary,flush=True)
    return summary

def reference(db):
    jobs_for('release',LIBS['release'],db)
    evaluate('release',LIBS['release'],db)

def current_diagnostics(db):
    modes=('g40','mixed') if db==DB[1] else ('impulse','mixed')
    jobs_for('current',LIBS['current'],db,[(m,s) for m in modes for s in DEV])
    clean=raw('release',LIBS['release'],db,'clean',0,'nn')
    _,cut=eer((ij,v[0]) for ij,v in clean.items())
    assert cut==(743 if db==DB[1] else 855)
    rows=[]
    for arm in ('release','current'):
        for m in modes:
            for seed in DEV:
                v=raw(arm,LIBS[arm],db,m,seed,'nn')
                rows.append(dict(arm=arm,mode=m,seed=seed,cut=cut,**counts([(i,j,x[0],cut) for (i,j),x in v.items()])))
    save(OUT/db/'five-ID-diagnostic.csv',rows)
    if db==DB[2]:
        errors=[(i,j,x[0]) for (i,j),x in clean.items() if (x[0]>=cut)!=(i//8==j//8)]
        assert sum(i//8!=j//8 for i,j,_ in errors)==18 and sum(i//8==j//8 for i,j,_ in errors)==4
        assert all((101+i//8,101+j//8)==(102,106) for i,j,_ in errors if i//8!=j//8)
        assert sum(i//8==j//8==5 for i,j,_ in errors)==3
        save(OUT/db/'clean-errors.csv',[dict(finger_a=101+i//8,shot_a=1+i%8,finger_b=101+j//8,shot_b=1+j%8,
            score=x,threshold=cut) for i,j,x in errors])

def trial(arm,db,**opts):
    lib=build(arm,**opts)
    jobs_for(arm,lib,db)
    result=evaluate(arm,lib,db)
    if arm in ('direction','repair'):
        modes=('g40','mixed') if db==DB[1] else ('impulse','mixed')
        for mode in modes:
            for seed in DEV:
                original=raw('current',LIBS['current'],db,mode,seed,'nn')
                isolated=raw(arm,lib,db,mode,seed,'nn')
                assert all(isolated[ij][0]==v[0] for ij,v in original.items())
    return result

def direction():
    assert len(read(OUT/'off-parity.csv'))==6
    reference(DB[1]);current_diagnostics(DB[1])
    trial('direction',DB[1],direction=True)
    trial('quality',DB[1],direction=True,quality=True)

if __name__=='__main__':direction()
