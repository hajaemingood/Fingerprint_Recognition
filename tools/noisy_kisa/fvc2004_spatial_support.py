"""Test confidence-gated skeleton scores on held pairs of development fingers."""
import csv
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
import json
from math import floor
from statistics import mean

from fvc2004_spatial import (Counts, DATABASE, EVAL_CELLS, FINGERS, FIT_CELLS, OUTPUT as PREVIOUS,
                             SCRATCH, evidence, fit_local)
from goal_banks import DEV, EVEN, NOISE, ROOT, WORK, batch, input_rows, read, run, save, sha
from goal_score import calibrated_path, pairs, rule, scored

OUT = ROOT / 'log/fvc2004-spatial-support'
FOCUS = {(41, 42), (41, 44)}  # Reporting only.
PRIMARY = [(m,s) for m,s in EVAL_CELLS if m == 'clean' or m in NOISE]
# Minimum fractions/counts apply independently in both matching directions.
GATES = {'baseline': (0, 0, 0), 'ungated': (0, 0, 0), 'overlap': (.5, 0, 0),
         'matches': (0, 8, 0), 'both': (.5, 8, 0), 'both_typed': (.5, 8, .5),
         'cycle': (0, 0, 0), 'cycle_reward': (0, 0, 0), 'matches_cycle_reward': (0, 8, 0)}
CYCLE_CHECK = {'cycle':'both signs', 'cycle_reward':'positive only', 'matches_cycle_reward':'positive only'}


def banks():
    local, quality, receipts = {}, {}, []
    ids = [i for i in range(80) if 101 + i//8 in FINGERS]
    for cell in dict.fromkeys((*FIT_CELLS, *EVAL_CELLS)):
        mode, seed = cell
        p = SCRATCH / 'skeleton' / f'{mode}-{seed}.csv'
        receipt = json.loads(p.with_suffix('.json').read_text())
        manifest, images = input_rows(DATABASE, mode, seed)
        actual_images = [sha(ROOT/r['path']) for r in images if int(r['finger']) in FINGERS]
        expected = receipt['inputs']
        assert (expected['db'], expected['mode'], expected['seed'], expected['mask']) == (DATABASE,mode,seed,EVEN)
        assert actual_images == expected['images'] and sha(manifest) == expected['manifest']
        assert sha(p) == receipt['sha256']
        rows = read(p)
        lookup = {(int(r['i']), int(r['j'])): r for r in rows}
        assert len(lookup) == len(rows) == 780 and set(lookup) == set(combinations(ids,2))
        local[cell] = {ij: floor(1000*float(r['local']) + .5) if int(r['valid']) else None
                       for ij,r in lookup.items()}
        quality[cell] = lookup
        receipts.append(dict(mode=mode, seed=seed, pairs=len(rows), bank=str(p.relative_to(ROOT)),
                             sha256=receipt['sha256'], manifest_sha256=expected['manifest'],
                             geometry_header_at_extraction=expected['sources']['src/matching/minutiae_geometry.h']))
    save(OUT/'banks.csv', receipts)
    return local, quality


def regions(quality,exe):
    details, focus = [], []
    for mode,seed in PRIMARY:
        _, images = input_rows(DATABASE,mode,seed)
        indexed = {(int(r['finger']),int(r['shot'])):r for r in images}
        for i,j in sorted(FOCUS):
            source, target = [indexed[101+k//8,1+k%8] for k in (i,j)]
            raw = quality[mode,seed][i,j]
            proc = run(exe, ROOT/source['path'], ROOT/target['path'], capture_output=True, text=True)
            rows = list(csv.DictReader(proc.stdout.splitlines()))
            assert len(rows) == 8
            scores = []
            for direction in ('ab','ba'):
                d = [r for r in rows if r['direction']==direction]
                assert len({r['quadrant'] for r in d}) == 4
                overlap = sum(int(r['source_overlap']) for r in d)/sum(int(r['source_active']) for r in d)
                count = sum(int(r['target_matches']) for r in d)
                assert abs(overlap-float(raw['overlap_'+direction])) < 1e-9
                assert count == int(raw['pairs_'+direction])
                assert all(int(r['typed_total']) == int(raw['typed_'+direction]) for r in d)
                scores.append(float(d[0]['score']))
            assert abs(mean(scores)-float(raw['local'])) < 1e-9
            keys = dict(db=DATABASE, mode=mode, seed=seed, finger=106, shot_a=1+i%8, shot_b=1+j%8)
            details.extend(dict(**keys, **r) for r in rows)
            focus.append(dict(**keys, sha_a=source['tiff_sha256'], sha_b=target['tiff_sha256'],
                              **{k:v for k,v in raw.items() if k not in ('i','j')}))
    save(OUT/'alignment-quadrants.csv',details)
    save(OUT/'focus-evidence.csv',focus)


def cycle_features(quality,exe):
    def collect(cell):
        mode,seed = cell
        _, images = input_rows(DATABASE,mode,seed)
        directory = (ROOT/images[0]['path']).parent
        angle = int(mode[3:]) if mode.startswith('rot') else 0
        proc = run(exe,'--bank',directory,EVEN,angle,capture_output=True,text=True)
        rows = list(csv.DictReader(proc.stdout.splitlines()))
        lookup = quality[cell]
        assert len(rows) == len(lookup) and {(int(r['i']),int(r['j'])) for r in rows} == set(lookup)
        for r in rows:
            old = lookup[int(r['i']),int(r['j'])]
            assert r['valid']==old['valid'] and abs(float(r['local'])-float(old['local']))<1e-9
            assert bool(r['cycle_rms'])==bool(int(r['valid']))
            old['cycle_rms'] = r['cycle_rms']
        return [dict(mode=mode,seed=seed,**r) for r in rows]
    with ThreadPoolExecutor(max_workers=3) as pool:
        save(OUT/'cycle-evidence.csv',(r for rows in pool.map(collect,EVAL_CELLS) for r in rows))


def confidence(row):
    directions = ('ab','ba')
    counts = [int(row['pairs_'+d]) for d in directions]
    typed = [int(row['typed_'+d])/max(n,1) for n,d in zip(counts,directions)]
    return min(float(row['overlap_'+d]) for d in directions), min(counts), min(typed)


def alignment_rates(quality):
    counts = defaultdict(Counter)
    for mode,seed in PRIMARY:
        for (i,j),r in quality[mode,seed].items():
            a,b = 101+i//8,101+j//8
            group = 'genuine' if a==b else f'{a}-{b}'
            valid = int(r['valid'])
            consistent = bool(valid and float(r['cycle_rms'])<=4)
            enough = min(int(r['pairs_ab']),int(r['pairs_ba']))>=8
            c = counts[mode,seed,group]
            c.update(dict(pairs=1,valid=valid,consistent=int(consistent),consistent_with_8=int(consistent and enough)))
    save(OUT/'alignment-rates.csv',[dict(mode=m,seed=s,group=g,**c) for (m,s,g),c in counts.items()])


def impostor_shifts(changes):
    totals = Counter()
    for row in changes:
        if (row['mode'],row['seed']) in PRIMARY and row['finger_a']!=row['finger_b']:
            totals[row['gate'],row['finger_a'],row['finger_b'],row['adjusted_accept']] += 1
    rows = []
    for name in GATES:
        for a,b in combinations(FINGERS,2):
            added, removed = (totals[name,a,b,k] for k in (1,0))
            rows.append(dict(db=DATABASE,gate=name,finger_a=a,finger_b=b,comparisons=64*len(PRIMARY),
                             new_fa=added,recovered_fa=removed,net_extra_fa=added-removed))
    save(OUT/'impostor-changes.csv',rows)
    return rows


def evaluate(local, quality):
    batch([('current', DATABASE, m,s,EVEN) for m,s in EVAL_CELLS])
    history = {(int(r['hold_a']),int(r['hold_b']),r['mode'],int(r['seed']),int(r['strength'])):r
               for r in read(PREVIOUS/'skeleton/fold-cells.csv')}
    previous_fit = {(int(r['hold_a']),int(r['hold_b'])):r for r in read(PREVIOUS/'skeleton/local-fit.csv')}
    total = defaultdict(Counts)
    changes, folds, focus, training = [], [], [], []
    regressions, applied = Counter(), Counter()
    for a,b in combinations(FINGERS,2):
        train = set(FINGERS)-{a,b}
        label = f'pair-coverage-ordinary-{a}-{b}'
        scale = fit_local(local,train)
        fit = previous_fit[a,b]
        assert set(map(int,fit['train_ids'].split('|'))) == train
        assert sha(calibrated_path(DATABASE,label)) == fit['deep_matrix_sha256']
        assert max(abs(x-float(fit[k])) for x,k in zip(scale,('mean_genuine','mean_impostor'))) < 1e-9
        fixed = round(1000*float(history[a,b,'clean',0,0]['fixed_cutoff']))
        training.append(dict(**fit, threshold_source='ordinary baseline; complementary three training IDs, clean'))
        for mode,seed in EVAL_CELLS:
            orientation = 'clean_noisy' if mode.startswith('rot') else 'nn'
            values = scored(pairs('current',DATABASE,mode,seed,EVEN,orientation,label),rule(DATABASE))
            per_fold = {k:Counts() for k in GATES}
            for i,j,base,texture,minutiae in values:
                if not {101+i//8,101+j//8} <= {a,b}:
                    continue
                value = local[mode,seed][i,j]
                signal = evidence(value,scale)
                raw = quality[mode,seed][i,j]
                overlap, matches, typed = confidence(raw)
                consistent = bool(raw['cycle_rms']) and float(raw['cycle_rms']) <= 4
                for name,(o,n,t) in GATES.items():
                    use = name!='baseline' and value is not None and overlap>=o and matches>=n and typed>=t
                    if name in CYCLE_CHECK and (CYCLE_CHECK[name]=='both signs' or signal>0):
                        use = use and consistent
                    score = max(0,min(1000,floor(base + (10*signal if use else 0) + .5)))
                    per_fold[name].add(i,j,score,fixed,value is not None)
                    total[name,mode,seed].add(i,j,score,fixed,value is not None)
                    applied[name,mode,seed] += int(use)
                    changed = (score>=fixed) != (base>=fixed)
                    is_focus = (i,j) in FOCUS
                    if changed or is_focus:
                        row = dict(db=DATABASE,hold_a=a,hold_b=b,mode=mode,seed=seed,orientation=orientation,
                                   gate=name,finger_a=101+i//8,shot_a=1+i%8,finger_b=101+j//8,shot_b=1+j%8,
                                   base=base,adjusted=score,fixed=fixed,base_accept=int(base>=fixed),
                                   adjusted_accept=int(score>=fixed),use=int(use),local_milli=value,
                                   min_overlap=overlap,min_pairs=matches,min_typed_fraction=typed,cycle_rms=raw['cycle_rms'],
                                   texture=texture,minutiae=minutiae)
                        if changed:
                            changes.append(row)
                        if is_focus:
                            focus.append(row)
                            if changed and (mode,seed) in PRIMARY:
                                regressions[name,1+j%8,'new' if score<fixed else 'recovered'] += 1
            for name,c in per_fold.items():
                stats = c.metrics()
                assert (stats['genuine'],stats['impostor']) == (56,64)
                if name in ('baseline','ungated'):
                    old = history[a,b,mode,seed,0 if name=='baseline' else 10]
                    assert all(abs(stats[k]-float(old[k]))<1e-9 for k in stats)
                folds.append(dict(db=DATABASE, hold_a=a,hold_b=b, mode=mode,seed=seed,orientation=orientation,
                                  gate=name,fixed_cutoff=fixed/1000,**stats))
    pooled = [dict(db=DATABASE,gate=name,mode=m,seed=s,applied=applied[name,m,s],**counts.metrics())
              for (name,m,s),counts in total.items()]
    assert all((r['genuine'],r['impostor'])==(560,640) for r in pooled)
    summary = []
    for name in GATES:
        rows = [r for r in pooled if r['gate']==name]
        main = [r for r in rows if (r['mode'],r['seed']) in PRIMARY]
        result = dict(gate=name, clean=next(r['eer_pct'] for r in main if r['mode']=='clean'),
                      noise=mean(r['eer_pct'] for r in main if r['mode'] in NOISE),
                      rotation=mean(r['eer_pct'] for r in rows if r['mode'].startswith('rot')),
                      **{f'noise_{s}':mean(r['eer_pct'] for r in main if r['seed']==s) for s in DEV},
                      **{k:sum(r[k] for r in main) for k in ('applied','fa','fr','target_fa','other_fr')},
                      **{f'pair_2_{j}_{d}':regressions[name,j,d] for j in (3,5) for d in ('new','recovered')})
        base = summary[0] if summary else result
        result['prior_gate'] = (
            result['noise']<base['noise'] and result['target_fa']<base['target_fa']
            and all(result[k]<=base[k] for k in ('clean','fa','other_fr',*(f'noise_{s}' for s in DEV))))
        result['passes'] = result['prior_gate'] and result['fr']<=base['fr']
        summary.append(result)
    for name,rows in [('training',training),('fold-cells',folds),('pooled-cells',pooled),
                      ('decision-changes',changes),('focus-decisions',focus),('summary',summary)]:
        save(OUT/(name+'.csv'),rows)
    shifts = impostor_shifts(changes)
    for r in summary:
        assert r['fa']-summary[0]['fa'] == sum(x['net_extra_fa'] for x in shifts if x['gate']==r['gate'])
    return summary


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    protocol = dict(database=DATABASE, development_ids=FINGERS,fit_cells=FIT_CELLS,evaluation=EVAL_CELLS,
                    strength_milliscore=10,gates=GATES,gate_fields=['minimum overlap','minimum matches',
                    'minimum same-type fraction'],common_to_both_directions=True,
                    followup_after_support_screen=CYCLE_CHECK,cycle_rms_limit_pixels=4,
                    eligibility='original and each noise seed EER no worse; mean noise and 102-106 FA lower; '
                    'total FA and other (104/108/110) FR no worse; additionally check total FR no worse')
    (OUT/'protocol.json').write_text(json.dumps(protocol,indent=2)+'\n',encoding='utf-8')
    local, quality = banks()
    exe = WORK / 'skeleton_alignment_trace.exe'
    run('g++','-std=c++17','-O3','-Wl,--no-insert-timestamp','-Iinclude','-Isrc','-Itools/fvc','-Itools/noise',
        'tools/noisy_kisa/skeleton_alignment_trace.cpp','tools/fvc/tiff_image.cpp',
        'tools/noise/image_transform.cpp','tools/noise/gaussian_noise.cpp',
        '-lwindowscodecs','-lole32','-luuid','-o',exe)
    regions(quality,exe)
    cycle_features(quality,exe)
    alignment_rates(quality)
    result = evaluate(local,quality)
    protected = [r for r in read(PREVIOUS/'assets.csv') if r['path'].endswith('IndustryAlgorithm.dll')]
    assert len(protected)==3 and all(sha(ROOT/r['path'])==r['sha256'] for r in protected)
    sources = [ROOT/'src/matching/minutiae_geometry.h',ROOT/'src/feature/skeleton_minutiae.h',
               ROOT/'tools/noisy_kisa/skeleton_alignment_trace.cpp',ROOT/'tools/noisy_kisa/fvc2004_spatial_support.py',
               ROOT/'tools/noisy_kisa/fvc2004_spatial.py',ROOT/'tools/noise/image_transform.cpp',
               ROOT/'tools/noisy_kisa/goal_score.py',ROOT/'tools/noisy_kisa/development_pair_coverage.py',
               WORK/'skeleton_alignment_trace.exe']
    save(OUT/'assets.csv',protected+[dict(path=str(p.relative_to(ROOT)),sha256=sha(p)) for p in sources])
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
