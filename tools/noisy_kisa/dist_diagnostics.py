"""Image-level filter evidence and held-finger incremental discrimination of triangles."""
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import gzip
from itertools import combinations
import json
from math import sqrt,floor
from statistics import mean
import sys
import tempfile
from pathlib import Path

from dist_screen import (DB,DEV,EVEN,FINGERS,LIBS,MODES,OUT,PRIMARY,ROOT,WORK,audit_gz,cuts,dump,
                         evaluate,orientations,raw,read,reference,save,sha,trial,current_diagnostics)
from goal_banks import NOISE,input_rows,run

PROBE=WORK/'dist-probe.exe'
FIT=[('clean',0,'nn'),('g40',13513,'nn'),('mixed',13513,'nn')]
def compile_probe():
    run('g++','-std=c++17','-O3','-Wl,--no-insert-timestamp','-Iinclude','-Isrc','-Itools/fvc','-Itools/noise',
        'tools/noisy_kisa/dist_probe.cpp','tools/fvc/tiff_image.cpp','tools/noise/image_transform.cpp',
        'tools/noise/gaussian_noise.cpp','-lwindowscodecs','-lole32','-luuid','-o',PROBE)

def inspect(action,db,cell):
    m,s,d=cell
    root=OUT/db/'measurements'/action
    root.mkdir(parents=True,exist_ok=True)
    label=f'{m}-{s}-{d}'
    rot=int(m[3:]) if m.startswith('rot') else 0
    left=('clean',0) if action=='triangle' and d=='probe' and not rot else (m,s)
    right=('clean',0) if action=='triangle' and d=='enroll' else (m,s)
    inputs=[]
    for mode,seed in (left,right):
        manifest,images=input_rows(db,mode,seed)
        selected=[r for r in images if int(r['finger']) in FINGERS]
        assert len(selected)==40 and all(sha(ROOT/r['path'])==r['tiff_sha256'] for r in selected)
        inputs.append(((ROOT/selected[0]['path']).parent,sha(manifest),[r['tiff_sha256'] for r in selected]))
    identity=[sha(PROBE),m,s,d,*(r[1:] for r in inputs)]
    note=root/(label+'.json')
    if note.exists():
        prev=json.loads(note.read_text())
        if prev['inputs']==json.loads(json.dumps(identity)) and all(sha(root/r['path'])==r['sha256'] for r in prev['files']):return
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        files=[Path(tmp)/(label+'-'+kind+'.csv') for kind in ('shots','pairs','pixels')]
        run(PROBE,action,inputs[0][0],EVEN,rot,*files,*([inputs[1][0]] if left!=right else []))
        archives=[]
        for p in files:
            if action=='triangle' and not p.stem.endswith('pairs'):continue
            if action!='triangle' and p.stem.endswith('pairs'):continue
            if action=='direction' and p.stem.endswith('pixels'):continue
            dest=root/(p.name+'.gz')
            n=0
            with p.open('rb') as f,gzip.open(dest,'wb',compresslevel=4) as g:
                for line in f:g.write(line);n+=1
            archives.append(audit_gz(dest,n-1))
        dump(note,dict(inputs=identity,files=archives))

def read_probe(db,action,m,s,d,kind):
    path=OUT/db/'measurements'/action/f'{m}-{s}-{d}-{kind}.csv.gz'
    with gzip.open(path,'rt',newline='') as f:return list(csv.DictReader(f))

def filters(action,db):
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda c:inspect(action,db,c),[(m,s,'nn') for m,s in MODES]))
    shots=[]
    for m,s in MODES:
        for r in read_probe(db,action,m,s,'nn','shots'):
            i=int(r['i'])
            shots.append(dict(db=db,mode=m,seed=s,finger=101+i//8,shot=1+i%8,**r))
    save(OUT/db/(action+'-shots.csv'),shots)

def association(db,arm,action):
    folder=OUT/db/arm
    shots={(r['mode'],r['seed'],r['finger'],r['shot']):r for r in read(OUT/db/(action+'-shots.csv'))}
    groups=defaultdict(list)
    with gzip.open(folder/'pairs.csv.gz','rt') as f:
        for r in csv.DictReader(f):
            if r['direction']!='nn' or r['finger_a']==r['finger_b']:continue
            old,new=int(r['dist_accept']),int(r['accept'])
            label={(0,1):'new FA',(0,0):'both reject',(1,0):'recovered FA',(1,1):'both accept'}[old,new]
            pair=[shots[r['mode'],r['seed'],r['finger_'+x],r['shot_'+x]] for x in ('a','b')]
            if action=='repair':
                near=sum(int(p['near']) for p in pair);changed=sum(int(p['impulse']) for p in pair)
                value=near/changed if changed else None
            else:value=mean(float(p['coherence']) for p in pair)
            groups[r['mode'],r['seed'],label].append(value)
    save(folder/'error-location.csv',[dict(mode=m,seed=s,group=g,pairs=len(v),valid=sum(x is not None for x in v),
         measure='fraction of changed pixels near skeleton minutiae' if action=='repair' else 'mean filtered block coherence',
         average=mean(x for x in v if x is not None) if any(x is not None for x in v) else '')
         for (m,s,g),v in groups.items()])

def auc(data):
    data=sorted(data)
    neg=sum(not g for _,g in data);pos=len(data)-neg
    if not pos or not neg:return None
    seen=0;wins=0;idx=0
    while idx<len(data):
        stop=idx+1
        while stop<len(data) and data[stop][0]==data[idx][0]:stop+=1
        yes=sum(g for _,g in data[idx:stop]);no=stop-idx-yes
        wins+=yes*(seen+no/2);seen+=no;idx=stop
    return wins/(neg*pos)

def fit(groups,n):
    samples=[(x,1 if g else -1,1/(len(groups)*len(vals))) for (_,g),vals in groups.items() for x in vals]
    centers=[sum(x[j]*w for x,_,w in samples) for j in range(n)]
    sd=[max(1e-6,sqrt(sum(w*(x[j]-centers[j])**2 for x,_,w in samples))) for j in range(n)]
    matrix=[[float(i==j)*.1 for j in range(n)]+[0.] for i in range(n)]
    for x,y,w in samples:
        z=[(x[j]-centers[j])/sd[j] for j in range(n)]
        for i in range(n):
            for j in range(n):matrix[i][j]+=w*z[i]*z[j]
            matrix[i][-1]+=w*z[i]*y
    for i in range(n):
        divisor=matrix[i][i];matrix[i]=[v/divisor for v in matrix[i]]
        for j in range(n):
            if j!=i:
                k=matrix[j][i];matrix[j]=[u-k*v for u,v in zip(matrix[j],matrix[i])]
    return centers,sd,[r[-1] for r in matrix]

def pred(x,model):
    c,sd,w=model
    return sum((x[i]-c[i])*w[i]/sd[i] for i in range(len(w)))

def geometry():
    db=DB[2];reference(db);current_diagnostics(db)
    cases=list(dict.fromkeys([*orientations(),*FIT]))
    with ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(lambda c:inspect('triangle',db,c),cases))
    values={}
    for m,s,d in cases:
        rr=read_probe(db,'triangle',m,s,d,'pairs')
        values[m,s,d]={(int(r['i']),int(r['j'])):tuple(float(r[k]) for k in ('matches','spread','triangle'))
                       if r['triangle'] else None for r in rr}
        assert len(rr)==len(values[m,s,d])==780
    fixed=cuts(db);models={};rows=[];distributions=[];fits=[]
    for (a,b),cut in fixed.items():
        tr=set(FINGERS)-{a,b};groups=defaultdict(list)
        for cell in FIT:
            for (i,j),x in values[cell].items():
                if x and {101+i//8,101+j//8}<=tr:groups[cell,i//8==j//8].append(x)
        assert len(groups)==6
        reduced,full=fit(groups,2),fit(groups,3)
        models[a,b]=(reduced,full)
        fits.append(dict(hold_a=a,hold_b=b,training_ids='|'.join(map(str,sorted(tr))),reduced=json.dumps(reduced),full=json.dumps(full)))
        for m,s,d in orientations():
            base=raw('release',LIBS['release'],db,m,s,d)
            classes=defaultdict(list);tests=[[],[]]
            for (i,j),x in values[m,s,d].items():
                fa,fb=101+i//8,101+j//8
                if not {fa,fb}<={a,b}:continue
                score=base[i,j][0];near=abs(score-cut)<=35
                group=('genuine-near' if near else 'genuine-other') if fa==fb else (
                    'false-accept' if score>=cut else 'other-impostor')
                classes[group].append(x)
                if (fa,fb) in ((102,106),(104,108)):classes[f'{fa}-{fb}'].append(x)
                if x and (m!='clean' or near):
                    for vec,model in zip(tests,(reduced,full)):vec.append((pred(x,model),fa==fb))
            for g,xx in classes.items():
                usable=[v for v in xx if v]
                distributions.append(dict(hold_a=a,hold_b=b,mode=m,seed=s,direction=d,group=g,pairs=len(xx),valid=len(usable),
                    **{key:mean(x[k] for x in usable) if usable else '' for k,key in enumerate(('matches','spread','triangle'))}))
            lo,hi=[auc(v) for v in tests]
            rows.append(dict(hold_a=a,hold_b=b,mode=m,seed=s,direction=d,matched_pairs=len(tests[0]),
                             control_auc=lo,triangle_auc=hi))
    eligible={}
    for group in ('clean','noise'):
        subset=[r for r in rows if r['control_auc'] is not None and r['direction']=='nn' and
                (r['mode']=='clean' if group=='clean' else r['mode'] in NOISE)]
        eligible[group]=dict(fold_cells=len(subset),control=mean(r['control_auc'] for r in subset),
                             triangle=mean(r['triangle_auc'] for r in subset))
    passes=all(r['triangle']>r['control'] for r in eligible.values())
    dump(OUT/db/'triangle-decision.json',dict(results=eligible,passes=passes))
    for name,table in [('triangle-fit',fits),('triangle-distributions',distributions),('triangle-auc',rows)]:
        save(OUT/db/(name+'.csv'),table)
    if passes:
        def adjustment(a,b,m,s,d,i,j,base):
            x=values[m,s,d][i,j]
            if not x:return base
            small,big=models[a,b]
            # Both regressions have balanced zero-mean targets and training-centered predictors.
            delta=max(-1.,min(1.,pred(x,big)-pred(x,small)))
            return max(0,min(1000,floor(base+5*delta+.5)))
        evaluate('triangle',LIBS['release'],db,alternate=adjustment)
    print('triangle',eligible,passes,flush=True)

def repair():
    db=DB[2]
    filters('repair',db)
    trial('repair',db,repair=True)
    association(db,'repair','repair')
    trial('guard',db,repair=True,guard=True)
    association(db,'guard','repair')

if __name__=='__main__':
    compile_probe()
    if sys.argv[1]=='direction':
        filters('direction',DB[1])
    elif sys.argv[1]=='geometry':geometry()
    elif sys.argv[1]=='repair':repair()
