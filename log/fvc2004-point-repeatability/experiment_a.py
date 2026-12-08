import math
from collections import Counter,defaultdict
from statistics import median, pstdev
from time import perf_counter
from common import *
from native import Capture,similarity
from mcc_evaluate import fused

def paired_labels(a,b):
    links=[]
    for i,(x,y,ang,typ,*_) in enumerate(a.rows):
        for j,(u,v,ori,kind,*_) in enumerate(b.rows):
            if kind!=typ:continue
            d=(x-u)**2+(y-v)**2
            da=abs(math.remainder(ang-ori,math.tau if typ==1 else math.pi))
            if d<=9 and da<=math.pi/6:links.append((d,da,i,j))
    left={};right={}
    for d,da,i,j in sorted(links):
        if i not in left and j not in right:left[i]=j;right[j]=i
    return left,right

def fit(samples):
    mu=[mean(v[k] for v,t in samples) for k in (4,5)]
    sd=[max(1e-6,pstdev(v[k] for v,t in samples)) for k in (4,5)]
    data=[((v[4]-mu[0])/sd[0],(v[5]-mu[1])/sd[1],t) for v,t in samples]
    w=[0.,0.,0.]
    for _ in range(200):
        g=[0.,0.,0.]
        for x,y,t in data:
            r=1/(1+math.exp(-(w[0]+w[1]*x+w[2]*y)))-t
            g[0]+=r;g[1]+=r*x;g[2]+=r*y
        w=[v-.25*(g[k]/len(data)+(.05*v if k else 0.)) for k,v in enumerate(w)]
    return mu,sd,w

def choices(cap,model):
    mu,sd,w=model;quality=[];rnd=[]
    logits=[w[0]+sum(w[k+1]*(v[k+4]-mu[k])/sd[k] for k in range(2)) for v in cap.rows]
    for typ in (1,2):
        ix=[i for i,r in enumerate(cap.rows) if r[3]==typ];n=math.ceil(.75*len(ix))
        quality+=sorted(ix,key=lambda i:(-logits[i],i))[:n]
        rnd+=sorted(ix,key=lambda i:(hashlib.sha256(f'41371|{cap.key}|{i}'.encode()).digest(),i))[:n]
    return set(quality),set(rnd),logits

ARMS=('dist','previous-mcc','quality-mcc','random-mcc')
def metrics(obs,col):
    result=counts([(i,j,vals[col],k) for i,j,k,vals in obs])
    shifts=Counter()
    for i,j,k,vals in obs:
        genuine=finger(i)==finger(j);old=vals[0]>=k;new=vals[col]>=k
        if old!=new:shifts[('recovered_' if new==genuine else 'new_')+('fr' if genuine else 'fa')]+=1
    return {**result,**{key:shifts[key] for key in ('new_fa','recovered_fa','new_fr','recovered_fr')}}

def run_a():
    base=archive_scores();cut=thresholds(base);bank=Frames('dev')
    prior=read(MCC/'training.csv')
    calibration={(int(r['hold_a']),int(r['hold_b'])):dict(midpoint=float(r['midpoint']),
        scale=float(r['scale']),enabled=r['enabled']=='True') for r in prior}
    for r in prior:
        fold=int(r['hold_a']),int(r['hold_b'])
        assert r['train_ids']=='|'.join(str(i) for i in IDS if i not in fold)
        assert int(r['seed'])==TRAIN and int(r['fixed_threshold'])==cut[fold]
    previous={}
    mpath=MCC/'development-pairs.csv.gz'
    assert sha(mpath)==read(MCC/'archives.csv')[0]['sha256']
    with gzip.open(mpath,'rt') as f:
        for r in csv.DictReader(f):
            key=(r['mode'],int(r['seed']),int(r['hold_a']),int(r['hold_b']),index(r,'a'),index(r,'b'))
            previous[key]=r
    locked={(r['arm'],r['mode'],int(r['seed'])):r for r in read(REVIEW/'review-development-cells.csv')}
    caps={};images={};compact={};extraction=[]
    for m,s in [*CELLS,('g5',TRAIN)]:
        images[m,s]={}
        for i,r in inputs(m,s).items():
            key=r['tiff_sha256']
            if key not in caps:
                t=perf_counter();caps[key]=Capture(r)
                extraction.append(dict(tiff_sha256=key,mode=m,seed=s,finger=finger(i),shot=i%8+1,
                    points=caps[key].n,extract_ms=(perf_counter()-t)*1000))
            images[m,s][i]=caps[key]
        if (m,s) in CELLS:
            frames,_=bank.load(DB,m,s);compact[m,s]={i for i,v in frames.items() if len(v)==2064}
    save(OUT/'point-extraction.csv',extraction)
    clean=images['clean',0]
    labels={(s,i):paired_labels(cap,images['g5',s][i]) for s in [TRAIN,*DEV] for i,cap in clean.items()}
    pointrows=[];models=[];foldrows=[];pooled=defaultdict(list);timing=defaultdict(list)
    archive=OUT/'development-pairs.csv.gz';n=0
    with gzip.open(archive,'wt',newline='') as f:
        wr=csv.writer(f);wr.writerow('db split direction hold_a hold_b mode seed finger_a shot_a finger_b shot_b fixed compact_pair dist previous_mcc quality_mcc random_mcc previous_local quality_local random_local previous_support quality_support random_support'.split())
        for fold,threshold in cut.items():
            train=[i for i in clean if finger(i) not in fold]
            test=[i for i in clean if finger(i) in fold]
            samples=[(v,int(j in lab)) for i in train for cap,lab in zip(
                (clean[i],images['g5',TRAIN][i]),labels[TRAIN,i]) for j,v in enumerate(cap.rows)]
            model=fit(samples);mu,sd,w=model
            models.append(dict(hold_a=fold[0],hold_b=fold[1],training_ids='|'.join(str(i) for i in IDS if i not in fold),
                training_seed=TRAIN,points=len(samples),mean_coherence=mu[0],mean_clarity=mu[1],
                sd_coherence=sd[0],sd_clarity=sd[1],intercept=w[0],w_coherence=w[1],w_clarity=w[2],
                midpoint=calibration[fold]['midpoint'],scale=calibration[fold]['scale'],cutoff=threshold))
            chosen={}
            def select(cap):
                if cap.key not in chosen:chosen[cap.key]=choices(cap,model)
                return chosen[cap.key]
            for s in [TRAIN,*DEV]:
                for i in train if s==TRAIN else test:
                    for role,(cap,lab) in enumerate(zip((clean[i],images['g5',s][i]),labels[s,i])):
                        high,rnd,logits=select(cap)
                        for j,v in enumerate(cap.rows):
                            pointrows.append((fold[0],fold[1],'train' if s==TRAIN else 'held-dev',s,finger(i),i%8+1,
                                'g5' if role else 'clean',j,int(v[3]),v[0],v[1],v[2],v[4],v[5],lab.get(j,-1),
                                int(j in lab),1/(1+math.exp(-logits[j])),int(j in high),int(j in rnd)))
            for m,s in CELLS:
                desc={}
                for i in test:
                    if i not in compact[m,s]:continue
                    cap=images[m,s][i];high,rnd,_=select(cap)
                    desc[i]=[cap.descriptor(ix) for ix in (range(cap.n),high,rnd)]
                obs=[]
                for i,j in combinations(sorted(test),2):
                    v=base[m,s,i,j];r=previous[m,s,*fold,i,j]
                    active=i in desc and j in desc
                    evidence=[];scores=[v]
                    for a in range(3):
                        if active:
                            t=perf_counter();value,num=similarity(desc[i][a],desc[j][a]);timing[ARMS[a+1]].append((perf_counter()-t)*1e6)
                        else:value,num=-1.,0
                        if a==0 and active:
                            assert abs(float(r['local'])-value)<1e-10 and int(r['mutual_support'])==num
                        evidence.append((value,num))
                        scores.append(fused(v,value,calibration[fold],3,3))
                    assert scores[1]==(int(r['mcc']) if active else v)
                    obs.append((i,j,threshold,scores))
                    wr.writerow([DB,'dev','both',*fold,m,s,finger(i),i%8+1,finger(j),j%8+1,threshold,int(active),
                        *scores,*[x[0] for x in evidence],*[x[1] for x in evidence]]);n+=1
                assert len(obs)==120
                pooled[m,s].extend(obs)
                for col,arm in enumerate(ARMS):
                    foldrows.append(dict(db=DB,split='dev',direction='both',arm=arm,hold_a=fold[0],hold_b=fold[1],
                        mode=m,seed=s,fixed_threshold=threshold/1000,**metrics(obs,col)))
    for cap in caps.values():cap.close()
    assert n==15600
    save(OUT/'training.csv',models);save(OUT/'fold-cells.csv',foldrows)
    p=OUT/'point-labels.csv.gz'
    with gzip.open(p,'wt',newline='') as f:
        wr=csv.writer(f);wr.writerow('hold_a hold_b split seed finger shot image point type x y angle coherence clarity opposite_point repeat predicted high random'.split());wr.writerows(pointrows)
    save(OUT/'archives-a.csv',[audit_gz(archive,n),audit_gz(p,len(pointrows))])
    rr=[]
    for s in DEV:
        held=[r for r in pointrows if r[2]=='held-dev' and r[3]==s]
        for k,arm in [(None,'all'),(17,'quality'),(18,'random')]:
            selected=[r for r in held if k is None or r[k]]
            rr.append(dict(seed=s,arm=arm,points=len(selected),repeated=sum(r[15] for r in selected),
                repeat_pct=100*mean(r[15] for r in selected)))
    save(OUT/'repeatability.csv',rr)
    rows=[]
    for (m,s),obs in pooled.items():
        for col,arm in enumerate(ARMS):
            val=metrics(obs,col)
            if col<2:
                stored=locked[('deployed','compact-mcc')[col],m,s]
                assert all(abs(float(stored[k])-v)<1e-10 for k,v in val.items() if k in stored)
            gs=sorted(x[3][col] for x in obs if finger(x[0])==finger(x[1]))
            im=sorted(x[3][col] for x in obs if finger(x[0])!=finger(x[1]))
            rows.append(dict(db=DB,mode=m,seed=s,split='dev-pooled',direction='both',arm=arm,
                fixed_threshold='per fold: thresholds.csv',genuine_mean=mean(gs),genuine_p05=gs[int(.05*(len(gs)-1))],
                impostor_p99=im[int(.99*(len(im)-1))],**val))
    save(OUT/'pooled-cells.csv',rows)
    summaries=[dict(arm=a,**summarise([r for r in rows if r['arm']==a])) for a in ARMS]
    save(OUT/'summary-a.csv',summaries)
    save(OUT/'timing-a.csv',[dict(arm=a,compact_pair_calls=len(v),local_match_median_us=median(v),
        local_match_p95_us=sorted(v)[math.ceil(.95*len(v))-1]) for a,v in timing.items()])
    print(summaries,flush=True)

if __name__=='__main__':run_a()
