"""Independent final-score oracle using hash-identified source frames, plus secondary operating conditions."""
import hashlib
import json
import struct
from itertools import combinations
from statistics import mean
from goal_banks import ALL, ODD, DB, TEST, NOISE, bankpath, input_rows, read, save, sha
from dist_screen import counts
from noise_gate_screen import compare_raw, matcher, payload
from repair_crosscheck_build import DLL, DIST, LOCK, OUT, ROOT
from repair_crosscheck_inputs import scenarios
from repair_crosscheck_validate import HIST, SENSOR, verify_final, wire

def score4(func,a,b):
    x,y=a;u,v=b
    baseline=compare_raw(func,x,u)
    if x is y and u is v:return baseline,baseline
    full=compare_raw(func,y,v)
    if full<=baseline:return baseline,full
    if x is y or u is v:return baseline,baseline
    left=compare_raw(func,y,u)
    return baseline,full if left>baseline and compare_raw(func,x,v)>baseline else baseline

def frames(row,lock):
    db,m,s=row['db'],row['mode'],int(row['seed'])
    p=ROOT/row['original'];assert sha(p)==row['original_sha256']
    raw=payload(p)
    if db!=SENSOR:return {i:(v,v) for i,v in raw.items()}
    q=bankpath('current',db,m,s,int(row['mask']))
    receipt=json.loads(q.with_suffix('.json').read_text())
    assert sha(q)==receipt['sha256'] and sha(input_rows(db,m,s)[0])==row['manifest_sha256']
    if 'identity' in receipt:
        assert receipt['identity']['assets']==[lock['repair'],lock['runtime'],row['manifest_sha256']]
    else:
        assert receipt['dll_sha256']==lock['repair'] and receipt['manifest_sha256']==row['manifest_sha256']
    alt=payload(q)
    return {i:(v,v if bytes(v)==bytes(alt[i]) else alt[i]) for i,v in raw.items()}

def encode(db,views):
    a,b=views
    if db!=SENSOR:return a
    return wire(b'DPRC\x01\x03'+bytes((1 if a is b else 2,0))+bytes(a)+(b'' if a is b else bytes(b)))

def main():
    lock=verify_final()
    inputs={(r['db'],r['mode'],int(r['seed'])):r for r in read(HIST/'final-inputs.csv')}
    calibrators={r['db']:r for r in read(HIST/'held-calibrators.csv')}
    history={(r['db'],r['mode'],int(r['seed']),r['coefficients'],r['direction']):r for r in read(HIST/'final-cells.csv')
        if r['arm']=='dist' and r['split']=='held-5'}
    held=[i for i in range(80) if i//8%2==0]
    pack=matcher(DIST).KISA_Compare;candidate=matcher(DLL).KISA_Compare
    digests=[];diagnostics=[];rot=[];summary=[]
    for db in DB:
        r=calibrators[db];p=ROOT/r['dll']
        assert sha(p)==r['dll_sha256'] and sha(ROOT/r['coefficients'])==r['coefficients_sha256']
        fair=matcher(p).KISA_Compare
        clean=frames(inputs[db,'clean',0],lock)
        clean_scores={}
        for m,s in scenarios(TEST):
            x=frames(inputs[db,m,s],lock)
            digest=hashlib.sha256();fairpairs=[[],[]]
            limit=LOCK['thresholds'][db]['fair']
            for i,j in combinations(range(80),2):
                v,k=score4(pack,x[i],x[j])
                digest.update(struct.pack('<BBHH',i,j,v,k))
                if i//8%2==0 and j//8%2==0:
                    fairv,fairk=score4(fair,x[i],x[j])
                    if m=='clean':clean_scores[i,j]=k
                    for bucket,val in zip(fairpairs,(fairv,fairk)):bucket.append((i,j,val,limit))
            digests.append(dict(db=db,mode=m,seed=s,pairs=3160,score_sha256=digest.hexdigest()))
            for arm,obs in zip(('dist','candidate'),fairpairs):
                met=counts(obs)
                if arm=='dist':
                    rec=history[db,m,s,'fair','both']
                    assert all(abs(float(rec[key])-v)<1e-9 for key,v in met.items())
                diagnostics.append(dict(db=db,split='held-5',coefficients='held-excluded',arm=arm,
                    mode=m,seed=s,direction='both',fixed_threshold=limit/1000,**met))
        for angle in (-15,-10,-5,0,5,10,15):
            probe=frames(inputs[db,'rot'+str(angle),0],lock)
            enroll={i:encode(db,clean[i]) for i in held};attempt={i:encode(db,probe[i]) for i in held}
            cut=lock['thresholds'][db];pairs=[[],[]]
            for i,j in combinations(held,2):
                v,k=score4(pack,clean[i],probe[j])
                assert compare_raw(candidate,enroll[i],attempt[j])==k
                if angle==0:assert k==clean_scores[i,j]
                pairs[0].append((i,j,v,cut));pairs[1].append((i,j,k,cut))
            for arm,obs in zip(('dist','candidate'),pairs):
                met=counts(obs)
                if arm=='dist':
                    rec=history[db,'rot'+str(angle),0,'package','probe']
                    assert all(abs(float(rec[k])-v)<1e-9 for k,v in met.items())
                rot.append(dict(db=db,split='held-5',coefficients='package',arm=arm,direction='probe',
                    degrees=angle,fixed_threshold=cut/1000,source='hash-verified rotated descriptors; direct DLL compare',**met))
        print('Validated independent source frames:',db,flush=True)
    for arm in ('dist','candidate'):
        group=[]
        for db in DB:
            rows=[r for r in diagnostics if (r['arm'],r['db'])==(arm,db)]
            group.append(dict(arm=arm,db=db,clean=next(r['eer_pct'] for r in rows if r['mode']=='clean'),
                noise=mean(mean(r['eer_pct'] for r in rows if r['mode']==m) for m in NOISE),
                fa=sum(r['fa'] for r in rows),fr=sum(r['fr'] for r in rows)))
        summary.extend(group)
        summary.append(dict(arm=arm,db='macro',clean=mean(r['clean'] for r in group),
            noise=mean(r['noise'] for r in group),fa=sum(r['fa'] for r in group),fr=sum(r['fr'] for r in group)))
    for name,data in [('independent-scores',digests),('held-excluded-cells',diagnostics),
            ('held-excluded-summary',summary),('rotation',rot)]:save(OUT/(name+'.csv'),data)

if __name__=='__main__':main()
