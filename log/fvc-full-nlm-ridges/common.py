from pathlib import Path
import csv
import gzip
import json
import sys
from itertools import combinations
from statistics import median

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
PREV = OUT.parent/'fvc2004-reflection-typicality'
sys.path.insert(0, str(PREV))
from acquire import (Frames, HEADER, MODEL, compare_raw, counts, decoded, extractor,
                     finger, input_rows, matcher, read, save, scenarios, sha, wire)
from native_check import api_extract
from goal_banks import DB, DEV, NOISE, TEST, run

CFG = json.loads((OUT/'protocol.json').read_text())
LOCK = json.loads((PREV/'frozen.json').read_text())
LIVE = ROOT/'dist/IndustryAlgorithm.dll'
WORK = ROOT/'build/fvc-full-nlm-ridges'
SOURCE = WORK/'source'
ORIGINAL = ROOT/'build/fvc2004-reflection-typicality/source'
BINARY = WORK/'cmake/IndustryAlgorithm.dll'
CM = ROOT/'build/dependencies/cmake/bin/cmake.exe'
DEPLOY = OUT.parent/'fvc2004-reflection-deployment'
PAIRS = list(combinations(range(80),2))
CUT = LOCK['thresholds']

def save_rows(name, rows):
    save(OUT/name, rows)

def original_scores(db):
    path = PREV/(db+'-final-pairs.csv.gz')
    entry = next(r for r in read(PREV/'final-archives.csv') if r['path']==path.name)
    assert sha(path)==entry['sha256']
    cells = {}
    with gzip.open(path,'rt',newline='') as f:
        for row in csv.DictReader(f):
            key = row['mode'],int(row['seed'])
            pair = tuple((int(row['finger_'+s])-101)*8+int(row['shot_'+s])-1 for s in ('a','b'))
            cells.setdefault(key,{})[pair]=int(row['candidate'])
    assert len(cells)==31 and all(len(v)==3160 for v in cells.values())
    return cells

def baseline():
    assert sha(LIVE)==CFG['baseline_dll']==LOCK['dll']
    records=[]
    for role,p,key in [('dll',LIVE,'dll'),('runtime',LIVE.with_name('onnxruntime.dll'),'runtime'),
                       ('model',MODEL,'model'),('coefficients',HEADER,'coefficients')]:
        digest=sha(p)
        assert digest==LOCK[key]
        records.append(dict(role=role,path=p.relative_to(ROOT),sha256=digest))
    save_rows('assets.csv',records)
    cells=original_scores(DB[1])
    deltas=[[],[]]
    for seed in TEST:
        for (i,j),v in cells['g40',seed].items():
            deltas[int(finger(i)==finger(j))].append(v-cells['clean',0][i,j])
    assert [median(x) for x in deltas]==[57,-40]
    save_rows('g40-baseline.csv',[dict(kind=k,observations=len(v),median_delta=median(v))
                                  for k,v in zip(('impostor','genuine'),deltas)])

if __name__=='__main__':
    baseline()
