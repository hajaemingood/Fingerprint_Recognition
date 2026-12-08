"""Summarize the deployed package's archived held-five pairs, with matched clean references."""
import csv
import gzip
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
sys.path.insert(0, str(ROOT/'tools/noisy_kisa'))
from goal_banks import DB, NOISE, TEST, read, save, sha
from dist_screen import eer

PRIOR = ROOT/'log/fvc2004-capture-residual'
MODES = ('clean', *NOISE)


def read_cells(db, archives):
    path = PRIOR/f'{db}-pairs.csv.gz'
    assert sha(path) == archives[path.name]['sha256']
    cells = defaultdict(dict)
    with gzip.open(path, 'rt', newline='') as stream:
        for r in csv.DictReader(stream):
            if (r['split'], r['coefficients'], r['direction'], r['angle']) != ('held-5', 'package', 'both', '0'):
                continue
            if r['mode'] not in MODES:
                continue
            key = tuple((int(r['finger_'+s])-101)*8 + int(r['shot_'+s])-1 for s in ('a','b'))
            group = cells[r['mode'],int(r['seed'])]
            assert key not in group
            group[key] = (int(r['dist']), float(r['dist_texture']), float(r['dist_minutiae']), int(r['cutoff']))
    assert set(cells) == {('clean',0)} | {(mode,seed) for mode in NOISE for seed in TEST}
    assert all(len(g)==780 and g.keys()==cells['clean',0].keys() for g in cells.values())
    return cells


def percentile(values, p):
    # Linear interpolation at p*(n-1), including the endpoints.
    values = sorted(values)
    rank = (len(values)-1)*p
    i = int(rank)
    return values[i] + (rank-i)*(values[min(i+1,len(values)-1)]-values[i])


def analyze():
    assets = {r['path']:r for r in read(PRIOR/'assets.csv')}
    assert sha(ROOT/'dist/IndustryAlgorithm.dll')==assets[str(Path('dist/IndustryAlgorithm.dll'))]['sha256']
    archives = {r['path']:r for r in read(PRIOR/'final-archives.csv')}
    refs = {(r['db'],r['mode'],int(r['seed'])):r for r in read(PRIOR/'final-cells.csv')
            if (r['arm'],r['split'],r['coefficients'],r['direction'],r['angle'])==('dist','held-5','package','both','0')}
    results, fingers, captures, at_eer = [],[],[],[]
    for db in DB:
        cells = read_cells(db,archives)
        clean = cells['clean',0]
        for mode in MODES:
            groups = [g for (m,s),g in sorted(cells.items()) if m==mode]
            row = dict(db=db,mode=mode,seeds=len(groups),genuine=140*len(groups),impostor=640*len(groups))
            for index,name in enumerate(('kisa','texture','minutiae')):
                # Integer rounding in single-branch diagnostics matches the deployed score resolution.
                rates = [eer((ij,int(v[index]*(1 if index==0 else 1000)+.5)) for ij,v in group.items())[0]
                         for group in groups]
                row[name+'_eer_pct'] = mean(rates)
                for is_genuine,label in ((True,'gen'),(False,'imp')):
                    offsets = [v[index]-clean[ij][index] for group in groups for ij,v in group.items()
                               if (ij[0]//8==ij[1]//8)==is_genuine]
                    row[name+'_'+label+'_mean_delta_from_clean'] = mean(offsets)
            for is_genuine,label in ((True,'gen'),(False,'imp')):
                pairs = [v[0] for group in groups for (i,j),v in group.items() if (i//8==j//8)==is_genuine]
                row[label+'_median'] = median(pairs)
                row[label+('_p05' if is_genuine else '_p99')] = percentile(pairs,.05 if is_genuine else .99)
            cutoffs = {v[3] for group in groups for v in group.values()}
            assert len(cutoffs)==1
            row['fixed_cutoff'] = cutoffs.pop()
            bad = Counter()
            bad_shots = Counter()
            for (m,seed),group in cells.items():
                if m!=mode:
                    continue
                rerate,eth=eer((ij,v[0]) for ij,v in group.items())
                reference_cell=refs[db,mode,seed]
                assert eth==round(1000*float(reference_cell['eer_threshold'])) and abs(rerate-float(reference_cell['eer_pct']))<1e-9
                eer_errors=Counter()
                for (i,j),(score,_,_,cutoff) in group.items():
                    gen = i//8==j//8
                    if gen!=(score>=eth):
                        eer_errors['fr' if gen else 'fa',101+i//8,101+j//8]+=1
                    if gen!=(score>=cutoff):
                        kind = 'fr' if gen else 'fa'
                        bad[kind,101+i//8,101+j//8]+=1
                        bad_shots[kind,101+i//8,i%8+1,101+j//8,j%8+1]+=1
                for (kind,a,b),n in sorted(eer_errors.items()):
                    at_eer.append(dict(db=db,mode=mode,seed=seed,eer_threshold=eth,error=kind,finger_a=a,finger_b=b,count=n))
            for kind in ('fa','fr'):
                row[kind] = sum(n for (k,_,_),n in bad.items() if k==kind)
            reference = [refs[db,mode,s] for m,s in cells if m==mode]
            assert abs(row['kisa_eer_pct']-mean(float(r['eer_pct']) for r in reference))<1e-9
            assert all(row[k]==sum(int(r[k]) for r in reference) for k in ('fa','fr'))
            results.append(row)
            for (kind,a,b),n in sorted(bad.items()):
                fingers.append(dict(db=db,mode=mode,error=kind,finger_a=a,finger_b=b,count=n))
            for (kind,a,u,b,v),n in sorted(bad_shots.items()):
                captures.append(dict(db=db,mode=mode,error=kind,finger_a=a,shot_a=u,finger_b=b,shot_b=v,count=n))
    save(OUT/'conditions.csv',results)
    save(OUT/'finger-errors.csv',fingers)
    save(OUT/'capture-errors.csv',captures)
    save(OUT/'eer-point-errors.csv',at_eer)


if __name__=='__main__':
    analyze()
