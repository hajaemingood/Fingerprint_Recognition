"""Estimate offsets inside each training fold and evaluate both prespecified arms."""
import csv
import gzip
import json
import math
from collections import Counter, defaultdict
from itertools import combinations
from statistics import mean
from acquire import CFG, CELLS, DB, DIST, HISTORY, OUT, ROOT, archive, audit_gz, counts, eer, finger, read, save, sha

ARMS = CFG['arms']

def calibrated(base, correction, offset):
    delta = max(-30,min(30,math.floor(correction+offset+.5)))
    return max(0,min(1000,base+delta))

def typicality(vector,center):
    return 500*sum(w*sum(x*y for x,y in zip(vector[start:start+256],center[start:start+256]))
                   for start,w in ((0,.22),(256,.78)))

def fit(train,images,features,native):
    clean = images['clean',0]
    indices = [i for i in clean if finger(i) in train]
    center = [mean(column) for column in zip(*(features[clean[i]] for i in indices))]
    qs = {i:typicality(features[clean[i]],center) for i in indices}
    reference = mean(qs.values())
    scores = {arm:[] for arm in ARMS}
    for i,j in combinations(sorted(indices),2):
        base,mirror = native['clean',0][i,j]
        scores['dist'].append(((i,j),base))
        scores['reflection'].append(((i,j),calibrated(base,(mirror-base)*.25,0)))
        scores['typicality'].append(((i,j),calibrated(base,-.5*((qs[i]+qs[j])*.5-reference),0)))
    cuts = {arm:eer(values)[1] for arm,values in scores.items()}
    return center,reference,cuts['dist'],{arm:cuts['dist']-value for arm,value in cuts.items()}

def error_change(i,j,base,value,cut):
    if (base>=cut)==(value>=cut):
        return 'same'
    genuine = finger(i)==finger(j)
    return ('recovered_' if (value>=cut)==genuine else 'new_')+('fr' if genuine else 'fa')

def main():
    assert sha(DIST)==CFG['baseline']
    receipt = json.loads((OUT/'acquisition.json').read_text())
    store = ROOT/receipt['feature_file']
    assert sha(store)==receipt['feature_sha256']
    pair_path = OUT/'native-pairs.csv.gz'
    assert audit_gz(pair_path,10140)==receipt['native']
    with gzip.open(store,'rt') as stream:
        data = json.load(stream)
    features = data['features']
    images = {(r['mode'],r['seed']):{int(i):v for i,v in r['hashes'].items()} for r in data['images']}
    native = defaultdict(dict)
    with gzip.open(pair_path,'rt') as stream:
        for r in csv.DictReader(stream):
            native[r['mode'],int(r['seed'])][int(r['i']),int(r['j'])] = int(r['release']),int(r['reflected'])
    pooled = defaultdict(list)
    fold_rows, estimates, scores, changed = [],[],[],[]
    for a,b in combinations(CFG['ids'],2):
        train = set(CFG['ids'])-{a,b}
        center,ref,cut,offset = fit(train,images,features,native)
        qs = {key:typicality(vector,center) for key,vector in features.items()}
        estimates.append(dict(held_a=a,held_b=b,training_ids='|'.join(map(str,sorted(train))),fixed=cut,
            mean_q=ref,reflection_offset=offset['reflection'],typicality_offset=offset['typicality']))
        for mode,seed in CELLS:
            hashes = images[mode,seed]
            test = sorted(i for i in hashes if finger(i) in (a,b))
            groups = {arm:[] for arm in ARMS}
            for i,j in combinations(test,2):
                base,mirror = native[mode,seed][i,j]
                q1,q2 = qs[hashes[i]],qs[hashes[j]]
                values = dict(dist=base,reflection=calibrated(base,(mirror-base)*.25,offset['reflection']),
                    typicality=calibrated(base,-.5*((q1+q2)*.5-ref),offset['typicality']))
                assert calibrated(base,0,0)==base
                row = dict(db=DB,split='dev',direction='both',mode=mode,seed=seed,held_a=a,held_b=b,
                    finger_a=finger(i),shot_a=i%8+1,finger_b=finger(j),shot_b=j%8+1,fixed=cut,
                    mirrored_score=mirror,q_a=q1,q_b=q2,**values)
                scores.append(row)
                for arm,value in values.items():
                    obs = (i,j,value,cut)
                    groups[arm].append(obs)
                    pooled[mode,seed,arm].append(obs)
                    change = error_change(i,j,base,value,cut)
                    if change!='same':
                        changed.append(dict(**row,arm=arm,change=change))
            for arm,obs in groups.items():
                assert len(obs)==120
                fold_rows.append(dict(db=DB,split='dev',direction='both',held_a=a,held_b=b,mode=mode,seed=seed,
                    arm=arm,fixed_threshold=cut/1000,**counts(obs)))
    archive_rows = [archive('development-pairs.csv.gz',scores),archive('changed-pairs.csv.gz',changed)]
    save(OUT/'archives.csv',archive_rows)
    save(OUT/'folds.csv',estimates)
    save(OUT/'fold-cells.csv',fold_rows)
    cells = []
    prior = {(r['mode'],int(r['seed'])):r for r in read(HISTORY/'development.csv')}
    for (mode,seed,arm),obs in pooled.items():
        assert len(obs)==1200
        cell = counts(obs)
        if arm=='dist':
            assert all(abs(value-float(prior[mode,seed][key]))<1e-10 for key,value in cell.items())
        shifts = Counter(r['change'] for r in changed if (r['arm'],r['mode'],r['seed'])==(arm,mode,seed))
        cells.append(dict(db=DB,split='dev-pooled',direction='both',mode=mode,seed=seed,arm=arm,
            **cell,**{k:shifts[k] for k in ('new_fa','recovered_fa','new_fr','recovered_fr')}))
    save(OUT/'cells.csv',cells)
    metrics = {}
    for arm in ARMS:
        rows = [r for r in cells if r['arm']==arm]
        clean = next(r for r in rows if r['mode']=='clean')
        metrics[arm] = dict(clean=clean['eer_pct'],noise=mean(r['eer_pct'] for r in rows if r['mode']!='clean'),
            fa=sum(r['fa'] for r in rows),fr=sum(r['fr'] for r in rows))
        for seed in CFG['seeds']:
            subset=[r for r in rows if r['seed']==seed]
            metrics[arm]['noise_'+str(seed)]=mean(r['eer_pct'] for r in subset)
            metrics[arm]['g5_'+str(seed)]=next(r['eer_pct'] for r in subset if r['mode']=='g5')
    reference = metrics['dist']
    passes = []
    decision = []
    for arm,stats in metrics.items():
        reasons = [k for k in stats if k!='noise' and stats[k]>reference[k]+1e-10]
        if all(stats[k]>=reference[k]-1e-10 for k in ('clean','noise')):
            reasons.append('no_strict_gain')
        if arm!='dist' and not reasons:
            passes.append(arm)
        decision.append(dict(arm=arm,**stats,decision='reference' if arm=='dist' else ('reject' if reasons else 'pass'),
            reasons='' if arm=='dist' else '|'.join(reasons)))
    save(OUT/'selection.csv',decision)
    winner = min(passes,key=lambda arm:(metrics[arm]['noise'],metrics[arm]['clean'],arm!='typicality')) if passes else None
    lock = dict(protocol=sha(OUT/'protocol.json'),deployment=sha(DIST),selected=winner)
    if winner:
        center,ref,cut,offsets = fit(CFG['ids'],images,features,native)
        lock.update(fixed=cut,offset=offsets[winner])
        if winner=='typicality':
            lock.update(center=center,reference=ref)
    dest = OUT/'decision.json'
    if dest.exists():
        assert json.loads(dest.read_text())==lock
    else:
        dest.write_text(json.dumps(lock,indent=2))
    for row in decision:
        print(row,flush=True)
    print('Selected:',winner,flush=True)

if __name__=='__main__':
    main()
