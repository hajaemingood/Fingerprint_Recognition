"""One-variable, paired development study using the installed FVC2004 matcher."""
import csv
import gzip
import json
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / 'fvc2004-reflection-typicality'
sys.path.insert(0, str(PRIOR))
from acquire import CELLS, ROOT, archive, audit_gz, compare_raw, counts, eer, finger, matcher, read, save, sha, wire
from develop import calibrated, error_change
from native_check import dev_inputs, parts

LIVE = ROOT / 'dist/IndustryAlgorithm.dll'
CONFIG = json.loads((HERE/'protocol.json').read_text())
assert sha(HERE/'protocol.json') == 'd6f1d54f8e2bd01cbf07940bdf0df1835c7acaab111ea85551e8ae647fb32d05'
IDS = (102, 104, 106, 108, 110)
SEEDS = (13217, 13219)
WEIGHTS = (CONFIG['baseline_mirror_weight'], CONFIG['candidate_mirror_weight'])
ARMS = ('current', 'equal')


def read_native():
    lock = json.loads((PRIOR/'frozen.json').read_text())
    assert sha(LIVE) == CONFIG['live_dll'] == lock['dll']
    assert sha(LIVE.with_name('onnxruntime.dll')) == CONFIG['runtime'] == lock['runtime']
    path = PRIOR/'native-pairs.csv.gz'
    assert audit_gz(path,10140) == json.loads((PRIOR/'acquisition.json').read_text())['native']
    with gzip.open(path,'rt') as stream:
        previous = {(r['mode'],int(r['seed']),int(r['i']),int(r['j'])):
                    (int(r['release']),int(r['reflected'])) for r in csv.DictReader(stream)}
    cached = {r['input_sha256']:r for r in read(PRIOR/'dev-templates.csv')}
    folder = ROOT/'build/fvc2004-reflection-typicality/templates'/lock['dll']
    compare = matcher(LIVE).KISA_Compare
    by_cell, checks = {}, []
    for mode,seed in CELLS:
        frames = {}
        for r in dev_inputs(mode,seed):
            ident, shot = int(r['finger']), int(r['shot'])
            assert ident in IDS and seed in (0,*SEEDS)
            key = r['tiff_sha256']
            file = folder/(key+'.bin')
            receipt = cached[key]
            assert receipt['dll']==lock['dll'] and receipt['runtime']==lock['runtime']
            assert sha(file)==receipt['template_sha256']
            frame = file.read_bytes()
            frames[(ident-101)*8+shot-1] = tuple(wire(v) for v in (frame,*parts(frame)))
        values = {}
        for i,j in combinations(sorted(frames),2):
            deployed,original,mirror = [compare_raw(compare,a,b) for a,b in zip(frames[i],frames[j])]
            assert (original,mirror)==previous.pop((mode,seed,i,j))
            assert deployed==calibrated(original,WEIGHTS[0]*(mirror-original),lock['offset'])
            values[i,j] = (original,mirror,deployed)
        assert len(values)==780
        by_cell[mode,seed]=values
        checks.append(dict(mode=mode,seed=seed,pairs=len(values),native_calls=3*len(values),
                           mismatches=0,dll=lock['dll']))
    assert not previous
    save(HERE/'native-check.csv',checks)
    return by_cell,lock


def evaluate(by_cell,lock):
    folds = read(PRIOR/'folds.csv')
    offsets = {(int(r['held_a']),int(r['held_b'])):int(r['reflection_offset']) for r in folds}
    cases = []
    fit_rows = []
    for hold in combinations(IDS,2):
        train = {k:v for k,v in by_cell['clean',0].items() if all(finger(i) not in hold for i in k)}
        assert len(train)==276
        original_cut = eer((k,o) for k,(o,m,d) in train.items())[1]
        unshifted_cut = eer((k,calibrated(o,WEIGHTS[0]*(m-o),0)) for k,(o,m,d) in train.items())[1]
        offset = original_cut-unshifted_cut
        assert offset==offsets[hold]
        cut = eer((k,calibrated(o,WEIGHTS[0]*(m-o),offset)) for k,(o,m,d) in train.items())[1]
        cases.append(('fold',hold,offset,cut))
        fit_rows.append(dict(held_a=hold[0],held_b=hold[1],train_ids='|'.join(map(str,sorted(set(IDS)-set(hold)))),
                             offset=offset,operating_cutoff=cut,training_clean_pairs=len(train)))
    cases.append(('package',IDS,lock['offset'],lock['thresholds'][CONFIG['database']]))
    save(HERE/'training.csv',fit_rows)
    rows, folds_out = [], []
    groups = defaultdict(list)
    changes = defaultdict(Counter)
    errors = defaultdict(Counter)
    for scheme,hold,offset,cut in cases:
        for (mode,seed),pairs in by_cell.items():
            local={arm:[] for arm in ARMS}
            for (i,j),(orig,mirr,dll) in pairs.items():
                if finger(i) not in hold or finger(j) not in hold:
                    continue
                old,new = [calibrated(orig,w*(mirr-orig),offset) for w in WEIGHTS]
                if scheme=='package':
                    assert old==dll
                effect=error_change(i,j,old,new,cut)
                changes[scheme,mode,seed][effect]+=1
                genuine=finger(i)==finger(j)
                if (old>=cut)!=genuine:
                    misses=int((orig>=cut)!=genuine)+int((mirr>=cut)!=genuine)
                    errors[scheme,mode,'FR' if genuine else 'FA'][misses]+=1
                rows.append(dict(scheme=scheme,held='|'.join(map(str,hold)),mode=mode,seed=seed,
                                 finger_a=finger(i),shot_a=i%8+1,finger_b=finger(j),shot_b=j%8+1,
                                 cutoff=cut,offset=offset,original=orig,mirror=mirr,baseline=old,candidate=new,change=effect))
                for arm,value in zip(ARMS,(old,new)):
                    obs=(i,j,value,cut)
                    groups[scheme,mode,seed,arm].append(obs)
                    local[arm].append(obs)
            if scheme=='fold':
                for arm,obs in local.items():
                    assert len(obs)==120
                    folds_out.append(dict(held_a=hold[0],held_b=hold[1],mode=mode,seed=seed,arm=arm,
                                          fixed_threshold=cut/1000,**counts(obs)))
    assert len(rows)==25740
    save(HERE/'archive.csv',[archive(HERE/'pairs.csv.gz',rows)])
    save(HERE/'fold-cells.csv',folds_out)
    save(HERE/'view-errors.csv',[dict(scheme=sc,mode=m,error=kind,both_wrong=c[2],one_wrong=c[1],neither_wrong=c[0])
         for (sc,m,kind),c in errors.items()])
    cells=[]
    for (sc,m,s,arm),obs in groups.items():
        assert len(obs)==(1200 if sc=='fold' else 780)
        c=changes[sc,m,s] if arm=='equal' else Counter()
        cells.append(dict(scheme=sc,mode=m,seed=s,arm=arm,**counts(obs),**{k:c[k] for k in
            ('new_fa','recovered_fa','new_fr','recovered_fr')}))
    save(HERE/'cells.csv',cells)
    summaries=[]
    for scheme in ('fold','package'):
        for arm in ARMS:
            curr=[r for r in cells if (r['scheme'],r['arm'])==(scheme,arm)]
            score = dict(scheme=scheme,arm=arm,clean=next(r['eer_pct'] for r in curr if r['mode']=='clean'),
                         noise=mean(r['eer_pct'] for r in curr if r['mode']!='clean'),
                         fa=sum(r['fa'] for r in curr),fr=sum(r['fr'] for r in curr))
            for seed in SEEDS:
                part=[r for r in curr if r['seed']==seed]
                assert len(part)==6
                score['noise_'+str(seed)]=mean(r['eer_pct'] for r in part)
                score['g5_'+str(seed)]=next(r['eer_pct'] for r in part if r['mode']=='g5')
            summaries.append(score)
    save(HERE/'summary.csv',summaries)
    old,new=summaries[:2]
    gates=[dict(criterion=k,current=old[k],candidate=new[k],delta=new[k]-old[k],passed=int(new[k]<=old[k]+1e-10))
           for k in ('clean','noise_13217','noise_13219','g5_13217','g5_13219','fa','fr')]
    delta=min(new[k]-old[k] for k in ('clean','noise'))
    gates.append(dict(criterion='strict_clean_or_noise_gain',current=0,candidate=delta,delta=delta,passed=int(delta < -1e-10)))
    save(HERE/'gates.csv',gates)
    for r in summaries:print(r,flush=True)
    print('Failed:',[r['criterion'] for r in gates if not r['passed']],flush=True)


if __name__=='__main__':
    evaluate(*read_native())
