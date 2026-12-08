"""Index native score results, preserving each protocol's thresholds and units."""
from inventory import *
from collections import Counter
import re

unknown='unconfirmed'
def native():
    split={(r['database'],int(r['finger'])-101):r['split'] for r in read(root/'log/weight-tuning-20261124-164133/dll-verification/split.csv')}
    groups={}
    for db,_ in split:
        if db in groups:continue
        groups[db]={(str(i).encode(),str(j).encode()):(i//8==j//8,split[db,i//8] if split[db,i//8]==split[db,j//8] else '') for i in range(80) for j in range(i+1,80)}
    records=[]
    def record(arm,db,mode,seed,orient,split_name,eer,threshold,fixed,rule,fa,fr,g,n,p):
        records.append(dict(arm_or_score_tag=arm,db=db,mode=mode,seed=seed,orientation=orient,split=split_name,
                            eer_pct=eer,eer_cutoff=threshold,fixed_cutoff=fixed,cutoff_basis=rule,
                            genuine=g,impostor=n,fa=fa,fr=fr,far_pct=100*fa/n if isinstance(fa,int) and n else unknown,
                            frr_pct=100*fr/g if isinstance(fr,int) and g else unknown,source=p.relative_to(root).as_posix()))
    for folder in sorted((k/'scores').iterdir()):
        if not folder.is_dir():continue
        clean={}
        for p in sorted(folder.glob('*_clean_0.csv')):
            for r in read(p):
                if r.get('scorer')=='DLL':clean[r['db'],r['split']]=float(r['threshold'])
        for p in sorted(folder.glob('*.csv')):
            table=[r for r in read(p) if r.get('scorer')=='DLL']
            if not table:continue
            db=table[0]['db']
            hist={}
            pp=p.with_suffix('.pairs')
            if pp.is_file() and db in groups:
                lookup=groups[db]
                with pp.open('rb') as f:
                    hdr=f.readline().strip().split(b',')
                    if hdr[:5]==[b'i',b'j',b'enroll_role',b'attempt_role',b'forward']:
                        for line in f:
                            i,j,a,b,s,*_=line.split(b',',5)
                            same,group=lookup[i,j]
                            pair=(a,b)
                            if pair not in hist:hist[pair]={g:[0,0,0,0] for g in ('all','development','confirmation')}
                            for g in ('all',group):
                                if not g or (db,g) not in clean:continue
                                counts=hist[pair][g]
                                passed=int(s)>=round(1000*clean[db,g])
                                counts[int(not same)]+=1
                                if passed!=same:counts[2 if passed else 3]+=1
            for r in table:
                sp=r['split'];a=r['enroll_condition'];b=r['attempt_condition']
                fixed=clean.get((db,sp),unknown)
                g,n=int(r['genuine']),int(r['impostor'])
                counts=hist.get((a.encode(),b.encode()),{}).get(sp)
                fa,fr=counts[2:] if counts and counts[:2]==[g,n] else (unknown,unknown)
                record(folder.name,db,r['condition'],r['seed'],a+'/'+b,sp,100*float(r['eer']),r['threshold'],fixed,
                       'same score tag, DB and native split; clean EER',fa,fr,g,n,p)
    for p in (k/'training/native').glob('*.csv'):
        rows=read(p)
        held_clean={(r['db'],r['seed']):r['threshold'] for r in rows if r['condition']=='clean'}
        for r in rows:
            name='held-'+r['feature_set']+'-'+r['fold']+'-'+r['arm']
            record(name,r['db'],r['condition'],r['seed'],'same/same',r['fold'],100*float(r['eer']),r['threshold'],held_clean.get((r['db'],r['seed']),unknown),
                   'held captures; no fixed error counts in native table',unknown,unknown,int(r['genuine']),int(r['impostor']),p)
    special=[
        (k/'fvc2002-clean-tuning/dll-cells',lambda p,r:('clean-tuning-hard-'+p.name[0] if r['arm']=='1' else 'clean-tuning-frozen',p.name[0])),
        (k/'fvc2002-sensor-adapter',lambda p,r:('fvc2002-adapter-'+p.name.split('-')[0] if r['arm']=='1' else 'ft-ordinary-gate (baseline package)', 'all')),
        (k/'fvc2002-adapter-60',lambda p,r:('adapter60-continued' if r['arm']=='1' else 'fvc2002-adapter-mixed','all')),
        (k/'all-sensor-60',lambda p,r:('fvc-benchmark-adapters'+('-held-'+p.stem[-1] if '-held-' in p.stem else '') if r['arm']=='1' else 'fvc2002-adapter-mixed',p.stem[-1] if '-held-' in p.stem else 'all')),
        (root/'log/fvc2002-adapter-60/deployment-review',lambda p,r:('adapter-holdout-'+p.stem[-1]+('-20' if r['arm']=='0' else '-60') if p.stem.startswith('holdout-') else ('adapter60-continued' if r['arm']=='1' else 'fvc2002-adapter-mixed'),p.stem[-1] if p.stem.startswith('holdout-') else 'all'))]
    for folder,label in special:
        for p in sorted(folder.glob('*.csv')):
            rows=read(p)
            if not rows or 'fixed_fp' not in rows[0] or 'threshold' not in rows[0]:continue
            db=re.search('FVC[0-9]+_DB[0-9]+_B',p.name)
            if not db and not p.stem.startswith('holdout-'):continue
            for r in rows:
                arm,sp=label(p,r)
                fixed=next(row['threshold'] for row in rows if row['split']==r['split'] and row['arm']=='0')
                record(arm,db[0] if db else 'FVC2002_DB2_B',r['mode'],r['seed'],'same/same',sp,100*float(r['eer']),r['threshold'],fixed,
                       'arm 0 EER in same condition and split',int(r['fixed_fp']),int(r['fixed_fn']),int(r['genuine']),int(r['impostor']),p)
    for p in (k/'fvc-eer-goal').glob('*.csv'):
        for r in read(p):
            if 'fixed_cutoff' not in r:continue
            g,n=(280,2880) if r['fold']=='full' else (140,640)
            record(r['arm'],r['db'],r['mode'],r['seed'],r['orientation'],r['fold'],r['eer_pct'],r['eer_cutoff'],r['fixed_cutoff'],
                   'current candidate clean EER, same DB and fold',int(r['fa']),int(r['fr']),g,n,p)
    p=root/'log/fvc2002-lowfar/operating-points.csv'
    for r in read(p):
        g,n=int(r['genuine']),int(r['impostor'])
        record('lowfar-'+r['arm'],'FVC2002_DB2_B','clean',0,'clean/clean',r['group'],r['eer_pct'],unknown,r['threshold'],
               'low-FAR operating point per original study',int(r['accepted_impostor']),g-int(r['accepted_genuine']),g,n,p)
    p=root/'log/sensor-positive/development.csv'
    for r in read(p):
        if r['tag']=='sensor-hard':
            record(r['tag'],r['db'],r['mode'],r['seed'],'same/same','feature development',100*float(r['eer']),r['threshold'],unknown,
                   'feature screen; reported fn/fp in original table; independent fixed cutoff unconfirmed',unknown,unknown,int(r['genuine']),int(r['impostor']),p)
    put(out/'native-metrics.csv',records)
    # Keep an index of the unmodified original tables, including bespoke formats.
    index=[]
    for folder in (exp,root/'log'):
        for p in walk(folder):
            if p.suffix!='.csv':continue
            with p.open('rb') as f:header=f.readline(8192).decode('utf-8-sig',errors='replace').strip()
            if any(w in header.lower() for w in ('eer','threshold','fixed_fn','frr','far_pct')):
                index.append(dict(path=p.relative_to(root).as_posix(),sha256=sha(p),columns=header))
    put(out/'metric-source-index.csv',index)
    print(len(records),len(index))
if __name__=='__main__':native()
