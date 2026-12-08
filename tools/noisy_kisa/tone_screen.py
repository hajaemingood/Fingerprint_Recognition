"""Paired development study. Only fold-training captures determine each noise discriminator."""
import csv
import gzip
import json
from collections import Counter,defaultdict
from statistics import mean

import projection_noise_evaluate as vectors
from dist_screen import counts,audit_gz
from goal_score import calibrated_path
from noise_gate_screen import setup,score
from restore_ridges_screen import reasons,summary
from tone_features import CFG,OUT,PREV,PRIMARY,ROOT,ROT,SENSOR,read,save,sha

ARMS=('dist','previous','magnitude','brightness')
DEV=CFG['dev_seeds']


def load_features():
    features=defaultdict(dict)
    for r in read(OUT/'development-features.csv'):
        features[r['mode'],int(r['seed'])][int(r['i'])]=(int(r['q']),int(r['slope']),int(r['valid']))
    return features


def active(arm,f,minimum,cut):
    q,d,valid=f
    if arm=='dist' or q<minimum:return False
    if arm=='previous':return True
    return q>=cut if arm=='magnitude' else valid and d<=cut


def fit(features,ids,minimum,arm):
    samples=[[v for i,v in features[m,CFG['train_seed']].items() if 101+i//8 in ids and v[0]>=minimum]
             for m in ('g40','speckle')]
    g,sp=samples
    if not g or not sp:return 256 if arm=='magnitude' else -101
    def loss(cut):
        missed=sum(not active(arm,v,minimum,cut) for v in g)
        admitted=sum(bool(active(arm,v,minimum,cut)) for v in sp)
        return missed*len(sp)+admitted*len(g)
    grid=range(256,-1,-1) if arm=='magnitude' else range(-101,101)
    return min(grid,key=loss)


def reference_banks():
    refs={}
    for r in read(PREV/'banks.csv')+read(PREV/'rotation-banks.csv'):
        if not r.get('db',SENSOR)==SENSOR:continue
        key=(r['mode'],int(r['seed'])) if 'mode' in r else ('rot'+r['angle'],0)
        p=ROOT/r['original']
        assert sha(p)==r['original_sha256']
        refs[key]=p
    return refs


def old_primary():
    p=PREV/'development-pairs.csv.gz'
    assert sha(p)==read(PREV/'archive.csv')[0]['sha256']
    scores={}
    with gzip.open(p,'rt',newline='') as f:
        for r in csv.DictReader(f):
            key=int(r['hold_a']),int(r['hold_b']),r['mode'],int(r['seed']),r['direction'],int(r['i']),int(r['j'])
            scores[key]=int(r['dist']),int(r['gate'])
    return scores


def screening():
    helper,dist=setup()
    assert sha(ROOT/'build/fvc2004-noise-gate/dll-build/IndustryAlgorithm.dll')==json.loads((PREV/'development-build.json').read_text())['dll']
    features=load_features();refs=reference_banks();history=old_primary()
    package=calibrated_path(SENSOR,'package')
    pooled=[];details=[];train=[];activation=[];folds={}
    for r in read(PREV/'thresholds.csv'):
        a,b=int(r['hold_a']),int(r['hold_b'])
        ids=set(CFG['development'])-{a,b}
        assert ids==set(map(int,r['training_ids'].split('|')))
        minimum=int(r['threshold']);op=int(r['kisa_cutoff'])
        mat=ROOT/f'build/fvc2004-restore-ridges/training/{a}-{b}.bin'
        assert sha(mat)==r['restore_sha256']
        cuts={arm:fit(features,ids,minimum,arm) if arm in ARMS[2:] else 0 for arm in ARMS}
        folds[a,b]=(minimum,op,mat,cuts)
        train.append(dict(hold_a=a,hold_b=b,training_ids=r['training_ids'],minimum=minimum,magnitude=cuts['magnitude'],
            brightness=cuts['brightness'],op=op,restore_sha256=sha(mat)))
        for m,s in PRIMARY:
            subset=[v for i,v in features[m,s].items() if 101+i//8 in (a,b)]
            for arm in ARMS[1:]:
                activation.append(dict(hold_a=a,hold_b=b,mode=m,seed=s,arm=arm,images=len(subset),
                    base_eligible=sum(v[0]>=minimum for v in subset),valid_slope=sum(bool(v[2]) for v in subset),
                    applied=sum(bool(active(arm,v,minimum,cuts[arm])) for v in subset)))
    save(OUT/'training.csv',train);save(OUT/'activation.csv',activation)
    modes=[(m,s,'both') for m,s in PRIMARY]+[('g40',s,d) for s in DEV for d in ('enroll','probe')]+[(m,s,'probe') for m,s in ROT]
    changes=[];pairs=OUT/'development-pairs.csv.gz';written=0
    with gzip.open(pairs,'wt',newline='') as f:
        w=csv.writer(f)
        w.writerow('hold_a,hold_b,mode,seed,direction,i,j,finger_a,shot_a,finger_b,shot_b,op,dist,previous,magnitude,brightness,q_a,q_b,d_a,d_b,valid_a,valid_b,dist_texture,dist_minutiae,magnitude_texture,magnitude_minutiae,brightness_texture,brightness_minutiae'.split(','))
        for m,s,d in modes:
            keys=[('clean',0) if d=='probe' else (m,s),('clean',0) if d=='enroll' else (m,s)]
            groups=defaultdict(list);shifts=defaultdict(Counter)
            for fold,(minimum,op,mat,cuts) in folds.items():
                helper.StudyNoiseGate(vectors.load_matrix(mat),minimum)
                scores={}
                for arm in ARMS:
                    selected=[];tagged=[]
                    for key in keys:
                        raw=vectors.prepared(refs[key],None,False,package)
                        restored=vectors.prepared(refs[key],mat,False,package)
                        frames={};wire={}
                        for i in raw:
                            if 101+i//8 not in fold:continue
                            q=features[key][i][0]
                            on=active(arm,features[key][i],minimum,cuts[arm])
                            frames[i]=(restored if on else raw)[i]
                            tag=type(raw[i][0]).from_buffer_copy(raw[i][0])
                            if on:tag[4]=4;tag[5]=q
                            wire[i]=(tag,frames[i][1])
                        selected.append(frames);tagged.append(wire)
                    direct=score(helper,*tagged,fold,SENSOR)
                    assert direct==score(dist,*selected,fold,SENSOR)
                    scores[arm]=direct
                    obs=[(i,j,v[0],op) for (i,j),v in direct.items()]
                    assert len(obs)==120
                    details.append(dict(db=SENSOR,split='dev-held-two',hold_a=fold[0],hold_b=fold[1],arm=arm,mode=m,seed=s,
                        direction=d,angle=int(m[3:]) if m.startswith('rot') else 0,fixed_threshold=op/1000,
                        threshold_source='dist complementary three IDs clean',**counts(obs)))
                    groups[arm].extend(obs)
                for ij,(base,tx,mi) in scores['dist'].items():
                    i,j=ij
                    vals=[scores[arm][ij][0] for arm in ARMS]
                    if not m.startswith('rot'):assert tuple(vals[:2])==history.pop((*fold,m,s,d,i,j))
                    for arm in ARMS[1:]:
                        old=base>=op;new=scores[arm][ij][0]>=op;g=i//8==j//8
                        if old!=new:shifts[arm][('recovered_' if new==g else 'new_')+('fr' if g else 'fa')]+=1
                    v,z=features[keys[0]][i],features[keys[1]][j]
                    w.writerow([*fold,m,s,d,i,j,101+i//8,i%8+1,101+j//8,j%8+1,op,*vals,v[0],z[0],v[1],z[1],v[2],z[2],
                                tx,mi,*scores['magnitude'][ij][1:],*scores['brightness'][ij][1:]])
                    written+=1
            for arm,obs in groups.items():
                pooled.append(dict(db=SENSOR,arm=arm,mode=m,seed=s,direction=d,**counts(obs)))
                if arm!='dist':changes.append(dict(arm=arm,mode=m,seed=s,direction=d,**{k:shifts[arm][k] for k in ('new_fa','recovered_fa','new_fr','recovered_fr')}))
    assert not history
    save(OUT/'archive.csv',[audit_gz(pairs,written)])
    save(OUT/'cells.csv',details);save(OUT/'pooled.csv',pooled);save(OUT/'error-changes.csv',changes)
    summaries=[]
    for arm in ARMS:
        row=summary(pooled,arm)
        for m in ('g40','speckle'):
            rows=[r for r in pooled if (r['arm'],r['mode'],r['direction'])==(arm,m,'both')]
            row[m]=mean(r['eer_pct'] for r in rows)
            row[m+'_fr']=sum(r['fr'] for r in rows)
        if arm=='dist':base=row
        failures=reasons(row,base) if arm in ARMS[2:] else ['control']
        if arm in ARMS[2:]:
            if row['g40']>=base['g40']-1e-10:failures.append('g40_gain')
            if row['speckle']>base['speckle']+1e-10:failures.append('speckle_eer')
            if row['speckle_fr']>base['speckle_fr']:failures.append('speckle_fr')
        summaries.append(dict(**row,passed=int(not failures),reason='|'.join(failures)))
    save(OUT/'selection.csv',summaries)
    choices=[r for r in summaries if r['passed']]
    winner=min(choices,key=lambda r:(r['noise'],r['clean'],r['fa'],r['fr'],ARMS.index(r['arm'])))['arm'] if choices else None
    (OUT/'decision.json').write_text(json.dumps(dict(winner=winner,selection=sha(OUT/'selection.csv'),
        protocol=sha(OUT/'protocol.json'),features=sha(OUT/'development-features.csv')),indent=2))
    print(summaries,flush=True)


if __name__=='__main__':screening()
