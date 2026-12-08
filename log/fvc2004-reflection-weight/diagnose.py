"""Attribute the change between the two frozen arms to their existing branches."""
import csv
import ctypes as ct
import gzip
import sys
from collections import defaultdict
from itertools import combinations
from statistics import mean

from screen import (CELLS, CONFIG, HERE, IDS, PRIOR, ROOT, audit_gz, counts,
                    dev_inputs, parts, read, save, sha)
from acquire import MATRIX

POINTS = HERE.parent / 'fvc2004-point-repeatability'
sys.path.insert(0, str(POINTS))
from experiment_b import adapted, branch_pair
from native import LIB


def score_branches():
    asset_hashes = {r['path']: r['sha256'] for r in read(POINTS / 'reproduction.csv')}
    for asset in (LIB, MATRIX, POINTS / 'experiment_b.py', POINTS / 'native.py'):
        assert sha(asset) == asset_hashes[str(asset.relative_to(ROOT))]
    matrix = (ct.c_float * 16384).from_buffer_copy(MATRIX.read_bytes())
    cache = ROOT / 'build/fvc2004-reflection-typicality/templates' / CONFIG['live_dll']
    hashes = {r['input_sha256']: r['template_sha256'] for r in read(PRIOR / 'dev-templates.csv')}
    scores = {}
    for mode, seed in CELLS:
        frames = {}
        for row in dev_inputs(mode, seed):
            key = row['tiff_sha256']
            path = cache / (key + '.bin')
            assert sha(path) == hashes[key] and int(row['finger']) in IDS
            frames[int(row['finger']), int(row['shot'])] = [adapted(v, matrix) for v in parts(path.read_bytes())]
        assert len(frames) == 40
        for a, b in combinations(sorted(frames), 2):
            scores[mode, seed, a, b] = [branch_pair(x, y) for x, y in zip(frames[a], frames[b])]
    return scores


def diagnose():
    receipt, = read(HERE / 'archive.csv')
    path = HERE / receipt['path']
    assert {k: str(v) for k, v in audit_gz(path, 25740).items()} == receipt
    scores = score_branches()
    changes = defaultdict(list)
    metrics = defaultdict(list)
    checked = set()
    with gzip.open(path, 'rt', newline='') as stream:
        for row in csv.DictReader(stream):
            scheme, mode, seed = row['scheme'], row['mode'], int(row['seed'])
            a, b = [(int(row['finger_'+s]), int(row['shot_'+s])) for s in ('a', 'b')]
            key = mode, seed, a, b
            normal, mirror = scores[key]
            assert (normal[0], mirror[0]) == (int(row['original']), int(row['mirror']))
            checked.add(key)
            i, j = [(f-101)*8 + shot-1 for f,shot in (a,b)]
            for arm, column in (('current','baseline'), ('equal','candidate')):
                metrics[scheme, mode, seed, arm].append((i, j, int(row[column]), int(row['cutoff'])))
            change = row['change']
            if change == 'same':
                continue
            tex = 220 * (mirror[1] - normal[1])
            minutiae = 780 * (mirror[2] - normal[2])
            direction = 1 if change in ('new_fa','recovered_fr') else -1
            assert (mirror[0] - normal[0]) * direction > 0
            for group in ('all', mode):
                changes[scheme, group, change].append((tex, minutiae, direction))
    assert len(checked) == len(scores) == 10140
    cells = read(HERE / 'cells.csv')
    assert len(cells) == len(metrics) == 52
    for row in cells:
        key = (row['scheme'], row['mode'], int(row['seed']), row['arm'])
        for column, value in counts(metrics.pop(key)).items():
            assert value == float(row[column])
    report = []
    for (scheme, mode, change), values in sorted(changes.items()):
        texture = sum(t*d > m*d for t,m,d in values)
        minutiae = sum(m*d > t*d for t,m,d in values)
        report.append(dict(scheme=scheme, mode=mode, change=change, observations=len(values),
                           larger_texture_effect=texture, larger_minutiae_effect=minutiae,
                           tie=len(values)-texture-minutiae,
                           mean_texture_mirror_minus_original=mean(t for t,m,d in values),
                           mean_minutiae_mirror_minus_original=mean(m for t,m,d in values)))
    save(HERE / 'branch-diagnostics.csv', report)
    print(f'Confirmed both view scores on {len(checked)} pairs and all {len(cells)} metric rows.')


if __name__ == '__main__':
    diagnose()
