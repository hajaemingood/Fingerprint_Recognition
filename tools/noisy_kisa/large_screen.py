"""Evaluate preregistered score rules and preserve every out-of-fold decision."""
from collections import Counter,defaultdict
import csv
from functools import lru_cache
import gzip
import hashlib
from itertools import combinations
import json
import math
from statistics import mean
from time import perf_counter

from development_pair_coverage import FINGERS, mask_for
from fvc2004_spatial import Counts
from goal_banks import DB, DEV, EVEN, NOISE, ROOT, read, save, sha
from goal_score import calibrated_path, metrics, pairs, rule, scored
from large_inputs import CFG,FIT,OUT,PRIMARY,PROTOCOL,evaluations,paths

@lru_cache(None)
def auxiliary(db,m,s,d):
    path=paths(db,m,s,d)
    assert sha(path)==json.loads(path.with_suffix('.json').read_text())['sha256']
    rows=read(path)
    names=CFG['local_features'][:3] if db==DB[2] else ['coherence']
    values={(int(r['i']),int(r['j'])):tuple(float(r[k]) if r[k] else None for k in names) for r in rows}
    assert len(values)==len(rows)==780
    return values

def observations(db,m,s,d,adapter):
    extra=auxiliary(db,m,s,d)
    for i,j,base,t,k in scored(pairs('current',db,m,s,EVEN,d,adapter),rule(db)):
        features=extra[i,j] if db==DB[2] else (t-k,extra[i,j][0])
        yield i,j,base,t,k,features

def signal(v,center,sd):
    return max(-1.,min(1.,(v-center)/sd))

def fit(db,training,adapter):
    groups=defaultdict(list)
    for m,s in FIT:
        for i,j,_,t,k,features in observations(db,m,s,'nn',adapter):
            if not {101+i//8,101+j//8}<=training:continue
            for idx,v in enumerate(features):
                if v is not None:groups[idx,m,s,i//8==j//8].append((v,t-k))
    params=[]
    for idx in range(3 if db==DB[2] else 2):
        buckets=[groups[idx,m,s,g] for m,s in FIT for g in (True,False)]
        assert all(buckets)
        center=mean(mean(x for x,_ in b) for b in buckets)
        sd=max(1e-6,math.sqrt(mean(mean((x-center)**2 for x,_ in b) for b in buckets)))
        if db==DB[2]:
            objective=mean((1 if n%2==0 else -1)*mean(x for x,_ in b) for n,b in enumerate(buckets))
        else:
            objective=mean((1 if n%2==0 else -1)*mean(gap*signal(x,center,sd) for x,gap in b)
                           for n,b in enumerate(buckets))
        params.append((center,sd,int(objective>0)-int(objective<0)))
    return params

def adjusted(db,base,t,k,features,params):
    signals=[signal(x,c,sd)*sign if x is not None else None for x,(c,sd,sign) in zip(features,params)]
    signals.append(mean(signals) if None not in signals else None)
    caps=CFG['local_caps'] if db==DB[2] else CFG['fusion_caps']
    scores=[base]
    for v in signals:
        for cap in caps:
            if v is None:
                scores.append(base)
            elif db==DB[2]:
                scores.append(max(0,min(1000,math.floor(base+cap*v+.5))))
            else:
                w=.22+cap*v
                scores.append(math.floor(1000*(w*t+(1-w)*k)+.5))
    return scores

def arm_names(db):
    return ['base']+[k for k in CFG['candidates'] if k.startswith(db.split('_')[0]+'_')]

def probe(db,i,j):
    a,b=101+i//8,101+j//8
    if db==DB[1]:return (a,b)==(108,110) or a==b and a in (106,110)
    return (a,b) in ((102,106),(104,108)) or (i,j) in ((41,42),(41,44))

def archive_writer(path,columns):
    f=gzip.open(path,'wt',encoding='utf-8',newline='',compresslevel=4)
    writer=csv.writer(f)
    writer.writerow(columns)
    return f,writer

def stats(count):
    r=count.metrics()
    for key in ('target_fa','other_fr','valid_geometry'):del r[key]
    return dict(**r,extract_failures=0,compare_failures=0)

def evaluate(db):
    start=perf_counter()
    names=arm_names(db)
    folder=OUT/db
    folder.mkdir(exist_ok=True)
    prior=ROOT/'log/fvc-development-pair-coverage'
    refs={(int(r['hold_a']),int(r['hold_b']),r['mode'],int(r['seed'])):r
          for r in read(prior/'fold-cells.csv') if r['db']==db and r['recipe']=='ordinary'}
    sources={r['arm']:r for r in read(prior/'training.csv') if r['db']==db}
    totals=defaultdict(Counts)
    class_shifts=defaultdict(Counter)
    archive_rows=Counter()
    folds,settings=[],[]
    prefix=['db','split','hold_a','hold_b','mode','seed','orientation','angle','finger_a','shot_a','finger_b','shot_b',
            'texture','minutiae','fixed_milliscore']
    files={}
    for file,fields in [('scores',prefix+names),('changes',prefix+['candidate','before','after','base_accept','candidate_accept']),
                        ('focus',prefix+names)]:
        files[file]=archive_writer(folder/(file+'.csv.gz'),fields)
    try:
        for a,b in combinations(FINGERS,2):
            train=set(FINGERS)-{a,b}
            adapter=f'pair-coverage-ordinary-{a}-{b}'
            rec=sources[adapter]
            assert train==set(map(int,rec['training_ids'].split('|'))) and sha(calibrated_path(db,adapter))==rec['matrix_sha256']
            params=fit(db,train,adapter)
            threshold=round(1000*metrics(scored(pairs('current',db,'clean',0,EVEN,'nn',adapter),rule(db)),
                                         mask_for(train))['eer_cutoff'])
            assert threshold==round(1000*float(refs[a,b,'clean',0]['fixed_cutoff']))
            settings.append(dict(hold_a=a,hold_b=b,**rec,params=json.dumps(params),fixed=threshold))
            for m,s,d in evaluations(db):
                angle=int(m[3:]) if m.startswith('rot') else 0
                counts=[Counts() for _ in names]
                pooled=[totals[name,m,s,d] for name in names]
                # Only the two held identities are scored in this fold.
                for i,j,base,t,k,features in observations(db,m,s,d,adapter):
                    fa,fb=101+i//8,101+j//8
                    if not {fa,fb}<={a,b}:continue
                    scores=adjusted(db,base,t,k,features,params)
                    pre=[db,'dev-leave-two',a,b,m,s,d,angle,fa,1+i%8,fb,1+j%8,t,k,threshold]
                    files['scores'][1].writerow(pre+scores);archive_rows['scores']+=1
                    if probe(db,i,j):
                        files['focus'][1].writerow(pre+scores);archive_rows['focus']+=1
                    for name,sc,c,pc in zip(names,scores,counts,pooled):
                        c.add(i,j,sc,threshold,False);pc.add(i,j,sc,threshold,False)
                        if (sc>=threshold)!=(base>=threshold):
                            files['changes'][1].writerow(pre+[name,base,sc,int(base>=threshold),int(sc>=threshold)])
                            archive_rows['changes']+=1
                            if d=='nn' and (m,s) in PRIMARY:
                                key=(name,fa,fb)
                                error=(sc<threshold) if fa==fb else (sc>=threshold)
                                class_shifts[key]['new' if error else 'recovered']+=1
                for name,c in zip(names,counts):
                    st=stats(c)
                    assert (st['genuine'],st['impostor'])==(56,64)
                    if name=='base' and (d=='nn' or m.startswith('rot')):
                        prev=refs[a,b,m,s]
                        assert all(abs(st[key]-float(prev[key]))<1e-9 for key in st)
                    folds.append(dict(db=db,split='dev-leave-two',hold_a=a,hold_b=b,candidate=name,mode=m,seed=s,
                                      orientation=d,angle=angle,fixed_cutoff=threshold/1000,
                                      threshold_source='clean ordinary on other 3 IDs',**st))
    finally:
        for fp,_ in files.values():fp.close()
    archive=[]
    for file,n in archive_rows.items():
        p=folder/(file+'.csv.gz')
        h=hashlib.sha256()
        with gzip.open(p,'rb') as f:
            lines=0
            for line in f:
                h.update(line);lines+=1
        assert lines==n+1
        archive.append(dict(path=p.name,rows=n,sha256=sha(p),raw_sha256=h.hexdigest()))
    pooled=[dict(db=db,split='dev-pooled',candidate=n,mode=m,seed=s,orientation=d,
                 angle=int(m[3:]) if m.startswith('rot') else 0,threshold_source='fold-specific; see fold-cells',**stats(c))
            for (n,m,s,d),c in totals.items()]
    shifts=[dict(candidate=n,finger_a=a,finger_b=b,error='FR' if a==b else 'FA',
                 new=class_shifts[n,a,b]['new'],recovered=class_shifts[n,a,b]['recovered'])
            for n in names for a in FINGERS for b in FINGERS if a<=b]
    summary=[]
    for name in names:
        rr=[r for r in pooled if r['candidate']==name]
        primary=[r for r in rr if r['orientation']=='nn']
        assert len(primary)==13
        r=dict(db=db,candidate=name,clean=next(x['eer_pct'] for x in primary if x['mode']=='clean'),
               noise=mean(x['eer_pct'] for x in primary if x['mode'] in NOISE),
               rotation=mean(x['eer_pct'] for x in rr if x['angle']),
               **{f'noise_{s}':mean(x['eer_pct'] for x in primary if x['seed']==s) for s in DEV},
               **{key:sum(x[key] for x in primary) for key in ('fa','fr')})
        base=summary[0] if summary else r
        reasons=[key for key in ('clean',*(f'noise_{s}' for s in DEV),'fa','fr') if r[key]>base[key]]
        if not (r['clean']<base['clean'] or r['noise']<base['noise']):reasons.append('no strict primary improvement')
        summary.append(dict(**r,eligible=not reasons,reason='|'.join(reasons)))
    for filename,rows in [('archives',archive),('fold-cells',folds),('pooled-cells',pooled),('settings',settings),
                          ('pair-shifts',shifts),('summary',summary)]:save(folder/(filename+'.csv'),rows)
    print(db,[(r['candidate'],r['eligible']) for r in summary],round(perf_counter()-start,2),flush=True)
    return summary

def main():
    digest=sha(PROTOCOL)
    rows=[r for db in DB[1:] for r in evaluate(db)]
    assert len(rows)==20 and digest==sha(PROTOCOL)
    save(OUT/'development-summary.csv',rows)
    (OUT/'screen-receipt.json').write_text(json.dumps(dict(protocol_sha256=digest,
        eligible=[r['candidate'] for r in rows if r['eligible']],summary_sha256=sha(OUT/'development-summary.csv')),indent=2))

if __name__=='__main__':main()
