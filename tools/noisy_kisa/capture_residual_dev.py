"""Validate controls, train ten disjoint folds and compare actual KISA scores."""
import csv
import gzip
import statistics
import time
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations

from capture_residual_build import (CFG,DB,DIST,EVEN,GATE,LAST,LIB,MODES,OUT,PREVIOUS,ROOT,SENSOR,TONE,WORK,
                                    banks,configure,data,read,save,sha)
from capture_residual_math import development_banks,expected,frames,held_pairs,initialise,keys,train
from dist_screen import audit_gz,counts,eer
from goal_score import calibrated_path
from noise_gate_screen import compare_raw,matcher,payload
from restore_ridges_screen import reasons,summary
from tone_features import PRIMARY,ROT


def fresh(table):
    banks.WORK=WORK
    def fetch(job):
        db,m,s=job
        p=banks.collect_bank('active',LIB,db,m,s,EVEN)
        known,old=table[job]
        assert p.read_bytes()==known.read_bytes()
        table[job]=p,old
        return dict(db=db,mode=m,seed=s,images=40,path=str(p.relative_to(ROOT)),sha256=sha(p),differences=0)
    jobs=[(db,m,s) for db in DB for m,s in [('clean',0),('g40',13217)]]
    with ThreadPoolExecutor(3) as pool:save(OUT/'development-extraction.csv',list(pool.map(fetch,jobs)))


def reference():
    p=LAST/'development-pairs.csv.gz'
    info=audit_gz(p,28800)
    assert {k:str(v) for k,v in info.items()}==read(LAST/'archive.csv')[0]
    with gzip.open(p,'rt',newline='') as f:
        return {(int(r['hold_a']),int(r['hold_b']),r['mode'],int(r['seed']),r['direction'],int(r['i']),int(r['j']))
                :(int(r['dist']),int(r['sign']),int(r['cutoff'])) for r in csv.DictReader(f)}


def control_checks(dll,dist,table,folds,history,scenarios):
    package=calibrated_path(SENSOR,'package')
    previous=matcher(PREVIOUS);rows=[]
    frozen=data(LAST/'frozen.json');fullmat=GATE/'final-restore.bin'
    assert sha(fullmat)==frozen['restore']
    for m,s in PRIMARY:
        bank,old=table[SENSOR,m,s]
        rep=frames(old,bank,package,fullmat,'full',frozen['cut']);p=payload(bank)
        for i,j in held_pairs(CFG['dev_ids']):
            assert compare_raw(previous.KISA_Compare,p[i],p[j])==expected(rep,rep,i,j,'full',SENSOR)[0]
        rows.append(dict(control='previous frozen DLL, full-even fit',fold='all-even',mode=m,seed=s,direction='both',pairs=780,differences=0))
    path=WORK/'zero.bin';path.write_bytes(bytes(16384*4))
    clean=payload(table[SENSOR,'clean',0][1])
    for fold,(ids,cut,op,mat) in folds.items():
        measured=eer(((i,j),compare_raw(dist.KISA_Compare,clean[i],clean[j])) for i,j in held_pairs(ids))[1]
        assert measured==op
        for arm,weights,col in [('dist',mat,0),('full',mat,1),('pair',path,0)]:
            configure(dll,arm,weights,cut)
            for m,s,d in scenarios:
                (l,r)=keys(m,s,d)
                a=payload(table[SENSOR,*l][0]);b=payload(table[SENSOR,*r][0])
                for i,j in held_pairs(fold):
                    ref=history[*fold,m,s,d,i,j]
                    assert ref[2]==op and compare_raw(dll.KISA_Compare,a[i],b[j])==ref[col]
                rows.append(dict(control={'dist':'A zero','full':'A 100% prior fold','pair':'B zero'}[arm],
                    fold=f'{fold[0]}-{fold[1]}',mode=m,seed=s,direction=d,pairs=120,differences=0))
    save(OUT/'control-parity.csv',rows)


def regression(dll,dist,table,arm,mat,cut):
    configure(dll,arm,mat,cut);rows=[]
    for db in DB[:2]:
        for m,s in PRIMARY:
            new,old=map(payload,table[db,m,s])
            for i,j in held_pairs(CFG['dev_ids']):
                assert compare_raw(dll.KISA_Compare,new[i],new[j])==compare_raw(dist.KISA_Compare,old[i],old[j])
            rows.append(dict(arm=arm,left=db,right=db,mode=m,seed=s,pairs=780,differences=0))
    for db1,db2 in combinations(DB,2):
        for m,s in [('clean',0),('g40',13217)]:
            n1,o1=map(payload,table[db1,m,s]);n2,o2=map(payload,table[db2,m,s])
            for i,j in held_pairs(CFG['dev_ids']):
                for x,y,a,b in [(n1[i],n2[j],o1[i],o2[j]),(n2[j],n1[i],o2[j],o1[i])]:
                    assert compare_raw(dll.KISA_Compare,x,y)==compare_raw(dist.KISA_Compare,a,b)
            rows.append(dict(arm=arm,left=db1,right=db2,mode=m,seed=s,pairs=1560,differences=0))
    return rows


def mixed_templates(dll,table,arm,mat,cut,fold,op):
    rows=[];pkg=calibrated_path(SENSOR,'package')
    for m,s in [('clean',0),('g40',13217),('g40',13219)]:
        bank,old=table[SENSOR,m,s]
        for a,b,d in [(old,bank,'old-new'),(bank,old,'new-old')]:
            l,r=payload(a),payload(b)
            x,y=frames(old,a,pkg,mat,arm,cut),frames(old,b,pkg,mat,arm,cut)
            items=[]
            for i,j in held_pairs(fold):
                value=compare_raw(dll.KISA_Compare,l[i],r[j])
                assert value==expected(x,y,i,j,arm,SENSOR)[0]
                items.append((i,j,value,op))
            rows.append(dict(arm=arm,hold_a=fold[0],hold_b=fold[1],mode=m,seed=s,direction=d,
                             pairs=len(items),differences=0,**counts(items)))
    return rows


def screen():
    assert len(read(OUT/'off-parity.csv'))==6 and sha(LIB)==data(OUT/'development-build.json')['dll']
    trainer=initialise();table=development_banks();fresh(table)
    historical=reference()
    scenarios=[(m,s,'both') for m,s in PRIMARY]+[('g40',s,d) for s in CFG['dev_seeds'] for d in ('enroll','probe')]+[(m,s,'probe') for m,s in ROT]
    folds={}
    for r in read(TONE/'training.csv'):
        a,b=int(r['hold_a']),int(r['hold_b'])
        ids=sorted(set(CFG['dev_ids'])-{a,b})
        assert ids==list(map(int,r['training_ids'].split('|')))
        mat=ROOT/f'build/fvc2004-restore-ridges/training/{a}-{b}.bin';assert sha(mat)==r['restore_sha256']
        folds[a,b]=ids,max(int(r['minimum']),int(r['magnitude'])),int(r['op']),mat
    dll=matcher(LIB);dist=matcher(DIST);pkg=calibrated_path(SENSOR,'package')
    control_checks(dll,dist,table,folds,historical,scenarios)
    print('0%, 100%, B zero and previous binary reproduce controls',flush=True)
    details=[];pooled=defaultdict(list);compat=[];unchanged=[];training=[];shifts=defaultdict(Counter)
    latency=defaultdict(list);losslog=[];archives=[];n=changed=0
    rawpath=OUT/'development-pairs.csv.gz';change_path=OUT/'development-changed.csv.gz'
    with gzip.open(rawpath,'wt',newline='') as f,gzip.open(change_path,'wt',newline='') as q:
        w=csv.writer(f);v=csv.writer(q)
        cols='db,hold_a,hold_b,arm,mode,seed,direction,angle,finger_a,shot_a,finger_b,shot_b,cutoff,dist,score,dist_accept,accept,dist_texture,dist_minutiae,texture,minutiae,effective_minutiae'.split(',')
        w.writerow(cols);v.writerow(cols)
        for fold,(ids,cut,op,fullmat) in folds.items():
            a,b=fold
            bm,trace=train(trainer,table,ids,pkg,f'{a}-{b}')
            training.append(dict(hold_a=a,hold_b=b,training_ids='|'.join(map(str,ids)),images=7*8*len(ids),
                train_seed=13513,steps=120,triplets_per_step=18*len(ids),fixed_threshold=op/1000,threshold_source='dist train IDs clean',
                magnitude_threshold=cut,restoration_sha256=sha(fullmat),pair_sha256=sha(bm)))
            losslog.extend(dict(hold_a=a,hold_b=b,step=k+1,batch_loss=val) for k,val in enumerate(trace))
            for arm,mat in [('dist',fullmat),('full',fullmat),('half',fullmat),('pair',bm)]:
                configure(dll,arm,mat,cut)
                if arm in ('half','pair'):
                    compat+=mixed_templates(dll,table,arm,mat,cut,fold,op)
                    if fold==next(iter(folds)):unchanged+=regression(dll,dist,table,arm,mat,cut)
                for m,s,d in scenarios:
                    lk,rk=keys(m,s,d)
                    lp,lo=table[SENSOR,*lk];rp,ro=table[SENSOR,*rk]
                    l,r=payload(lp),payload(rp)
                    x,y=frames(lo,lp,pkg,mat,arm,cut),frames(ro,rp,pkg,mat,arm,cut)
                    items=[]
                    for i,j in held_pairs(fold):
                        measure=m=='g40' and s==13217 and d=='both'
                        if measure:start=time.perf_counter_ns()
                        score=compare_raw(dll.KISA_Compare,l[i],r[j])
                        if measure:latency[arm].append(time.perf_counter_ns()-start)
                        independent,t0,m0,t1,m1,eff=expected(x,y,i,j,arm,SENSOR)
                        assert score==independent,(arm,fold,m,s,i,j,score,independent)
                        base,full,_=historical[a,b,m,s,d,i,j]
                        if arm in ('dist','full'):assert score==(base if arm=='dist' else full)
                        if arm=='half' and m=='clean':assert score==base
                        old,new=base>=op,score>=op
                        rec=[SENSOR,a,b,arm,m,s,d,int(m[3:]) if m.startswith('rot') else 0,101+i//8,i%8+1,101+j//8,j%8+1,
                             op,base,score,int(old),int(new),t0,m0,t1,m1,eff]
                        w.writerow(rec);n+=1
                        if old!=new:
                            v.writerow(rec);changed+=1
                            outcome=('recovered_' if new==(i//8==j//8) else 'new_')+('fr' if i//8==j//8 else 'fa')
                            shifts[arm,m,s,d,101+i//8,101+j//8][outcome]+=1
                        items.append((i,j,score,op))
                    details.append(dict(db=SENSOR,arm=arm,split='development two held',hold_a=a,hold_b=b,mode=m,seed=s,direction=d,
                        angle=int(m[3:]) if m.startswith('rot') else 0,fixed_threshold=op/1000,threshold_source='dist complementary 3 IDs clean',**counts(items)))
                    pooled[arm,m,s,d]+=items
            print('fold',a,b,flush=True)
    assert n==115200
    archives=[audit_gz(rawpath,n),audit_gz(change_path,changed)]
    rows=[dict(arm=arm,db=SENSOR,mode=m,seed=s,direction=d,**counts(items)) for (arm,m,s,d),items in pooled.items()]
    results=[]
    for arm in MODES:
        metrics=summary(rows,arm)
        if arm=='dist':base=metrics
        failed=reasons(metrics,base) if arm in ('half','pair') else ['control']
        results.append(dict(**metrics,median_compare_us=statistics.median(latency[arm])/1000,passed=int(not failed),reason='|'.join(failed)))
    for name,items in [('selection',results),('training',training),('training-loss',losslog),('cells',details),('pooled',rows),('regression',unchanged),
                       ('compatibility',compat),('archives',archives),('changed-fingers',[dict(arm=arm,mode=m,seed=s,direction=d,finger_a=a,finger_b=b,
                         **{k:c[k] for k in ('new_fa','recovered_fa','new_fr','recovered_fr')}) for (arm,m,s,d,a,b),c in shifts.items()])]:
        save(OUT/(name+'.csv'),items)
    eligible=[r for r in results if r['passed']]
    best=min(eligible,key=lambda r:(r['noise'],r['clean'],r['median_compare_us'],r['arm']!='half')) if eligible else None
    banks.dump(OUT/'decision.json',dict(winner=best['arm'] if best else None,protocol=sha(OUT/'protocol.json'),selection=sha(OUT/'selection.csv'),
        controls=sha(OUT/'control-parity.csv'),development_dll=sha(LIB),native_checks=n,pair_archive=archives[0]['uncompressed_sha256']))
    print(results,flush=True)


if __name__=='__main__':screen()
