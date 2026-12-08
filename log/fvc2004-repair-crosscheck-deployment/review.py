"""Development-only review. Try one historical MCC correction when both templates are compact."""
import csv
import gzip
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'tools/noisy_kisa'))
from dist_screen import counts
from goal_banks import DB, DEV, NOISE, read, save, sha
from repair_crosscheck_inputs import scenarios
from repair_crosscheck_validate import Frames, OUT as STUDY

def index(r,side):
    return (int(r['finger_'+side])-101)*8+int(r['shot_'+side])-1

def main():
    previous=ROOT/'log/fvc2004-mcc'
    mcc=previous/'development-pairs.csv.gz'
    assert sha(mcc)==read(previous/'archives.csv')[0]['sha256']
    bank=Frames('dev')
    compact={}
    for m,s in scenarios(DEV):
        frames,_=bank.load(DB[-1],m,s)
        compact[m,s]={i for i,v in frames.items() if len(v)==2064}
    current={}
    with gzip.open(STUDY/'development-pairs.csv.gz','rt') as f:
        for r in csv.DictReader(f):
            current[r['mode'],int(r['seed']),index(r,'a'),index(r,'b')]=int(r['dll'])
    prior={(r['mode'],int(r['seed'])):r for r in read(STUDY/'development.csv')}
    thresholds={(int(r['held_a']),int(r['held_b'])):round(float(r['fixed'])*1000)
                for r in read(STUDY/'development-folds.csv') if r['mode']=='clean'}
    groups=defaultdict(list)
    with gzip.open(mcc,'rt') as f:
        for r in csv.DictReader(f):
            assert r['direction']=='both'
            m,s=r['mode'],int(r['seed']);i,j=index(r,'a'),index(r,'b')
            k=int(r['fixed_threshold'])
            assert k==thresholds[int(r['hold_a']),int(r['hold_b'])]
            base=current[m,s,i,j];gate=i in compact[m,s] and j in compact[m,s]
            if gate:assert base==int(r['dist'])
            new=int(r['mcc']) if gate else base
            groups[m,s].append((i,j,k,gate,base,new))
    rows=[];summary=[]
    for (m,s),obs in groups.items():
        assert len(obs)==1200
        for arm,column in [('deployed',4),('compact-mcc',5)]:
            metrics=counts([(p[0],p[1],p[column],p[2]) for p in obs])
            if arm=='deployed':assert all(abs(float(prior[m,s][key])-v)<1e-9 for key,v in metrics.items())
            rows.append(dict(arm=arm,mode=m,seed=s,both_compact=sum(p[3] for p in obs),
                changed_scores=sum(p[4]!=p[column] for p in obs),**metrics))
    for arm in ('deployed','compact-mcc'):
        group=[r for r in rows if r['arm']==arm]
        assert len(group)==13
        summary.append(dict(arm=arm,clean=next(r['eer_pct'] for r in group if r['mode']=='clean'),
            noise=mean(mean(r['eer_pct'] for r in group if r['mode']==m) for m in NOISE),
            **{f'noise_{s}':mean(r['eer_pct'] for r in group if r['seed']==s) for s in DEV},
            fa=sum(r['fa'] for r in group),fr=sum(r['fr'] for r in group)))
    save(HERE/'review-development-cells.csv',rows)
    save(HERE/'review-development-summary.csv',summary)
    print(summary,flush=True)

if __name__=='__main__':main()
