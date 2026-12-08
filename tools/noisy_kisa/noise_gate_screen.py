"""Compare selective restoration with the paired historical controls at fixed cutoffs."""
import csv
import ctypes as ct
import gzip
import json
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import combinations
from statistics import mean

import projection_noise_evaluate as vectors
from dist_screen import counts, eer, audit_gz
from goal_score import calibrated_path
from noise_gate_build import (CFG, DB, DEV, DIST, EVEN, LIB, NOISE, OUT, PRIMARY, PRIOR, ROOT,
                             SENSOR, WORK, banks, read, save, sha)
from restore_ridges_screen import reasons, summary


def matcher(path):
    dll=ct.CDLL(str(path))
    dll.KISA_Compare.argtypes=[ct.c_void_p]*5
    return dll


def setup():
    path=ROOT/'build/fvc2004-restore-ridges/restore-math.dll'
    hashes={r['path']:r['sha256'] for r in read(PRIOR/'reproduction.csv')}
    assert sha(path)==hashes[str(path.relative_to(ROOT))]
    helpers=ct.CDLL(str(path))
    helpers.residual.argtypes=[ct.c_void_p,ct.c_void_p]
    helpers.branches.argtypes=[ct.c_void_p]*3
    vectors.TOOLS=helpers
    dll=matcher(LIB)
    dll.StudyNoiseGate.argtypes=[ct.c_void_p,ct.c_int]
    return dll,matcher(DIST)


def threshold(levels,ids):
    def samples(mode,seed):
        return [v for i,v in levels[mode,seed].items() if 101+i//8 in ids]
    negative=samples('clean',0)+samples('g5',13513)+samples('g20',13513)
    positive=samples('g40',13513)+samples('speckle',13513)
    ceiling=max(samples('clean',0))
    def loss(t):
        return 2*sum(q>=t for q in negative)+3*sum(q<t for q in positive)
    t=min(range(ceiling+1,257),key=lambda x:(loss(x),-x))
    return t,ceiling,loss(t)/(4*len(negative))


def prior_pairs():
    receipt=read(PRIOR/'archive.csv')[0]
    path=PRIOR/receipt['path']
    assert sha(path)==receipt['sha256']
    result=defaultdict(dict)
    with gzip.open(path,'rt',newline='') as f:
        for r in csv.DictReader(f):
            if r['arm']=='ridges':continue
            cell=(r['mode'],int(r['seed']),r['direction'])
            fold=int(r['hold_a']),int(r['hold_b'])
            i=(int(r['finger_a'])-101)*8+int(r['shot_a'])-1
            j=(int(r['finger_b'])-101)*8+int(r['shot_b'])-1
            result[r['arm'],fold,cell][i,j]=int(r['score'])
    return result


@lru_cache(maxsize=115)
def payload(path):
    data=bytearray(path.read_bytes())
    return {i:(ct.c_ubyte*2056).from_buffer(data,i*2056) for i in range(80) if data[i*2056]}


def choose_frames(new,old,package,mat,cut,tagged=True):
    raw=vectors.prepared(old,None,False,package)
    restored=vectors.prepared(old,mat,False,package) if mat else raw
    encoded=payload(new)
    actual={};expected={};enabled={}
    for i,(frame,_) in raw.items():
        f=encoded[i]
        if f[4]==4:
            assert f[5]>0
            level=f[5]
        else:level=0
        on=mat is not None and level>=cut
        transformed=restored[i] if on else raw[i]
        actual[i]=(f if tagged else frame,transformed[1])
        expected[i]=transformed
        enabled[i]=int(on)
    return actual,expected,enabled


def score(dll,a,b,ids,db):
    vectors.NATIVE=dll.KISA_Compare
    return vectors.scores(a,b,ids,db)


def compare_raw(func,a,b):
    result=ct.c_double();error=ct.c_int();message=ct.create_string_buffer(256)
    assert func(a,b,ct.byref(result),ct.byref(error),message)==1 and error.value==0,message.value
    return round(1000*result.value)


def load_inputs():
    table={}
    for r in read(OUT/'banks.csv'):
        new,old=ROOT/r['bank'],ROOT/r['original']
        assert sha(new)==r['sha256'] and sha(old)==r['original_sha256']
        table[r['db'],r['mode'],int(r['seed'])]=new,old
    levels=defaultdict(dict)
    for r in read(OUT/'image-quality.csv'):levels[r['mode'],int(r['seed'])][int(r['i'])]=int(r['q'])
    return table,levels


def regression(dll,dist,table):
    ids=CFG['development']
    rows=[];mixed=[]
    for db in DB[:2]:
        for m,s in PRIMARY:
            new,old=table[db,m,s]
            assert sha(new)==sha(old)
            x,y=payload(new),payload(old)
            pairs=list(combinations(x,2))
            assert len(pairs)==780
            assert all(compare_raw(dll.KISA_Compare,x[i],x[j])==compare_raw(dist.KISA_Compare,y[i],y[j]) for i,j in pairs)
            rows.append(dict(db=db,mode=m,seed=s,templates=8*len(ids),pairs=len(pairs),template_differences=0,score_differences=0))
    for l,r in combinations(DB,2):
        for m,s in [('clean',0),('g40',DEV[0])]:
            ln,lo=map(payload,table[l,m,s]);rn,ro=map(payload,table[r,m,s]);n=0
            for i,j in combinations(ln,2):
                for a,b,c,d in [(ln[i],rn[j],lo[i],ro[j]),(rn[j],ln[i],ro[j],lo[i])]:
                    assert compare_raw(dll.KISA_Compare,a,b)==compare_raw(dist.KISA_Compare,c,d)
                    n+=1
            mixed.append(dict(left=l,right=r,mode=m,seed=s,pairs=n,score_differences=0))
    save(OUT/'unaffected.csv',rows);save(OUT/'cross-sensor.csv',mixed)


def screen():
    dll,dist=setup()
    table,levels=load_inputs();history=prior_pairs()
    ids=CFG['development'];package=calibrated_path(SENSOR,'package')
    models={};train=[];activations=[];detail=[];pooled=[];shifts=[];compat=[]
    clean=table[SENSOR,'clean',0][1]
    old=vectors.prepared(clean,None,False,package)
    clean_scores=score(dist,old,old,ids,SENSOR)
    for r in read(PRIOR/'training.csv'):
        a,b=int(r['hold_a']),int(r['hold_b'])
        fit_ids=set(ids)-{a,b}
        assert fit_ids==set(map(int,r['train_ids'].split('|')))
        weight=ROOT/r['weights']
        assert sha(weight)==r['weight_sha256']
        t,ceiling,loss=threshold(levels,fit_ids)
        cut=eer((ij,value[0]) for ij,value in clean_scores.items() if all(101+i//8 in fit_ids for i in ij))[1]
        assert cut==int(r['cutoff'])
        models[a,b]=(t,cut,weight)
        train.append(dict(hold_a=a,hold_b=b,training_ids=r['train_ids'],threshold=t,max_train_clean=ceiling,
            balanced_training_error=loss,kisa_cutoff=cut,restore_sha256=sha(weight)))
        for m,s in PRIMARY:
            samples=[v for i,v in levels[m,s].items() if 101+i//8 in (a,b)]
            activations.append(dict(hold_a=a,hold_b=b,mode=m,seed=s,threshold=t,images=len(samples),active=sum(q>=t for q in samples)))
    save(OUT/'thresholds.csv',train);save(OUT/'activation.csv',activations)
    first=next(iter(models.values()))
    dll.StudyNoiseGate(vectors.load_matrix(first[2]),first[0])
    regression(dll,dist,table)
    archive=OUT/'development-pairs.csv.gz';n=0
    modes=[(m,s,'both') for m,s in PRIMARY]+[('g40',s,d) for s in DEV for d in ('enroll','probe')]
    with gzip.open(archive,'wt',newline='') as f:
        w=csv.writer(f)
        w.writerow('hold_a,hold_b,mode,seed,direction,i,j,finger_a,shot_a,finger_b,shot_b,q_a,q_b,gate_a,gate_b,noise_threshold,cutoff,dist,restore,gate,dist_accept,gate_accept,dist_texture,gate_texture,dist_minutiae,gate_minutiae'.split(','))
        for cell in modes:
            m,s,d=cell
            left=('clean',0) if d=='probe' else (m,s)
            right=('clean',0) if d=='enroll' else (m,s)
            groups=defaultdict(list);errors=Counter()
            for fold,(t,cut,mat) in models.items():
                dll.StudyNoiseGate(vectors.load_matrix(mat),t)
                def frames(key):return choose_frames(*table[SENSOR,*key],package,mat,t)
                a,ea,ga=frames(left);b,eb,gb=frames(right)
                candidate=score(dll,a,b,fold,SENSOR)
                independent=score(dist,ea,eb,fold,SENSOR)
                assert candidate==independent and len(candidate)==120
                old_a=vectors.prepared(table[SENSOR,*left][1],None,False,package)
                old_b=vectors.prepared(table[SENSOR,*right][1],None,False,package)
                baseline=score(dist,old_a,old_b,fold,SENSOR)
                previous=score(dist,vectors.prepared(table[SENSOR,*left][1],mat,False,package),
                                    vectors.prepared(table[SENSOR,*right][1],mat,False,package),fold,SENSOR)
                if m in ('clean','g40') and d=='both':
                    for label,x,y,expected_x,expected_y in [('old-new',old_a,b,old_a,eb),('new-old',a,old_b,ea,old_b)]:
                        native=score(dll,x,y,fold,SENSOR)
                        assert native==score(dist,expected_x,expected_y,fold,SENSOR)
                        compat.append(dict(mode=m,seed=s,hold_a=fold[0],hold_b=fold[1],direction=label,
                                           pairs=len(native),oracle_differences=0))
                for arm,values in [('dist',baseline),('restore',previous),('gate',candidate)]:
                    if arm!='gate':assert {ij:x[0] for ij,x in values.items()}==history[arm,fold,cell]
                    items=[(i,j,x[0],cut) for (i,j),x in values.items()]
                    detail.append(dict(db=SENSOR,split='dev-held-two',hold_a=fold[0],hold_b=fold[1],arm=arm,mode=m,seed=s,
                        direction=d,angle=0,fixed_threshold=cut/1000,threshold_source='dist clean complementary three IDs',**counts(items)))
                    groups[arm].extend(items)
                for (i,j),(k,tx,mi) in candidate.items():
                    base,ot,om=baseline[i,j];old,new=base>=cut,k>=cut
                    if old!=new:errors[('recovered_' if new==(i//8==j//8) else 'new_')+('fr' if i//8==j//8 else 'fa')]+=1
                    w.writerow([*fold,m,s,d,i,j,101+i//8,i%8+1,101+j//8,j%8+1,levels[left][i],levels[right][j],ga[i],gb[j],
                                t,cut,base,previous[i,j][0],k,int(old),int(new),ot,tx,om,mi])
                    n+=1
            for arm,items in groups.items():
                pooled.append(dict(db=SENSOR,arm=arm,mode=m,seed=s,direction=d,**counts(items)))
            shifts.append(dict(mode=m,seed=s,direction=d,**{k:errors[k] for k in ('new_fa','recovered_fa','new_fr','recovered_fr')}))
    save(OUT/'cells.csv',detail);save(OUT/'pooled.csv',pooled);save(OUT/'error-shifts.csv',shifts)
    save(OUT/'compatibility.csv',compat);save(OUT/'archive.csv',[audit_gz(archive,n)])
    rows=[];base=summary(pooled,'dist')
    for arm in ('dist','restore','gate'):
        r=summary(pooled,arm);why=reasons(r,base) if arm!='dist' else ['reference']
        rows.append(dict(**r,passed=int(arm=='gate' and not why),reason='|'.join(why)))
    save(OUT/'selection.csv',rows)
    print(rows,flush=True)


if __name__=='__main__':screen()
