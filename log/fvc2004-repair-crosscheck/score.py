import json
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from statistics import mean

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
sys.path.insert(0, str(ROOT/'tools/noisy_kisa'))
from dist_screen import counts
from goal_banks import EVEN, NOISE, bankpath, input_rows, read, save, sha
from noise_gate_screen import compare_raw, matcher, payload


def main():
    cfg = json.loads((OUT/'protocol.json').read_text())
    db = cfg['db']
    dist, repair = ROOT/'dist/IndustryAlgorithm.dll',ROOT/'build/fvc-noise-candidate/IndustryAlgorithm.dll'
    assert (sha(dist),sha(repair)) == (cfg['deployment'],cfg['repair'])
    runtime = sha(dist.with_name('onnxruntime.dll'))
    assert sha(repair.with_name('onnxruntime.dll')) == runtime
    compare = matcher(dist).KISA_Compare
    candidate_compare = matcher(repair).KISA_Compare
    banks = {(r['mode'],int(r['seed'])):r for r in read(ROOT/'log/fvc2004-noise-gate/banks.csv') if r['db']==db}
    cuts = {(int(r['hold_a']),int(r['hold_b'])):round(float(r['fixed_threshold'])*1000)
            for r in read(ROOT/'log/fvc2004-capture-residual/training.csv')}
    assert set(cuts)==set(combinations(cfg['ids'],2))
    prior = {arm:{(r['mode'],int(r['seed'])):r for r in read(path) if arm=='repair' or r['arm']=='dist'}
             for arm,path in [('dist',ROOT/'log/fvc2004-conditional-median/pooled-cells.csv'),
                              ('repair',ROOT/'log/fvc-deployment-shortlist/noise-candidate-development.csv')]}
    rows=[]; flips=defaultdict(Counter)
    for mode,seed in [('clean',0)]+[(m,s) for s in cfg['seeds'] for m in NOISE]:
        src=banks[mode,seed]; old=ROOT/src['original']; new=bankpath('current',db,mode,seed,EVEN)
        receipt=json.loads(new.with_suffix('.json').read_text())
        assert sha(old)==src['original_sha256'] and sha(new)==receipt['sha256']
        assert receipt['identity']['assets']==[cfg['repair'],runtime,sha(input_rows(db,mode,seed)[0])]
        raw,restored=payload(old),payload(new)
        assert raw.keys()==restored.keys() and len(raw)==40
        scored={}
        for i,j in combinations(sorted(raw),2):
            v00=compare_raw(compare,raw[i],raw[j])
            v11=compare_raw(compare,restored[i],restored[j])
            assert v11==compare_raw(candidate_compare,restored[i],restored[j])
            left=compare_raw(compare,restored[i],raw[j])
            right=compare_raw(compare,raw[i],restored[j])
            supported=left>v00 and right>v00
            scored[i,j]=(v00,v11,v11 if v11<=v00 or supported else v00,supported)
        for col,arm in enumerate(('dist','repair','crosscheck')):
            items=[]
            for fold,cut in cuts.items():
                for (i,j),scores in scored.items():
                    if 101+i//8 not in fold or 101+j//8 not in fold:continue
                    v=scores[col];items.append((i,j,v,cut))
                    if arm=='repair' and (v>=cut)!=(scores[0]>=cut):
                        genuine=i//8==j//8
                        effect=('recovered' if (v>=cut)==genuine else 'new')+('_fr' if genuine else '_fa')
                        flips[mode,effect]['total']+=1
                        flips[mode,effect]['both_single_sides_raise']+=int(scores[3])
            assert len(items)==1200
            metrics=counts(items)
            if arm in prior:
                assert all(abs(float(prior[arm][mode,seed][k])-v)<1e-10 for k,v in metrics.items())
            rows.append(dict(db=db,arm=arm,mode=mode,seed=seed,**metrics))
    save(OUT/'cells.csv',rows)
    save(OUT/'full-repair-flips.csv',[dict(mode=m,effect=e,**c) for (m,e),c in flips.items()])
    summary=[]
    for arm in ('dist','repair','crosscheck'):
        g=[r for r in rows if r['arm']==arm]
        summary.append(dict(arm=arm,clean=g[0]['eer_pct'],noise=mean(r['eer_pct'] for r in g[1:]),
            **{f'noise_{s}':mean(r['eer_pct'] for r in g if r['seed']==s) for s in cfg['seeds']},
            **{k:sum(r[k] for r in g) for k in ('fa','fr')}))
    save(OUT/'summary.csv',summary)
    print(summary)
    for e in ('new_fa','recovered_fr'):
        print(e,sum(c['total'] for (m,eff),c in flips.items() if eff==e),
              sum(c['both_single_sides_raise'] for (m,eff),c in flips.items() if eff==e))


if __name__=='__main__':
    main()
