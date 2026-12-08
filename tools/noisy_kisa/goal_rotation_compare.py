"""Compare both reference extractors against the frozen DLL on identical held rotations."""
from goal_final import (DB, EVEN, K, LIBS, ODD, OUT, ROOT, WORK, bankpath, batch,
                        check_native, coefficients, json, metrics, orientations, row,
                        rule, save, sha, sys)


ANGLES = (-15, -10, -5, 0, 5, 10, 15)


def prepare():
    lock = json.loads((OUT / 'frozen.json').read_text())
    assert sha(LIBS['final']) == lock['sha256']
    for arm in ('current', 'release'):
        batch([(arm, db, mode, 0, ODD) for db in DB
               for mode in ['clean', *(f'rot{d}' for d in ANGLES)]])


def compare():
    lock = json.loads((OUT / 'frozen.json').read_text())
    assert sha(LIBS['final']) == lock['sha256']
    outcomes, changes, inputs = [], [], []
    for db in DB:
        held = 'adapter-holdout-0-60' if db == DB[1] else 'fvc-benchmark-adapters-held-0'
        LIBS[held] = K / 'dll' / held / 'IndustryAlgorithm.dll'
        header = (K / 'fvc2002-adapter-60/adapter-holdout-0-60/continued.h'
                  if db == DB[1] else K / 'all-sensor-60/held-0.h')
        coefficients(db, 'held-reference', header)
        fixed = lock['cutoffs'][db]
        for angle in ANGLES:
            mode = f'rot{angle}'
            for arm in ('release', 'current', 'final'):
                pixels = bankpath(arm, db, mode, 0, ODD).with_suffix('.pixels')
                assert pixels.is_file()
                for line in pixels.read_text().splitlines():
                    name, digest = line.split(',')
                    inputs.append(dict(arm=arm, db=db, split='held-5', angle=angle,
                                       shot=name, transformed_pixels_fnv1a64=digest))
            for direction in (orientations(mode) if angle == 10 else ('clean_noisy',)):
                candidate = check_native('final', db, mode, 0, ODD, direction,
                                         lock['adapter'][db], lock['fusion'][db], 'final')
                for arm in ('release', 'current'):
                    previous = check_native(arm, db, mode, 0, ODD, direction,
                                            'held-reference', rule(db), held)
                    before = metrics(previous, ODD, fixed)
                    after = metrics(candidate, ODD, fixed)
                    if angle == 0:
                        assert previous == check_native(arm, db, 'clean', 0, ODD, 'nn',
                                                       'held-reference', rule(db), held)
                    outcomes.append(dict(reference=arm, db=db, angle=angle, orientation=direction,
                                         fixed_cutoff=fixed/1000, pairs=len(previous),
                                         **{'old_'+k:v for k,v in before.items()},
                                         **{'new_'+k:v for k,v in after.items()},
                                         delta_eer_pp=after['eer_pct']-before['eer_pct']))
                    for (i,j,v,t,m),(ii,jj,w,t2,m2) in zip(previous,candidate):
                        assert (i,j) == (ii,jj)
                        if (v >= fixed) != (w >= fixed):
                            changes.append(dict(reference=arm, db=db, angle=angle, orientation=direction,
                                                finger_a=101+i//8, shot_a=1+i%8, finger_b=101+j//8, shot_b=1+j%8,
                                                old_score=v, new_score=w, old_accept=int(v>=fixed), new_accept=int(w>=fixed),
                                                old_texture=t, new_texture=t2, old_minutiae=m, new_minutiae=m2))
    for db in DB:
        for angle in ANGLES:
            for arm in ('current','release','final'):
                for mask in (EVEN,ODD):
                    p = bankpath(arm, db, f'rot{angle}', 0, mask).with_suffix('.pixels')
                    if mask == ODD or not p.is_file():
                        continue
                    for line in p.read_text().splitlines():
                        name, digest = line.split(',')
                        inputs.append(dict(arm=arm, db=db, split='dev', angle=angle, shot=name, transformed_pixels_fnv1a64=digest))
    save('rotation-inputs.csv', inputs)
    save('rotation-comparison.csv', outcomes)
    if changes:
        save('rotation-candidate-changes.csv', changes)


if __name__ == '__main__':
    {'prepare':prepare, 'compare':compare}[sys.argv[1]]()
