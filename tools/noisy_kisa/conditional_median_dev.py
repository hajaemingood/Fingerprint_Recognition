"""Cross-fit the raw-image median gates using four native KISA scores per input pair."""
import csv
import ctypes as ct
import gzip
import json
import math
from collections import Counter, defaultdict
from itertools import combinations
from statistics import mean, median, quantiles
from time import perf_counter

from conditional_median_inputs import (CFG, DB, DIST, IDS, NOISE, OUT, PRIMARY, PRIOR, ROOT, SEEDS, TRAINING,
                                      TRANSFER, read, save, sha)
from dist_screen import audit_gz, counts, eer
from noise_gate_screen import compare_raw, matcher
from restore_ridges_screen import reasons, summary


def load():
    assert sha(DIST)==CFG['baseline']
    dll=matcher(DIST)
    frames={}; images=defaultdict(dict)
    baseline_banks={(r['mode'],int(r['seed'])):r for r in read(ROOT/'log/fvc2004-noise-gate/banks.csv') if r['db']==DB}
    for r in read(OUT/'inputs.csv'):
        i=(int(r['finger'])-101)*8+int(r['shot'])-1
        h=r['tiff_sha256']
        if h not in frames:
            path=ROOT/r['bank']
            assert sha(path)==r['template_sha256']
            buf=path.read_bytes()
            frames[h]=tuple((ct.c_ubyte*2056).from_buffer_copy(buf,k) for k in (0,2056))
        images[r['mode'],int(r['seed'])][i]=r
    table={}; timing=[]
    for cell,data in images.items():
        rec=baseline_banks[cell]; path=ROOT/rec['original']
        assert sha(path)==rec['original_sha256']
        old=path.read_bytes()
        bank={i:frames[r['tiff_sha256']] for i,r in data.items()}
        assert len(data)==40 and all(bytes(p[0])==old[i*2056:(i+1)*2056] for i,p in bank.items())
        start=perf_counter()
        table[cell]={(i,j):tuple(compare_raw(dll.KISA_Compare,x,y) for x in bank[i] for y in bank[j])
                     for i,j in combinations(sorted(bank),2)}
        timing.append(dict(mode=cell[0],seed=cell[1],native_scores=4*len(table[cell]),
                           elapsed_seconds=perf_counter()-start))
    save(OUT/'compare-timing.csv',timing)
    return images,table


def finger(i):
    return 101+i//8


def enabled(r,arm,threshold):
    if arm=='dist': return False
    if arm=='always': return True
    return (arm=='A' or r['B_valid']=='1') and float(r[arm])>=threshold


def fit(images,table,ids,arm,cut):
    subset={c:[i for i in sorted(images[c]) if finger(i) in ids] for c in TRAINING}
    ij={c:list(combinations(subset[c],2)) for c in TRAINING}
    cached={}
    def evaluate(threshold):
        masks=tuple(tuple(enabled(images[c][i],arm,threshold) for i in subset[c]) for c in TRAINING)
        if masks not in cached:
            stats=[]
            for c,bits in zip(TRAINING,masks):
                on=dict(zip(subset[c],bits))
                vals=[(i,j,table[c][i,j][2*on[i]+on[j]],cut) for i,j in ij[c]]
                stats.append(counts(vals))
            cached[masks]=dict(clean=stats[0]['eer_pct'],noise=mean(r['eer_pct'] for r in stats[1:]),
                               fa=sum(r['fa'] for r in stats),fr=sum(r['fr'] for r in stats))
        return cached[masks]
    base=evaluate(256)
    feasible=[]
    for threshold in [k/2 for k in range(129)]+[256]:
        r=evaluate(threshold)
        if all(r[k]<=base[k]+1e-12 for k in ('clean','fa','fr')):
            feasible.append((r['noise'],r['clean'],r['fa'],r['fr'],-threshold))
    chosen=-min(feasible)[-1]
    return chosen,evaluate(chosen)


def index(r):
    return tuple((int(r['finger_'+k])-101)*8+int(r['shot_'+k])-1 for k in 'ab')


def verify_controls(table,cutoffs):
    old=ROOT/'log/fvc2004-mcc'
    archive=read(old/'archives.csv')[0]
    path=old/archive['path']
    assert sha(path)==archive['sha256']
    seen=0
    with gzip.open(path,'rt',newline='') as f:
        for r in csv.DictReader(f):
            cell=r['mode'],int(r['seed'])
            assert table[cell][index(r)][0]==int(r['dist'])
            assert cutoffs[int(r['hold_a']),int(r['hold_b'])]==int(r['fixed_threshold'])
            seen+=1
    assert seen==15600
    rows=[]
    for r in read(TRANSFER/'development-filter-transfer.csv'):
        cell=r['mode'],int(r['seed'])
        k=0 if r['arm']=='dist' else 3
        items=[(i,j,v[k],cut) for fold,cut in cutoffs.items() for (i,j),v in table[cell].items()
               if finger(i) in fold and finger(j) in fold]
        assert len(items)==1200
        result=counts(items)
        assert all(abs(float(r[n])-x)<1e-9 for n,x in result.items())
        rows.append(dict(arm='dist' if k==0 else 'always',mode=cell[0],seed=cell[1],pairs=len(items),
                         comparison='fresh KISA versus historical cell metrics',**result))
    assert len(rows)==26
    save(OUT/'control-parity.csv',rows)


def main():
    images,table=load()
    folds=list(combinations(IDS,2))
    def cutoff(ids):
        return eer((ij,v[0]) for ij,v in table['clean',0].items() if all(finger(i) in ids for i in ij))[1]
    cuts={fold:cutoff(set(IDS)-set(fold)) for fold in folds}
    verify_controls(table,cuts)
    train=[]; activations=[]; foldrows=[]; pooled=[]; changes=[]; mixrows=[]; focus=[]
    pools=defaultdict(list); flags=defaultdict(list); durations=defaultdict(list); clean=defaultdict(list)
    timings=defaultdict(list)
    for a,b in folds:
        fold=(a,b); ids=set(IDS)-set(fold); cut=cuts[fold]
        for arm in CFG['arms']:
            th=None
            if arm in ('A','B'):
                th,stats=fit(images,table,ids,arm,cut)
                train.append(dict(arm=arm,hold_a=a,hold_b=b,training_ids='|'.join(map(str,sorted(ids))),
                                  train_seed=CFG['training_seed'],filter_threshold=th,operating_threshold=cut,**stats))
            for cell in PRIMARY:
                mode,seed=cell
                key=dict(db=DB,arm=arm,hold_a=a,hold_b=b,mode=mode,seed=seed,direction='both')
                on={}; time_samples=[]
                for i,r in images[cell].items():
                    if finger(i) not in fold:continue
                    flag=enabled(r,arm,th); on[i]=flag
                    overhead=0 if arm=='dist' else float(r['median_ms'])
                    if arm in ('A','B'): overhead+=float(r[arm+'_ms'])
                    ms=overhead+float(r['median_extract_ms' if flag else 'raw_extract_ms'])
                    time_samples.append(ms)
                    activations.append(dict(**key,finger=finger(i),shot=i%8+1,tiff_sha256=r['tiff_sha256'],
                        full_residual=r['A'],foreground_residual=r['B'],blocks=r['blocks'],valid_rows=r['rows'],
                        valid_columns=r['columns'],B_valid=r['B_valid'],filter_threshold=th,on=int(flag)))
                timings[arm].extend(time_samples)
                mixed={k:Counter() for k in ('00','01','10','11')}
                items=[]
                for (i,j),v in table[cell].items():
                    if i not in on or j not in on:continue
                    base=v[0]; score=v[2*on[i]+on[j]]
                    before=base>=cut; after=score>=cut; gen=finger(i)==finger(j)
                    items.append((i,j,score,cut))
                    if mode=='clean': clean[arm,i,j].append(score)
                    if mode=='mixed':
                        ctg=mixed[f'{int(on[i])}{int(on[j])}']
                        ctg['pairs']+=1
                        if before!=after:
                            ctg[('new_' if before==gen else 'recovered_')+('fr' if gen else 'fa')]+=1
                    if before!=after:
                        changes.append(dict(**key,finger_a=finger(i),shot_a=i%8+1,finger_b=finger(j),shot_b=j%8+1,
                            filter_threshold=th,operating_threshold=cut,on_a=int(on[i]),on_b=int(on[j]),
                            dist=base,score=score,dist_accept=int(before),accept=int(after),genuine=int(gen)))
                assert len(items)==120
                if mode=='mixed':
                    for side,cnt in mixed.items():
                        mixrows.append(dict(**key,registration_on=side[0],authentication_on=side[1],
                            **{k:cnt[k] for k in ('pairs','new_fa','recovered_fa','new_fr','recovered_fr')}))
                pools[arm,cell].extend(items); flags[arm,cell].extend(on.values()); durations[arm,cell].extend(time_samples)
                foldrows.append(dict(**key,split='development held-two',filter_threshold=th,operating_threshold=cut/1000,
                    threshold_source='complementary three dist original',filter_on_pct=100*mean(on.values()),**counts(items)))
    for arm in CFG['arms']:
        for cell in PRIMARY:
            items=pools[arm,cell]
            assert len(items)==1200
            shifts=counts(items)
            pooled.append(dict(db=DB,arm=arm,mode=cell[0],seed=cell[1],direction='both',split='development ten folds',
                operating_threshold_source='per-fold train dist clean; fold-cells.csv',filter_on_pct=100*mean(flags[arm,cell]),
                estimated_extraction_median_ms=median(durations[arm,cell]),**shifts))
    for arm in CFG['arms']:
        for tag in ('all','102-106','106-genuine'):
            items=[]
            for ij in table['clean',0]:
                i,j=ij; fa,fb=finger(i),finger(j)
                if tag=='102-106' and (fa,fb)!=(102,106) or tag=='106-genuine' and (fa,fb)!=(106,106):continue
                pred=clean[arm,i,j]
                assert len(pred)==(4 if fa==fb else 1)
                items.append((i,j,math.floor(mean(pred)+.5)))
            focus.append(dict(arm=arm,diagnostic=tag,threshold=855,pairs=len(items),
                fa=sum(i//8!=j//8 and v>=855 for i,j,v in items),fr=sum(i//8==j//8 and v<855 for i,j,v in items)))
    save(OUT/'training.csv',train);save(OUT/'activation.csv',activations);save(OUT/'fold-cells.csv',foldrows)
    save(OUT/'pooled-cells.csv',pooled);save(OUT/'mixed-transitions.csv',mixrows);save(OUT/'clean-focus.csv',focus)
    path=OUT/'changed-pairs.csv.gz'
    with gzip.open(path,'wt',newline='') as f:
        writer=csv.DictWriter(f,changes[0]);writer.writeheader();writer.writerows(changes)
    save(OUT/'archives.csv',[audit_gz(path,len(changes))])
    summaries=[summary(pooled,arm) for arm in CFG['arms']]
    by_condition=[]
    for mode in ['clean',*NOISE]:
        for arm in CFG['arms']:
            group=[r for r in pooled if r['arm']==arm and r['mode']==mode]
            ref=[r for r in pooled if r['arm']=='dist' and r['mode']==mode]
            by_condition.append(dict(arm=arm,mode=mode,seeds=len(group),eer_pct=mean(r['eer_pct'] for r in group),
                delta_eer_pp=mean(r['eer_pct'] for r in group)-mean(r['eer_pct'] for r in ref),
                fa=sum(r['fa'] for r in group),delta_fa=sum(r['fa'] for r in group)-sum(r['fa'] for r in ref),
                fr=sum(r['fr'] for r in group),delta_fr=sum(r['fr'] for r in group)-sum(r['fr'] for r in ref),
                activation_pct=mean(r['filter_on_pct'] for r in group)))
    save(OUT/'condition-summary.csv',by_condition)
    mixed_sums=defaultdict(Counter)
    for r in mixrows:
        mixed_sums[r['arm'],r['registration_on'],r['authentication_on']].update({
            k:r[k] for k in ('pairs','new_fa','recovered_fa','new_fr','recovered_fr')})
    save(OUT/'mixed-summary.csv',[dict(arm=arm,registration_on=x,authentication_on=y,**v)
         for (arm,x,y),v in mixed_sums.items()])
    base=summaries[0];winners=[]
    for s in summaries:
        arm=s['arm'];is_candidate=arm in ('A','B')
        misses=reasons(s,base) if is_candidate else ['control']
        if is_candidate and s['noise']>=base['noise']-1e-10 and 'no_strict_gain' not in misses:
            misses.append('no_strict_noise_gain')
        s.update(reason='|'.join(misses),passed=int(not misses),median_ms=median(timings[arm]),
                 p95_ms=quantiles(timings[arm],n=100,method='inclusive')[94])
        if not misses:winners.append(s)
    save(OUT/'selection.csv',summaries)
    decision=dict(selected=None,protocol_sha256=sha(OUT/'protocol.json'),dist_sha256=sha(DIST))
    if winners:
        best=min(winners,key=lambda s:(s['noise'],s['clean'],s['median_ms'],s['arm']))
        arm=best['arm']; cut=cutoff(IDS)
        threshold,training=fit(images,table,set(IDS),arm,cut)
        decision.update(selected=arm,threshold=threshold,operating_threshold=cut,full_even_training=training)
    (OUT/'decision.json').write_text(json.dumps(decision,indent=2)+'\n')
    print(json.dumps(summaries,indent=2),json.dumps(decision),flush=True)


if __name__=='__main__':
    main()
