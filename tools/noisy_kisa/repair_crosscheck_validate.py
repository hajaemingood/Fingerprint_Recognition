"""Prove development parity, freeze the DLL, then score each held and full pair."""
import csv
import ctypes as ct
import gzip
import io
import json
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import combinations
from statistics import mean
from dist_screen import audit_gz, counts
from goal_banks import DB, DEV, TEST, EVEN, NOISE, bankpath, input_rows, read, save, sha
from noise_gate_screen import compare_raw, matcher, payload
from repair_crosscheck_build import DLL, DIST, OUT, PREV, ROOT, WORK, LOCK, REPAIR, dump
from repair_crosscheck_inputs import EVEN_IDS, scenarios

SENSOR=DB[-1]
HIST=ROOT/'log/fvc2004-capture-residual'

def wire(data):
    return (ct.c_ubyte*len(data)).from_buffer_copy(data)

def unpack(frame,db):
    data=bytes(frame)
    if db!=SENSOR:
        assert len(data)==2056
        return frame,frame
    assert data[:6]==b'DPRC\x01\x03' and data[7]==0 and len(data)==8+2056*data[6]
    a=wire(data[8:2064])
    return a,(a if len(data)==2064 else wire(data[2064:]))

def rule(compare,a,b):
    aa,ar=a;ba,br=b
    base=compare_raw(compare,aa,ba)
    full=compare_raw(compare,ar,br)
    if full<=base:return full
    return full if compare_raw(compare,ar,ba)>base and compare_raw(compare,aa,br)>base else base

class Frames:
    def __init__(self,stage):
        self.receipts={x['tiff']:x for x in read(OUT/(stage+'-extraction.csv'))}
        self.dll=sha(DLL)
        self.folder=WORK/'templates'/self.dll
        self.baselines={(x['db'],x['mode'],int(x['seed'])):x for x in read(
            (ROOT/'log/fvc2004-noise-gate/banks.csv') if stage=='dev' else HIST/'final-inputs.csv')}
        self.stage=stage

    @lru_cache(maxsize=10)
    def load(self,db,mode,seed):
        rec=self.baselines[db,mode,seed];p=ROOT/rec['original']
        assert sha(p)==rec['original_sha256']
        raw=payload(p);frames={};parts={}
        manifest,rows=input_rows(db,mode,seed)
        if self.stage=='final':assert sha(manifest)==rec['manifest_sha256']
        for row in rows:
            i=(int(row['finger'])-101)*8+int(row['shot'])-1
            if self.stage=='dev' and int(row['finger']) not in EVEN_IDS:continue
            k=row['tiff_sha256'];file=self.folder/(k+'.bin');receipt=self.receipts[k]
            assert receipt['dll']==self.dll and sha(file)==receipt['template']
            frames[i]=wire(file.read_bytes());parts[i]=unpack(frames[i],db)
            assert bytes(parts[i][0])==bytes(raw[i]),(db,mode,seed,i)
        return frames,parts

def develop():
    bank=Frames('dev')
    base=matcher(DIST).KISA_Compare;actual=matcher(DLL).KISA_Compare
    cuts={(int(r['hold_a']),int(r['hold_b'])):round(float(r['fixed_threshold'])*1000)
          for r in read(HIST/'training.csv')}
    previous={(r['mode'],int(r['seed'])):r for r in read(PREV/'cells.csv') if r['arm']=='crosscheck'}
    metrics=[];pairs=[];cutrows=[]
    for m,s in scenarios(DEV):
        frames,parts=bank.load(SENSOR,m,s)
        p=bankpath('current',SENSOR,m,s,EVEN)
        rec=json.loads(p.with_suffix('.json').read_text())
        assert sha(p)==rec['sha256'] and rec['identity']['assets']==[sha(REPAIR),LOCK['runtime'],sha(input_rows(SENSOR,m,s)[0])]
        repaired=payload(p)
        assert all(bytes(parts[i][1])==bytes(repaired[i]) for i in frames)
        scores={}
        for i,j in combinations(sorted(frames),2):
            expected=rule(base,parts[i],parts[j]);got=compare_raw(actual,frames[i],frames[j])
            assert got==expected,(m,s,i,j,got,expected)
            scores[i,j]=got
            pairs.append((m,s,101+i//8,1+i%8,101+j//8,1+j%8,expected,got))
        pooled=[]
        for (a,b),cut in cuts.items():
            obs=[(i,j,v,cut) for (i,j),v in scores.items() if {101+i//8,101+j//8}<={a,b}]
            pooled+=obs
            cutrows.append(dict(db=SENSOR,mode=m,seed=s,held_a=a,held_b=b,fixed=cut/1000,**counts(obs)))
        c=counts(pooled)
        assert len(scores)==780 and len(pooled)==1200
        assert all(abs(float(previous[m,s][k])-v)<1e-10 for k,v in c.items())
        metrics.append(dict(db=SENSOR,mode=m,seed=s,unique_pairs=len(scores),score_differences=0,**c))
    archive=OUT/'development-pairs.csv.gz'
    with io.StringIO(newline='') as stream:
        w=csv.writer(stream);w.writerow('mode seed finger_a shot_a finger_b shot_b diagnostic dll'.split());w.writerows(pairs)
        data=stream.getvalue().encode('ascii')
    if archive.exists():
        with gzip.open(archive,'rb') as f:assert data==f.read()
    else:
        archive.write_bytes(gzip.compress(data,mtime=0))
    save(OUT/'development.csv',metrics);save(OUT/'development-folds.csv',cutrows)
    build=json.loads((OUT/'build.json').read_text())
    assert sha(DLL)==build['dll'] and sha(DIST)==build['baseline']
    snapshot=dict(**build,protocol_sha256=sha(OUT/'protocol.json'),
        thresholds={db:LOCK['thresholds'][db]['package'] for db in DB},
        development_unique_pairs=len(pairs),development_differences=0,
        development_archive=audit_gz(archive,len(pairs)))
    freeze=OUT/'frozen.json'
    if freeze.exists():assert json.loads(freeze.read_text())==snapshot
    else:dump(freeze,snapshot)
    print('Development parity. Frozen:',build['dll'],len(pairs),'pairs',flush=True)

def rejected(func,a,b):
    score=ct.c_double(-1);err=ct.c_int();msg=ct.create_string_buffer(256)
    ok=func(a,b,ct.byref(score),ct.byref(err),msg)
    return ok,err.value,score.value

def verify_final():
    lock=json.loads((OUT/'frozen.json').read_text())
    assert sha(DLL)==lock['dll'] and sha(DIST)==lock['baseline']
    assert sha(DLL.with_name('onnxruntime.dll'))==LOCK['runtime']==sha(DIST.with_name('onnxruntime.dll'))
    assert sha(OUT/'protocol.json')==lock['protocol_sha256']
    return lock

def final():
    lock=verify_final();src=Frames('final')
    actual=matcher(DLL).KISA_Compare;base=matcher(DIST).KISA_Compare
    history={(r['db'],r['split'],r['mode'],int(r['seed']),r['direction']):r for r in read(HIST/'final-cells.csv')
             if r['arm']=='dist' and r['coefficients']=='package'}
    cells=[];shifts=[];audits=[];compat=[];n_held=0;n_full=0
    for db in DB:
        cut=lock['thresholds'][db]
        archive=OUT/(db+'-pairs.csv.gz');n=0
        with gzip.open(archive,'wt',newline='',compresslevel=5) as f:
            w=csv.writer(f)
            w.writerow('mode seed direction finger_a shot_a finger_b shot_b held dist candidate fixed dist_accept candidate_accept'.split())
            for m,s,d in [(m,s,'both') for m,s in scenarios(TEST)]+[('g40',s,d) for s in TEST for d in ('enroll','probe')]:
                lf,lp=src.load(db,* (('clean',0) if d=='probe' else (m,s)))
                rf,rp=src.load(db,* (('clean',0) if d=='enroll' else (m,s)))
                selected=defaultdict(list)
                check_compat=d=='both' and m in ('clean','impulse') and s in (0,TEST[0])
                for i,j in combinations(range(80),2):
                    a,b=101+i//8,101+j//8;held=a%2==1 and b%2==1
                    if d!='both' and not held:continue
                    old=compare_raw(base,lp[i][0],rp[j][0]);new=compare_raw(actual,lf[i],rf[j])
                    if db!=SENSOR:assert new==old
                    if check_compat and held:
                        assert compare_raw(actual,lp[i][0],rf[j])==old
                        assert compare_raw(actual,lf[i],rp[j][0])==old
                        if db==SENSOR:
                            assert rejected(base,lp[i][0],rf[j])==(0,4,0.0)
                            assert rejected(base,lf[i],rp[j][0])==(0,4,0.0)
                        else:
                            assert compare_raw(base,lp[i][0],rf[j])==old and compare_raw(base,lf[i],rp[j][0])==old
                    if held:selected['held-5'].append((i,j,old,new))
                    if d=='both':selected['all-10'].append((i,j,old,new))
                    w.writerow([m,s,d,a,i%8+1,b,j%8+1,int(held),old,new,cut,int(old>=cut),int(new>=cut)]);n+=1
                if check_compat:compat.append(dict(db=db,mode=m,seed=s,pairs=780,
                    new_reader_old_new_equal=780,new_reader_new_old_equal=780,
                    old_reader_equal_per_direction=780 if db!=SENSOR else 0,
                    old_reader_rejected_per_direction=780 if db==SENSOR else 0))
                for split,pairs in selected.items():
                    if d=='both':
                        if split=='all-10':n_full+=len(pairs)
                        else:n_held+=len(pairs)
                    diff=Counter()
                    for i,j,x,y in pairs:
                        genuine=i//8==j//8
                        diff['score_differences']+=x!=y
                        if (x>=cut)!=(y>=cut):
                            key=('recovered_' if (y>=cut)==genuine else 'new_')+('fr' if genuine else 'fa')
                            diff[key]+=1
                    meta=dict(db=db,split=split,coefficients='package',mode=m,seed=s,direction=d,angle=0)
                    shifts.append(dict(**meta,**{k:diff[k] for k in ('score_differences','new_fa','recovered_fa','new_fr','recovered_fr')}))
                    for col,arm in ((2,'dist'),(3,'candidate')):
                        metrics=counts([(p[0],p[1],p[col],cut) for p in pairs])
                        if arm=='dist':
                            r=history[db,split,m,s,d]
                            assert all(abs(float(r[k])-v)<1e-9 for k,v in metrics.items()),(db,split,m,s,d)
                        cells.append(dict(**meta,arm=arm,fixed_threshold=cut/1000,threshold_source='dist even-ID clean',**metrics))
        audits.append(audit_gz(archive,n))
        print('Scored',db,n,flush=True)
    assert (n_held,n_full)==(72540,293880)
    cross=[]
    for da,db in combinations(DB,2):
        for m,s in [('clean',0),('impulse',TEST[0])]:
            fa,pa=src.load(da,m,s);fb,pb=src.load(db,m,s)
            for i,j in [(0,8),(8,0),(0,0),(16,32)]:
                for first,second,rawfirst,rawsecond in [(fa[i],fb[j],pa[i][0],pb[j][0]),(fb[j],fa[i],pb[j][0],pa[i][0])]:
                    assert compare_raw(actual,first,second)==compare_raw(base,rawfirst,rawsecond)
            cross.append(dict(db_a=da,db_b=db,mode=m,seed=s,directions=2,comparisons=8,differences=0))
    summaries=[];condition=[]
    for split in ('held-5','all-10'):
        for arm in ('dist','candidate'):
            bydb=[]
            for db in DB:
                r=[x for x in cells if (x['db'],x['split'],x['arm'],x['direction'])==(db,split,arm,'both')]
                assert len(r)==31
                modes={}
                for mode in ('clean',*NOISE):
                    group=[v for v in r if v['mode']==mode]
                    modes[mode]=mean(v['eer_pct'] for v in group)
                    condition.append(dict(split=split,arm=arm,db=db,mode=mode,eer_pct=modes[mode],
                        fa=sum(v['fa'] for v in group),fr=sum(v['fr'] for v in group)))
                bydb.append(dict(split=split,arm=arm,db=db,clean=modes['clean'],noise=mean(modes[m] for m in NOISE),
                    fa=sum(x['fa'] for x in r),fr=sum(x['fr'] for x in r)))
            summaries.extend(bydb)
            summaries.append(dict(split=split,arm=arm,db='macro',clean=mean(x['clean'] for x in bydb),
                noise=mean(x['noise'] for x in bydb),fa=sum(x['fa'] for x in bydb),fr=sum(x['fr'] for x in bydb)))
    for name,data in [('cells',cells),('summary',summaries),('conditions',condition),('errors',shifts),
            ('archives',audits),('compatibility',compat),('cross-sensor',cross)]:save(OUT/(name+'.csv'),data)
    print([x for x in summaries if x['db']=='macro'],flush=True)

if __name__=='__main__':
    {'dev':develop,'final':final}[sys.argv[1]]()
