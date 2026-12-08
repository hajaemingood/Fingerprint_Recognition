"""Validate the combined image processing in a real DLL and seal it before held evaluation."""
import csv
import gzip
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
import json
import shutil
from statistics import mean

from dist_screen import counts,eer,evaluate,orientations,raw,reference
from dist_run import (ALL,BUILD,CFG,DB,DEV,EVEN,FROZEN,K,LIBS,NOISE,ODD,OUT,PRIMARY,PROTOCOL,
    ROOT,ROT,TEST,WORK,build,calibrated_path,cells,collect_bank,dump,jobs_for,read,save,sha)
from dist_screen import audit_gz

def held_matcher(db):
    name='adapter-holdout-0-60' if db==DB[1] else 'fvc-benchmark-adapters-held-0'
    return K/'dll'/name/'IndustryAlgorithm.dll',calibrated_path(db,'held-reference')

def read_scores(arm,db,m,s,d,mask):
    p=WORK/'scores'/arm/f'{db}-{m}-{s}-{d}-{mask}.csv.gz'
    assert sha(p)==json.loads(p.with_suffix('.json').read_text())[1]
    with gzip.open(p,'rt') as f:return {(int(r['i']),int(r['j'])):int(r['score']) for r in csv.DictReader(f)}

def freeze():
    reference(DB[0])
    selected={}
    rows=[]
    for db,names in zip(DB,[[],['direction','quality'],['repair','guard','triangle']]):
        base=read(OUT/db/'release/summary.csv')[0];rows.append(base)
        options=[]
        for name in names:
            path=OUT/db/name/'summary.csv'
            if name=='triangle' and not path.exists():
                assert not json.loads((OUT/db/'triangle-decision.json').read_text())['passes']
                continue
            v=read(path)[0];rows.append(v)
            if v['pass_gate']=='1':options.append(v)
        best=min(options,key=lambda r:(float(r['noise']),float(r['clean']),int(r['fa'])+int(r['fr']),names.index(r['arm']))) if options else base
        selected[db]=best['arm']
    save(OUT/'selection.csv',rows)
    if set(selected.values())=={'release'}:
        dump(OUT/'frozen.json',dict(selected=selected,dll=None))
        return
    if 'triangle' in selected.values():raise RuntimeError('Native triangle parity required before freezing')
    names=set(selected.values())
    opts=dict(direction=bool(names&{'direction','quality'}),quality='quality' in names,
              repair=bool(names&{'repair','guard'}),guard='guard' in names)
    lib=build('combined',**opts)
    thresholds={};parity=[]
    for db in DB:
        jobs_for('combined',lib,db)
        result=evaluate('combined',lib,db)
        if selected[db]!='release':assert result['pass_gate']==1
        for m,s,d in orientations():
            expected=read_scores(selected[db],db,m,s,d,EVEN)
            actual=read_scores('combined',db,m,s,d,EVEN)
            assert expected==actual,(db,m,s,d)
            parity.append(dict(db=db,reference=selected[db],mode=m,seed=s,direction=d,matches=len(actual),mismatches=0))
        thresholds[db]={}
        for label,kwargs in [('package',{}),('fair',dict(zip(('matcher','matrix'),held_matcher(db))))]:
            comp=raw('release',LIBS['release'],db,'clean',0,'nn',**kwargs)
            thresholds[db][label]=eer((ij,v[0]) for ij,v in comp.items())[1]
    save(OUT/'combined-parity.csv',parity)
    info=json.loads((OUT/'combined-build.json').read_text())
    folder=FROZEN/info['dll'][:16];folder.mkdir(exist_ok=True,parents=True)
    for name in ('IndustryAlgorithm.dll','onnxruntime.dll'):
        p=folder/name
        if p.exists():assert sha(p)==sha(BUILD/name)
        else:shutil.copyfile(BUILD/name,p)
    lock=dict(selected=selected,thresholds=thresholds,**info,path=str((folder/'IndustryAlgorithm.dll').relative_to(ROOT)),
              selection_sha256=sha(OUT/'selection.csv'),native_parity_sha256=sha(OUT/'combined-parity.csv'))
    dump(OUT/'frozen.json',lock)
    print('FROZEN',selected,lock['dll'],flush=True)

def projected(arm,db,m,s):
    """Restrict the exact already extracted 80 frames to odd IDs for a second KISA score call."""
    p=WORK/'banks'/arm/f'{db}_{m}_{s}_{ALL}.bank'
    out=p.with_name(f'{db}_{m}_{s}_{ODD}.bank')
    data=p.read_bytes()
    out.write_bytes(b''.join(data[i*2056:(i+1)*2056] if ODD&(1<<(i//8)) else bytes(2056) for i in range(80)))
    dump(out.with_suffix('.json'),dict(source='odd IDs from same DLL direct bank',source_sha256=sha(p),sha256=sha(out)))

def final():
    lock=json.loads((OUT/'frozen.json').read_text())
    if not lock['dll']:return
    lib=ROOT/lock['path']
    assert sha(lib)==lock['dll'] and sha(lib.with_name('onnxruntime.dll'))==lock['runtime']
    assert lock['selection_sha256']==sha(OUT/'selection.csv') and lock['protocol']==sha(PROTOCOL)
    stage='frozen-'+lock['dll'][:16]
    folder=OUT/'final';folder.mkdir(exist_ok=True)
    jobs=[(db,m,s) for db in DB for m,s in cells(TEST)]
    def extract(job):
        db,m,s=job
        for arm,dll in ((stage,lib),('release',LIBS['release'])):
            collect_bank(arm,dll,db,m,s,ALL)
            projected(arm,db,m,s)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i,_ in enumerate(pool.map(extract,jobs),1):
            if i%12==0:print('final primary banks',i,'/',len(jobs),flush=True)
    for db in DB:
        for arm,dll in ((stage,lib),('release',LIBS['release'])):jobs_for(arm,dll,db,ROT,ODD)
    rows=[];shifts=[];archives=[]
    for db in DB:
        matcher,matrix=held_matcher(db)
        primary=[(m,s,'nn') for m,s in cells(TEST)]
        extra=[('g40',s,d) for s in TEST for d in ('probe','enroll')]+[(m,s,'probe') for m,s in ROT]
        path=folder/(db+'-pairs.csv.gz');lines=0
        with gzip.open(path,'wt',newline='') as f:
            w=csv.writer(f)
            w.writerow('db,split,coefficients,mode,seed,direction,angle,finger_a,shot_a,finger_b,shot_b,dist,final,fixed,dist_accept,final_accept,dist_texture,final_texture,dist_minutiae,final_minutiae'.split(','))
            for m,s,d in primary+extra:
                angles=int(m[3:]) if m.startswith('rot') else 0
                cohorts=[('held-5',ODD,'package'),('held-5',ODD,'fair')]
                if (m,s,d) in primary:cohorts.append(('all-10',ALL,'package'))
                subset=None
                for split,mask,coeff in cohorts:
                    kw=dict(matcher=matcher,matrix=matrix) if coeff=='fair' else {}
                    vs=[raw(a,b,db,m,s,d,mask,**kw) for a,b in [('release',LIBS['release']),(stage,lib)]]
                    if coeff=='package':
                        if split=='held-5':subset=vs
                        else:
                            assert all(all(v[k]==x for k,x in ss.items()) for v,ss in zip(vs,subset))
                    cut=lock['thresholds'][db][coeff]
                    if m=='rot0':
                        for (a,b),v in zip([('release',LIBS['release']),(stage,lib)],vs):
                            assert v==raw(a,b,db,'clean',0,'nn',mask,**kw)
                    meta=dict(db=db,split=split,coefficients=coeff,mode=m,seed=s,direction=d,angle=angles)
                    for label,v in zip(('dist','final'),vs):
                        rows.append(dict(**meta,arm=label,fixed_threshold=cut/1000,threshold_source='dist even clean, same coefficients',
                                         **counts([(i,j,x[0],cut) for (i,j),x in v.items()])))
                    for (i,j),(old,t,k) in vs[0].items():
                        new,nt,nk=vs[1][i,j];a,b=101+i//8,101+j//8
                        w.writerow([*meta.values(),a,1+i%8,b,1+j%8,old,new,cut,int(old>=cut),int(new>=cut),t,nt,k,nk]);lines+=1
                        diagnostic=(db==DB[1] and (a,b)==(101,110)) or (db==DB[0] and ((a,b)==(103,104) or a==b==105 and m=='mixed'))
                        if diagnostic and split=='all-10':
                            shifts.append(dict(**meta,finger_a=a,shot_a=1+i%8,finger_b=b,shot_b=1+j%8,
                                              threshold=cut,old=old,new=new,old_accept=int(old>=cut),new_accept=int(new>=cut)))
        archives.append(audit_gz(path,lines))
    save(folder/'cells.csv',rows);save(folder/'diagnostic-pairs.csv',shifts);save(folder/'archives.csv',archives)
    primary=[r for r in rows if r['direction']=='nn']
    assert sum(r['genuine']+r['impostor'] for r in primary if (r['arm'],r['split'],r['coefficients'])==('final','held-5','package'))==72540
    summary=[]
    for arm in ('dist','final'):
        for split,coeff in [('all-10','package'),('held-5','package'),('held-5','fair')]:
            out=[]
            for db in DB:
                cc=[r for r in primary if (r['db'],r['split'],r['coefficients'],r['arm'])==(db,split,coeff,arm)]
                assert len(cc)==31
                out.append(dict(db=db,split=split,coefficients=coeff,arm=arm,clean=cc[0]['eer_pct'],
                    noise=mean(mean(r['eer_pct'] for r in cc if r['mode']==m) for m in NOISE)))
            summary.extend(out+[dict(db='macro',split=split,coefficients=coeff,arm=arm,
                    clean=mean(r['clean'] for r in out),noise=mean(r['noise'] for r in out))])
    save(folder/'summary.csv',summary)
    print('final 93 cells direct; fair holdout and all-10 complete',flush=True)

if __name__=='__main__':
    import sys
    {'freeze':freeze,'final':final}[sys.argv[1]]()
