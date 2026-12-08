"""Run both independent sensor-3 studies on the ten development folds."""
import ctypes as ct
import gzip
import math
from collections import Counter,defaultdict
from itertools import combinations
from statistics import mean

import projection_noise_evaluate as native
from dist_diagnostics import auc
from dist_screen import counts,eer,audit_gz
from goal_score import calibrated_path
from restore_ridges import *

MODES=[(m,s,'both') for m,s in PRIMARY]+[('g40',s,d) for s in DEV for d in ('enroll','probe')]
ZERO=native.MATRIX()


def initialise():
    helper=WORK/'restore-math.dll'
    run('g++','-O3','-std=c++17','-shared','-static','-Wl,--no-insert-timestamp','-I'+str(SOURCE/'src'),
        CODE/'projection_noise_math.cpp',CODE/'restore_fit.cpp',SOURCE/'src/matching/fingerprint_matcher.cpp','-o',helper)
    lib=ct.CDLL(str(helper))
    lib.fit_restore.argtypes=[ct.c_void_p,ct.c_void_p,ct.c_int,ct.c_void_p,ct.c_void_p]
    lib.residual.argtypes=[ct.c_void_p,ct.c_void_p]
    lib.branches.argtypes=[ct.c_void_p,ct.c_void_p,ct.c_void_p]
    study=ct.CDLL(str(LIB))
    study.StudyRestoreWeights.argtypes=[ct.c_void_p]
    native.TOOLS=lib
    native.NATIVE=study.KISA_Compare
    native.NATIVE.argtypes=[ct.c_void_p]*5
    return lib,study


def bank_lookup():
    lookup={}
    for row in read(OUT/'template-and-zero-parity.csv'):
        p=ROOT/row['reference_bank']
        assert sha(p)==row['bank_sha256']
        if row['study_bank']:assert sha(ROOT/row['study_bank'])==row['bank_sha256']
        lookup[row['db'],row['mode'],int(row['seed'])]=p
    return lookup


def ridge_lookup():
    evidence={}
    for row in read(OUT/'ridge-inputs.csv'):
        p=OUT/'ridge-evidence'/row['path']
        assert sha(p)==row['sha256']
        table={}
        for r in read(p):
            a,b,c,d=[int(r[key]) for key in ('agreed_forward','edges_forward','agreed_reverse','edges_reverse')]
            table[int(r['i']),int(r['j'])]=(a/b+c/d)/2 if b>=3 and d>=3 else None
        assert len(table)==780
        evidence[row['mode'],int(row['seed']),row['direction']]=table
    return evidence


def ridge_neutral(evidence,ids):
    values=[]
    for m,s in [('clean',0)]+TRAIN:
        groups=defaultdict(list)
        for (i,j),value in evidence[m,s,'both'].items():
            if value is not None and {101+i//8,101+j//8}<=set(ids):
                groups[i//8==j//8].append(value)
        assert set(groups)=={True,False}
        values.extend(mean(group) for group in groups.values())
    return mean(values)


def fit(lookup,ids,label,lib):
    slots=[i for i in range(80) if 101+i//8 in ids]
    def vectors(mode,seed):
        data=lookup[SENSOR,mode,seed].read_bytes()
        return b''.join(data[i*2056+8:(i+1)*2056] for i in slots)
    x=ct.create_string_buffer(vectors('clean',0))
    y=ct.create_string_buffer(b''.join(vectors(m,s) for m,s in TRAIN))
    mat=native.MATRIX();energies=(ct.c_double*8)()
    assert lib.fit_restore(x,y,len(slots),mat,energies)==1
    path=WORK/'training'/(label+'.bin')
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_bytes(bytes(mat))
    return path,sum(energies[:4]),sum(energies[4:])


def frames(p,db,mat):
    package=calibrated_path(db,'package')
    base=native.prepared(p,None,False,package)
    if mat is None:return base
    transformed=native.prepared(p,mat,False,package)
    # Native matcher receives the original v3 bytes. Branch diagnostics apply
    # the fold and package transforms independently to their own float copy.
    return {i:(frame,transformed[i][1]) for i,(frame,_) in base.items()}


def matched(lookup,db,cell,ids,mat=None):
    m,s,d=cell
    a=lookup[db,'clean',0] if d=='probe' else lookup[db,m,s]
    b=lookup[db,'clean',0] if d=='enroll' else lookup[db,m,s]
    return native.scores(frames(a,db,mat),frames(b,db,mat),ids,db)


def reconstruction(lookup,ids,m,s,path):
    # Same-capture diagnostics only. Recognition metrics below always use i<j.
    clean=native.prepared(lookup[SENSOR,'clean',0],None,False,None)
    base=native.prepared(lookup[SENSOR,m,s],None,False,None)
    changed=native.prepared(lookup[SENSOR,m,s],path,False,None)
    values=[[],[]]
    for i in clean:
        if 101+i//8 not in ids:continue
        for out,frameset in zip(values,(base,changed)):
            out.append(sum((v-w)**2 for v,w in zip(clean[i][1],frameset[i][1]))/512)
    return list(map(mean,values))


def ridge_score(k,value,neutral):
    return k if value is None else min(1000,max(0,math.floor(k+10*(value-neutral)+.5)))


def summary(pooled,arm):
    data=[r for r in pooled if r['arm']==arm and r['direction']=='both']
    assert len(data)==13
    return dict(arm=arm,clean=data[0]['eer_pct'],noise=mean(r['eer_pct'] for r in data[1:]),
        **{f'noise_{s}':mean(r['eer_pct'] for r in data if r['seed']==s) for s in DEV},
        **{k:sum(r[k] for r in data) for k in ('fa','fr')})


def reasons(row,base):
    result=[k for k in ('clean','noise_13217','noise_13219','fa','fr') if row[k]>base[k]+1e-10]
    if all(row[k]>=base[k]-1e-10 for k in ('clean','noise')):result.append('no_strict_gain')
    return result


def main():
    lib,study=initialise()
    lookup=bank_lookup()
    evidence=ridge_lookup()
    development=CFG['development']
    study.StudyRestoreWeights(ZERO)
    ref={cell:matched(lookup,SENSOR,cell,development) for cell in MODES}
    models={};training=[];drifts=[];rows=[];pooled=[];aucs=[];shifts=[];focus=[]
    for a,b in FOLDS:
        ids=[i for i in development if i not in (a,b)]
        p,t,k=fit(lookup,ids,f'{a}-{b}',lib)
        neutral=ridge_neutral(evidence,ids)
        cut=eer((ij,x[0]) for ij,x in ref['clean',0,'both'].items() if all(101+i//8 in ids for i in ij))[1]
        models[a,b]=(p,neutral,cut)
        training.append(dict(hold_a=a,hold_b=b,train_ids='|'.join(map(str,ids)),captures=8*len(ids),seed=13513,
            ridge_neutral=neutral,cutoff=cut,weight_sha256=sha(p),weights=str(p.relative_to(ROOT)),
            restore_target_variance_texture=t,restore_target_variance_minutiae=k))
        for m,s in PRIMARY:
            before,after=reconstruction(lookup,[a,b],m,s,p)
            drifts.append(dict(hold_a=a,hold_b=b,mode=m,seed=s,baseline_mse=before,restore_mse=after))
    save(OUT/'training.csv',training);save(OUT/'reconstruction.csv',drifts)
    # Verify active nonzero study coefficients on other sensors, including real
    # cross-sensor comparisons of each sensor pairing, using unchanged v3 data.
    study.StudyRestoreWeights(native.load_matrix(models[FOLDS[0]][0]))
    regression=[]
    for db in DB[:2]:
        for m,s in PRIMARY:
            p=lookup[db,m,s]
            x=banks.native(p,p,DIST,db)
            y=matched(lookup,db,(m,s,'both'),development)
            assert x.keys()==y.keys() and len(y)==780 and all(x[ij][0]==v[0] for ij,v in y.items())
            # goal_native serializes real branch diagnostics at 15 significant
            # digits, whereas the KISA return is an exact integer milli-score.
            branch_diff=max(abs(x[ij][k]-v[k]) for ij,v in y.items() for k in (1,2))
            assert branch_diff<1e-14
            regression.append(dict(db=db,mode=m,seed=s,pairs=len(x),differences=0,
                                   max_branch_serialization_difference=branch_diff,sha256=sha(p)))
    save(OUT/'unaffected-active.csv',regression)
    deployed=ct.CDLL(str(DIST)).KISA_Compare
    deployed.argtypes=[ct.c_void_p]*5
    mixed=[]
    for l,r in combinations(DB,2):
        for m,s in [('clean',0),('g40',DEV[0])]:
            x=native.prepared(lookup[l,m,s],None,False,None)
            y=native.prepared(lookup[r,m,s],None,False,None)
            calls=0
            for i,j in combinations(x,2):
                for a,b in [(x[i][0],y[j][0]),(y[j][0],x[i][0])]:
                    values=[]
                    for compare in (deployed,native.NATIVE):
                        err=ct.c_int();v=ct.c_double();msg=ct.create_string_buffer(256)
                        assert compare(a,b,ct.byref(v),ct.byref(err),msg)==1 and not err.value
                        values.append(v.value)
                    assert values[0]==values[1]
                    calls+=1
            mixed.append(dict(left=l,right=r,mode=m,seed=s,comparisons=calls,differences=0))
    save(OUT/'cross-sensor.csv',mixed)
    archive=OUT/'development-pairs.csv.gz';total=0
    with gzip.open(archive,'wt',newline='') as stream:
        w=csv.writer(stream)
        w.writerow('arm,hold_a,hold_b,mode,seed,direction,finger_a,shot_a,finger_b,shot_b,cutoff,dist,score,dist_accept,accept,dist_texture,texture,dist_minutiae,minutiae,ridge_agreement'.split(','))
        for cell,base in ref.items():
            m,s,d=cell
            groups=defaultdict(list);changes=defaultdict(Counter);focused=defaultdict(Counter)
            for (a,b),(p,neutral,cut) in models.items():
                study.StudyRestoreWeights(native.load_matrix(p))
                restore=matched(lookup,SENSOR,cell,[a,b],p)
                local=defaultdict(list);near=[[],[]]
                for (i,j),(kr,tr,mr) in restore.items():
                    k0,t0,m0=base[i,j]
                    v=evidence[cell][i,j];kg=ridge_score(k0,v,neutral)
                    genuine=i//8==j//8
                    if v is not None and abs(k0-cut)<=35:
                        near[0].append((k0,genuine));near[1].append((kg,genuine))
                    scores={'dist':(k0,t0,m0),'restore':(kr,tr,mr),'ridges':(kg,t0,m0)}
                    for arm,(k,t,mi) in scores.items():
                        local[arm].append((i,j,k,cut))
                        old,new=k0>=cut,k>=cut
                        if old!=new:
                            key=('recovered_' if new==genuine else 'new_')+('fr' if genuine else 'fa')
                            changes[arm][key]+=1
                        f1,f2=101+i//8,101+j//8
                        if (f1,f2) in [(102,106),(104,108)] or f1==f2==106 and (i%8,j%8) in [(1,2),(1,4)]:
                            tag=f'{f1}-{f2}' if f1!=f2 else f'106_{1+i%8}-106_{1+j%8}'
                            group=focused[arm,tag]
                            group['n']+=1;group['old_error']+=old!=genuine;group['error']+=new!=genuine
                        w.writerow([arm,a,b,m,s,d,f1,i%8+1,f2,j%8+1,cut,k0,k,int(old),int(new),t0,t,m0,mi,v])
                        total+=1
                for arm,data in local.items():
                    assert len(data)==120
                    groups[arm].extend(data)
                    rows.append(dict(db=SENSOR,split='dev-held-two',hold_a=a,hold_b=b,arm=arm,mode=m,seed=s,direction=d,
                        angle=0,fixed_threshold=cut/1000,threshold_source='complementary three IDs dist clean',**counts(data)))
                aucs.append(dict(hold_a=a,hold_b=b,mode=m,seed=s,direction=d,near_valid=len(near[0]),
                    genuine=sum(y for _,y in near[0]),impostor=sum(not y for _,y in near[0]),dist_auc=auc(near[0]),ridge_auc=auc(near[1])))
            for arm,data in groups.items():
                pooled.append(dict(db=SENSOR,arm=arm,mode=m,seed=s,direction=d,**counts(data)))
                shifts.append(dict(arm=arm,mode=m,seed=s,direction=d,**{k:changes[arm][k] for k in ('new_fa','recovered_fa','new_fr','recovered_fr')}))
            focus.extend(dict(arm=arm,pair=pair,mode=m,seed=s,direction=d,**v) for (arm,pair),v in focused.items())
    for name,table in [('cells',rows),('pooled',pooled),('near-threshold-auc',aucs),('error-changes',shifts),('focus-errors',focus),
                       ('archive',[audit_gz(archive,total)])]:save(OUT/(name+'.csv'),table)
    near=[r for r in aucs if r['mode']=='clean' and r['dist_auc'] is not None]
    differences=[r['ridge_auc']-r['dist_auc'] for r in near]
    improvement=sum(d>1e-12 for d in differences)
    passes_auc=improvement>=2 and mean(differences)>1e-12 if differences else False
    banks.dump(OUT/'geometry-screen.json',dict(eligible_folds=len(near),improved=improvement,
        mean_delta_auc=mean(differences) if differences else None,passed=passes_auc))
    decisions=[];base=summary(pooled,'dist')
    prior=next(r for r in read(ROOT/'log/fvc-projection-noise/selection.csv') if r['db']==SENSOR and r['arm']=='deployed-package')
    assert all(abs(float(prior[k])-base[k])<1e-10 for k in ('clean','noise','fa','fr'))
    for arm in ['dist','restore','ridges']:
        row=summary(pooled,arm)
        bad=reasons(row,base) if arm!='dist' else ['reference']
        if arm=='ridges' and not passes_auc:bad.append('near_auc')
        decisions.append(dict(**row,passed=int(not bad),reason='|'.join(bad)))
    save(OUT/'selection.csv',decisions)
    print(decisions,flush=True)


if __name__=='__main__':main()
