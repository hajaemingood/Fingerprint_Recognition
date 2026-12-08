"""Evaluate two FVC2004 branch corroboration rules on identical development pairs."""
import csv
import gzip
import json
import math
from collections import Counter, defaultdict
from statistics import mean

from dist_screen import audit_gz, counts
from goal_banks import ROOT, read, save, sha
from restore_ridges_screen import reasons, summary

OUT = ROOT/'log/fvc2004-branch-corroboration'
WORK = ROOT/'build/fvc2004-branch-corroboration'
PRIOR = ROOT/'log/fvc2004-gaussian-speckle'
GATE = ROOT/'log/fvc2004-noise-gate'
CONFIG = json.loads((OUT/'protocol.json').read_text())
ARMS = ('dist','magnitude','sign','cap')
DB = 'FVC2004_DB1_B'


def minutiae(arm,t0,m0,t1,m1):
    if arm=='sign':
        return min(m1,m0) if t1<=t0 else m1
    if arm=='cap':
        return min(m1,m0+max(0,t1-t0))
    return m1


def fuse(t,m):
    return math.floor(1000*(.22*t+.78*m)+.5)


def screen():
    source=PRIOR/'development-pairs.csv.gz'
    audit=audit_gz(source,28800)
    assert audit['uncompressed_sha256']==CONFIG['prior_development_uncompressed_sha256']
    assert audit['sha256']==read(PRIOR/'archive.csv')[0]['sha256']
    groups=defaultdict(list)
    changes=defaultdict(Counter)
    pairs=OUT/'development-pairs.csv.gz'
    modified=[]
    with gzip.open(source,'rt',newline='') as src, gzip.open(pairs,'wt',newline='') as dest:
        writer=csv.writer(dest)
        writer.writerow('hold_a,hold_b,mode,seed,direction,i,j,cutoff,dist,magnitude,sign,cap,t0,m0,t1,m1'.split(','))
        for r in csv.DictReader(src):
            a,b,i,j,op=map(int,(r[k] for k in ('hold_a','hold_b','i','j','op')))
            mode,seed,direction=r['mode'],int(r['seed']),r['direction']
            assert {101+i//8,101+j//8}<={a,b}<=set(CONFIG['development']) and i<j
            assert seed in [0,*CONFIG['development_seeds']]
            t0,m0,t1,m1=(float(r[k]) for k in ('dist_texture','dist_minutiae','magnitude_texture','magnitude_minutiae'))
            scores=[fuse(t0,m0),fuse(t1,m1),*[fuse(t1,minutiae(arm,t0,m0,t1,m1)) for arm in ARMS[2:]]]
            assert scores[:2]==[int(r['dist']),int(r['magnitude'])]
            writer.writerow([a,b,mode,seed,direction,i,j,op,*scores,t0,m0,t1,m1])
            for arm,v in zip(ARMS,scores):
                groups[arm,mode,seed,direction,a,b].append((i,j,v,op))
                if arm=='dist' or direction!='both':continue
                same=i//8==j//8
                for name,control in [('dist',scores[0]),('magnitude',scores[1])]:
                    if (v>=op)==(control>=op):continue
                    key=('recovered_' if (v>=op)==same else 'new_')+('fr' if same else 'fa')
                    changes[arm,name,mode,seed,101+i//8,101+j//8][key]+=1
                    modified.append(dict(arm=arm,control=name,mode=mode,seed=seed,hold_a=a,hold_b=b,
                        finger_a=101+i//8,shot_a=i%8+1,finger_b=101+j//8,shot_b=j%8+1,
                        outcome=key,cutoff=op,before=control,after=v,t0=t0,m0=m0,t1=t1,m1=m1,
                        effective_minutiae=minutiae(arm,t0,m0,t1,m1)))
    details=[];pooled=defaultdict(list)
    for (arm,m,s,d,a,b),items in groups.items():
        assert len(items)==120
        details.append(dict(db=DB,arm=arm,split='dev-held-two',hold_a=a,hold_b=b,mode=m,seed=s,direction=d,
            angle=int(m[3:]) if m.startswith('rot') else 0,fixed_threshold=items[0][3]/1000,
            threshold_source='dist complementary three IDs clean',**counts(items)))
        pooled[arm,m,s,d].extend(items)
    rows=[dict(db=DB,arm=a,mode=m,seed=s,direction=d,**counts(items)) for (a,m,s,d),items in pooled.items()]
    previous={(r['arm'],r['mode'],int(r['seed']),r['direction']):r for r in read(PRIOR/'pooled.csv')}
    result=[]
    for arm in ARMS:
        report=summary(rows,arm)
        for m in ('g40','speckle','mixed'):
            sub=[r for r in rows if (r['arm'],r['mode'],r['direction'])==(arm,m,'both')]
            report[m]=mean(r['eer_pct'] for r in sub)
            report[m+'_fr']=sum(r['fr'] for r in sub)
        if arm in ARMS[:2]:
            for r in (x for x in rows if x['arm']==arm):
                ref=previous[arm,r['mode'],r['seed'],r['direction']]
                assert all(float(ref[k])==r[k] for k in ('eer_pct','eer_threshold','fa','fr','genuine','impostor'))
            if arm=='dist':base=report
            failures=['control']
        else:
            failures=reasons(report,base)
            if report['g40']>=base['g40']:failures.append('g40_gain')
            if report['speckle']>base['speckle'] or report['speckle_fr']>base['speckle_fr']:failures.append('speckle')
        result.append(dict(**report,passed=int(not failures),reason='|'.join(failures)))
    save(OUT/'cells.csv',details);save(OUT/'pooled.csv',rows)
    save(OUT/'changed-pairs.csv',modified)
    save(OUT/'finger-errors.csv',[dict(arm=a,control=c,mode=m,seed=s,finger_a=i,finger_b=j,
        **{k:v[k] for k in ('new_fa','recovered_fa','new_fr','recovered_fr')}) for (a,c,m,s,i,j),v in changes.items()])
    save(OUT/'archive.csv',[audit_gz(pairs,28800)]);save(OUT/'selection.csv',result)
    passing=[r for r in result if r['passed']]
    chosen=min(passing,key=lambda r:(r['noise'],r['clean'],r['fa'],r['fr'],ARMS.index(r['arm']))) if passing else None
    (OUT/'decision.json').write_text(json.dumps(dict(winner=chosen['arm'] if chosen else None,
        selection=sha(OUT/'selection.csv'),protocol=sha(OUT/'protocol.json'),input=audit['uncompressed_sha256']),indent=2))
    for r in result:print(r)


if __name__=='__main__':screen()
