import csv
import gzip
import hashlib
import json
import sys
from itertools import combinations
from pathlib import Path
from statistics import mean

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[1]
sys.path.insert(0,str(ROOT/'tools/noisy_kisa'))
from dist_screen import counts,eer,audit_gz
from goal_banks import HEADER,MODEL,read,save,sha,input_rows,run
from repair_crosscheck_inputs import decoded,extract,extractor,scenarios
from repair_crosscheck_validate import Frames,wire,OUT as STUDY
from noise_gate_screen import matcher,compare_raw

CFG=json.loads((OUT/'protocol.json').read_text())
PROTOCOL_SHA='4648f69d5269531100d8a6bc920b7f2765c921ee487d09fe4a20bf7a77172e8d'
assert sha(OUT/'protocol.json')==PROTOCOL_SHA
DB=CFG['database'];IDS=CFG['ids'];DEV=CFG['development_seeds'];TRAIN=CFG['training_seed']
CELLS=scenarios(DEV);FOLDS=list(combinations(IDS,2))
LIVE=ROOT/'dist/IndustryAlgorithm.dll'
WORK=ROOT/'build/fvc2004-point-repeatability'
MCC=ROOT/'log/fvc2004-mcc'
REVIEW=ROOT/'log/fvc2004-repair-crosscheck-deployment'

def finger(i):return 101+i//8
def index(r,side):
    return (int(r['finger_'+side])-101)*8+int(r['shot_'+side])-1

def inputs(m,s):
    return {(int(r['finger'])-101)*8+int(r['shot'])-1:r for r in input_rows(DB,m,s)[1] if int(r['finger']) in IDS}

def archive_scores():
    p=STUDY/'development-pairs.csv.gz'
    rec=json.loads((STUDY/'frozen.json').read_text())['development_archive']
    assert sha(p)==rec['sha256']
    with gzip.open(p,'rt',newline='') as f:
        return {(r['mode'],int(r['seed']),index(r,'a'),index(r,'b')):int(r['dll']) for r in csv.DictReader(f)}

def thresholds(base):
    return {fold:eer(((i,j),v) for (m,s,i,j),v in base.items() if m=='clean' and
        finger(i) not in fold and finger(j) not in fold)[1] for fold in FOLDS}

def summarise(rows):
    return dict(clean=next(r['eer_pct'] for r in rows if r['mode']=='clean'),
        noise=mean(r['eer_pct'] for r in rows if r['mode']!='clean'),
        **{f'noise_{s}':mean(r['eer_pct'] for r in rows if r['seed']==s) for s in DEV},
        **{k:sum(r[k] for r in rows) for k in ('fa','fr')})

def baseline():
    frozen=json.loads((STUDY/'frozen.json').read_text())
    assets=[]
    for label,p,k in [('deployment',LIVE,'dll'),('runtime',LIVE.with_name('onnxruntime.dll'),'runtime'),
        ('model',MODEL,'model'),('coefficients',HEADER,'coefficients')]:
        h=sha(p);assert h==frozen[k]
        assets.append(dict(role=label,path=str(p.relative_to(ROOT)),sha256=h))
    assert assets[0]['sha256']==CFG['baseline']
    save(OUT/'assets.csv',assets)
    base=archive_scores();cut=thresholds(base);bank=Frames('dev')
    checks=[];pool=[];ref={(r['mode'],int(r['seed'])):r for r in read(STUDY/'development.csv')}
    for m,s in CELLS:
        if (m,s) in [('clean',0),('g5',DEV[0])]:
            expected,_=bank.load(DB,m,s);fresh={}
            for i,r in inputs(m,s).items():
                p=ROOT/r['path'];assert sha(p)==r['tiff_sha256']
                data,_=extract(extractor(LIVE),decoded(p),i%2==1)
                assert data==bytes(expected[i])
                fresh[i]=wire(data)
            native=matcher(LIVE).KISA_Compare
            for i,j in combinations(sorted(fresh),2):
                assert compare_raw(native,fresh[i],fresh[j])==base[m,s,i,j]
            checks.append(dict(db=DB,mode=m,seed=s,images=40,pairs=780,template_differences=0,score_differences=0))
        obs=[(i,j,v,k) for fold,k in cut.items() for (mode,seed,i,j),v in base.items()
             if (m,s)==(mode,seed) and finger(i) in fold and finger(j) in fold]
        assert len(obs)==1200
        metrics=counts(obs);assert all(abs(float(ref[m,s][k])-v)<1e-10 for k,v in metrics.items())
        pool.append(dict(mode=m,seed=s,**metrics))
    save(OUT/'baseline-direct.csv',checks);save(OUT/'baseline-pooled.csv',pool)
    save(OUT/'thresholds.csv',[dict(hold_a=a,hold_b=b,training_ids='|'.join(str(v) for v in IDS if v not in (a,b)),cutoff=k) for (a,b),k in cut.items()])
    print(summarise(pool),flush=True)

if __name__=='__main__':baseline()
