"""Cross-fit a single auxiliary matcher on the locked FVC2004 development protocol."""
import csv
import gzip
import json
import math
from collections import defaultdict
from itertools import combinations
from statistics import mean

from dist_screen import audit_gz, counts, eer
from goal_banks import DB as SENSORS, input_rows, read, save, sha
from mcc_inputs import ALL, CFG, DB, DIST, IDS, NOISE, OUT, PRIMARY, PRIOR, ROOT, TRAIN, output_paths
from noise_gate_screen import compare_raw, matcher, payload
from restore_ridges_screen import reasons, summary


def finger(i):
    return 101+i//8


def key(row):
    return tuple((int(row['finger_'+side])-101)*8+int(row['shot_'+side])-1 for side in ('a','b'))


def fit(local,ids):
    means = [[],[]]
    for cell in [('clean',0),*((m,TRAIN) for m in NOISE)]:
        groups = [[],[]]
        for (i,j),(value,_) in local[cell].items():
            if finger(i) in ids and finger(j) in ids and value>=0:
                groups[int(finger(i)==finger(j))].append(value)
        if not all(groups):
            return dict(genuine=None,impostor=None,midpoint=0,scale=1,enabled=False)
        for bucket,group in zip(means,groups):
            bucket.append(mean(group))
    imp,gen = ((x[0]+mean(x[1:]))/2 for x in means)
    return dict(genuine=gen,impostor=imp,midpoint=(gen+imp)/2,scale=max((gen-imp)/2,.025),enabled=gen>imp)


def fused(base,local,model,left_sensor,right_sensor):
    if left_sensor!=3 or right_sensor!=3 or local<0 or not model['enabled']:
        return base
    evidence = (local-model['midpoint'])/model['scale']
    return max(0,min(1000,math.floor(base+15*max(-1,min(1,evidence))+.5)))


def baseline_archive():
    receipt = read(PRIOR/'archives.csv')[0]
    path = PRIOR/receipt['path']
    assert sha(path)==receipt['sha256']
    branches = {}
    with gzip.open(path,'rt',newline='') as f:
        for r in csv.DictReader(f):
            cell = (r['mode'],int(r['seed']))
            if r['arm']=='dist' and r['direction']=='both' and cell in PRIMARY:
                index = (cell,key(r))
                value = int(r['score']),r['texture'],r['minutiae']
                if index in branches:
                    assert branches[index]==value
                branches[index]=value
    assert len(branches)==13*780
    return branches


def inputs():
    dll = matcher(DIST)
    ref = baseline_archive()
    previous = {(r['db'],r['mode'],int(r['seed'])):r for r in read(PRIOR/'development-inputs.csv')}
    banks = read(ROOT/'log/fvc2004-noise-gate/banks.csv')
    receipts = {(r['mode'],int(r['seed'])):r for r in read(OUT/'inputs.csv')}
    baseline,local,audit,regression = {},{},{},[]
    for r in banks:
        db,cell = r['db'],(r['mode'],int(r['seed']))
        if cell not in (ALL if db==DB else PRIMARY):
            continue
        identity = (db,*cell)
        info = previous[identity]
        bank = ROOT/r['original']
        assert sha(bank)==r['original_sha256']==info['bank_sha256']
        manifest,_ = input_rows(db,*cell)
        assert sha(manifest)==info['manifest_sha256']
        frames = payload(bank)
        assert len(frames)==40 and {finger(i) for i in frames}==set(IDS)
        scores = {(i,j):compare_raw(dll.KISA_Compare,frames[i],frames[j]) for i,j in combinations(sorted(frames),2)}
        audit[identity] = dict(db=db,mode=cell[0],seed=cell[1],bank=str(bank.relative_to(ROOT)),
            sha256=sha(bank),pairs=len(scores),method='direct dist KISA_Compare on archived deployment templates')
        if db!=DB:
            # Exercise the offline dispatch with active coefficients and positive evidence.
            diffs = sum(fused(v,1,dict(enabled=True,midpoint=0,scale=1),frames[i][5],frames[j][5])!=v
                        for (i,j),v in scores.items())
            assert diffs==0
            regression.append(dict(db=db,mode=cell[0],seed=cell[1],pairs=len(scores),score_differences=diffs,
                                   method='offline sensor dispatch versus direct dist KISA_Compare'))
            continue
        assert all(frame[5]==3 for frame in frames.values())
        baseline[cell] = scores
        _,path = output_paths(*cell)
        assert sha(path)==receipts[cell]['pair_sha256'] and sha(manifest)==receipts[cell]['manifest_sha256']
        local[cell] = {(int(p['i']),int(p['j'])):(float(p['local']),int(p['support'])) for p in read(path)}
        assert scores.keys()==local[cell].keys() and len(scores)==780
        if cell in PRIMARY:
            assert all(ref[cell,ij][0]==v for ij,v in scores.items())
    assert set(baseline)==set(ALL) and len(regression)==26
    save(OUT/'baseline-inputs.csv',audit.values())
    save(OUT/'other-sensors.csv',regression)
    return baseline,local,ref


def unique_diagnostic(predictions,baseline,local):
    data,groups = [],defaultdict(list)
    clean = baseline['clean',0]
    cutoff = eer(clean.items())[1]
    assert cutoff==855
    legacy = read(ROOT/'log/fvc-view-tensor/A-clean-pair-sensitivity.csv')
    assert len(legacy)==len(clean) and all(clean[key(r)]==int(r['release']) for r in legacy)
    for (i,j),base in clean.items():
        fa,fb = finger(i),finger(j)
        values = predictions[i,j]
        assert len(values)==(4 if fa==fb else 1)
        new = math.floor(mean(values)+.5)
        value,support = local['clean',0][i,j]
        row = dict(finger_a=fa,shot_a=i%8+1,finger_b=fb,shot_b=j%8+1,genuine=int(fa==fb),threshold=cutoff,
                   dist=base,mcc=new,dist_accept=int(base>=cutoff),mcc_accept=int(new>=cutoff),folds=len(values),
                   local=value,support=support)
        data.append(row)
        groups[fa,fb].append(row)
    save(OUT/'clean-unique-pairs.csv',data)
    report=[]
    for (fa,fb),rows in [((0,0),data),*sorted(groups.items())]:
        result=dict(finger_a=fa or 'all',finger_b=fb or 'all',pairs=len(rows))
        for name,accept in [('dist','dist_accept'),('mcc','mcc_accept')]:
            result[name+'_fa']=sum(r[accept] and not r['genuine'] for r in rows)
            result[name+'_fr']=sum(r['genuine'] and not r[accept] for r in rows)
        for genuine,kind in [(0,'fa'),(1,'fr')]:
            result['new_'+kind]=sum(r['genuine']==genuine and r['dist_accept']==genuine!=r['mcc_accept'] for r in rows)
            result['recovered_'+kind]=sum(r['genuine']==genuine and r['dist_accept']!=genuine==r['mcc_accept'] for r in rows)
        report.append(result)
    assert next(r for r in report if (r['finger_a'],r['finger_b'])==(102,106))['dist_fa']==18
    assert next(r for r in report if (r['finger_a'],r['finger_b'])==(106,106))['dist_fr']==3
    assert report[0]['dist_fr']==4
    save(OUT/'clean-fingers.csv',report)
    evidence=[]
    for gen,label in [(0,'impostor'),(1,'genuine')]:
        for correct in [False,True]:
            group=[r for r in data if r['genuine']==gen and (r['dist_accept']==gen)==correct]
            values=[r['local'] for r in group if r['local']>=0]
            evidence.append(dict(group=label,dist_correct=correct,pairs=len(group),with_evidence=len(values),
                mean_local=mean(values) if values else '',mean_kisa=mean(r['dist'] for r in group)))
    save(OUT/'clean-local-evidence.csv',evidence)


def condition_changes(pooled,local,path):
    shifts=defaultdict(lambda: defaultdict(int))
    with gzip.open(path,'rt',newline='') as f:
        for r in csv.DictReader(f):
            values=shifts[r['mode']]
            positive=r['finger_a']==r['finger_b']
            before,after=(int(r[k])==positive for k in ('dist_accept','mcc_accept'))
            if before!=after:
                group='fr' if positive else 'fa'
                values[('new_' if before else 'recovered_')+group]+=1
    rows=[]
    for mode in ['clean',*NOISE]:
        cells=[cell for cell in PRIMARY if cell[0]==mode]
        values=[v for cell in cells for v,_ in local[cell].values()]
        row=dict(mode=mode,unique_pairs_across_seeds=len(values),with_evidence=sum(v>=0 for v in values))
        for arm in ('dist','mcc'):
            group=[r for r in pooled if r['mode']==mode and r['arm']==arm]
            row[arm+'_eer_pct']=mean(r['eer_pct'] for r in group)
            for key in ('fa','fr'):
                row[arm+'_'+key]=sum(r[key] for r in group)
        for key in ('fa','fr'):
            for change in ('new_','recovered_'):
                row[change+key]=shifts[mode][change+key]
            assert row['mcc_'+key]-row['dist_'+key]==row['new_'+key]-row['recovered_'+key]
        rows.append(row)
    save(OUT/'condition-changes.csv',rows)


def main():
    assert sha(DIST)==CFG['baseline']
    baseline,local,reference = inputs()
    path=OUT/'development-pairs.csv.gz'
    cells,pooled,training = [],[],[]
    across,clean_predictions = defaultdict(list),defaultdict(list)
    previous_cuts={(int(r['hold_a']),int(r['hold_b'])):round(1000*float(r['fixed_threshold'])) for r in read(PRIOR/'training.csv')}
    pairs=0
    with gzip.open(path,'wt',newline='') as out:
        w=csv.writer(out)
        w.writerow('db,hold_a,hold_b,mode,seed,direction,angle,finger_a,shot_a,finger_b,shot_b,dist,mcc,fixed_threshold,dist_accept,mcc_accept,dist_texture,dist_minutiae,local,mutual_support'.split(','))
        for a,b in combinations(IDS,2):
            ids = set(IDS)-{a,b}
            model = fit(local,ids)
            cut = eer((ij,v) for ij,v in baseline['clean',0].items() if all(finger(i) in ids for i in ij))[1]
            assert cut==previous_cuts[a,b]
            training.append(dict(hold_a=a,hold_b=b,train_ids='|'.join(map(str,sorted(ids))),seed=TRAIN,
                                 fixed_threshold=cut,**model))
            for cell in PRIMARY:
                mode,seed=cell
                items={'dist':[],'mcc':[]}
                for (i,j),base in baseline[cell].items():
                    if finger(i) not in (a,b) or finger(j) not in (a,b):
                        continue
                    value,support=local[cell][i,j]
                    new=fused(base,value,model,3,3)
                    if value<0:
                        assert new==base
                    items['dist'].append((i,j,base,cut))
                    items['mcc'].append((i,j,new,cut))
                    if cell==('clean',0):
                        clean_predictions[i,j].append(new)
                    _,texture,minutiae=reference[cell,(i,j)]
                    w.writerow([DB,a,b,mode,seed,'both',0,finger(i),1+i%8,finger(j),1+j%8,base,new,cut,
                                int(base>=cut),int(new>=cut),texture,minutiae,value,support])
                    pairs+=1
                for arm,records in items.items():
                    assert len(records)==120
                    across[cell,arm].extend(records)
                    cells.append(dict(db=DB,split='development held-two',hold_a=a,hold_b=b,arm=arm,
                        mode=mode,seed=seed,direction='both',angle=0,fixed_threshold=cut/1000,
                        threshold_source='complementary three dist clean',**counts(records)))
    assert pairs==15600
    save(OUT/'archives.csv',[audit_gz(path,pairs)])
    save(OUT/'fold-cells.csv',cells)
    save(OUT/'training.csv',training)
    for (cell,arm),records in across.items():
        pooled.append(dict(db=DB,split='development ten folds pooled',arm=arm,mode=cell[0],seed=cell[1],
            direction='both',angle=0,threshold_source='per-fold; see training.csv',**counts(records)))
    save(OUT/'pooled-cells.csv',pooled)
    condition_changes(pooled,local,path)
    unique_diagnostic(clean_predictions,baseline,local)
    base,candidate=(summary(pooled,arm) for arm in ('dist','mcc'))
    prior=next(r for r in read(PRIOR/'selection.csv') if r['arm']=='dist')
    assert all(abs(base[k]-float(prior[k]))<1e-8 for k in base if k!='arm')
    failed=reasons(candidate,base)
    save(OUT/'selection.csv',[dict(**base,decision='baseline',failed=''),
                              dict(**candidate,decision='rejected' if failed else 'promote',failed='|'.join(failed))])
    assert sha(DIST)==CFG['baseline']
    print(json.dumps(dict(dist=base,mcc=candidate,failed=failed),indent=2))


if __name__=='__main__':
    main()
