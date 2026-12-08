import ctypes as ct
import math
from collections import defaultdict
from statistics import median
from common import *
from native import helper
from repair_crosscheck_validate import unpack
from goal_score import calibrated_path

def ranks(values):
    ix=sorted(range(len(values)),key=values.__getitem__)
    result=[0.]*len(ix);a=0
    while a<len(ix):
        b=a+1
        while b<len(ix) and values[ix[a]]==values[ix[b]]:b+=1
        for i in ix[a:b]:result[i]=(a+b-1)/2
        a=b
    return result

def rho(x,y):
    if len(x)<12:return None
    a=ranks(x);b=ranks(y);mid=(len(a)-1)/2
    norm=math.sqrt(sum((v-mid)**2 for v in a)*sum((v-mid)**2 for v in b))
    return sum((i-mid)*(j-mid) for i,j in zip(a,b))/norm if norm else None

def blocks(image):
    result=(ct.c_double*4800)()
    helper().blocks(image,result)
    return [tuple(result[i:i+4]) for i in range(0,len(result),4)]

def adapted(v,matrix):
    raw,alt=unpack(v,DB)
    def transform(frame):
        a=(ct.c_float*512).from_buffer_copy(bytes(frame)[8:])
        helper().residual(a,matrix)
        return a
    a=transform(raw)
    return a,(a if raw is alt else transform(alt))

def branch_pair(x,y):
    parts=(ct.c_double*2)()
    def compare(a,b):
        helper().branches(a,b,parts)
        return int(1000*(.22*parts[0]+.78*parts[1])+.5),parts[0],parts[1]
    raw=compare(x[0],y[0])
    if x[0] is x[1] and y[0] is y[1]:return raw
    full=compare(x[1],y[1])
    if full[0]<=raw[0]:return full
    if compare(x[1],y[0])[0]>raw[0] and compare(x[0],y[1])[0]>raw[0]:return full
    return raw

def evidence():
    bank=Frames('dev');native=matcher(LIVE).KISA_Compare
    matpath=calibrated_path(DB,'package')
    matrix=(ct.c_float*16384).from_buffer_copy(matpath.read_bytes())
    regions={};rawframes={};views={};dataset=defaultdict(dict);features=[];blockrefs=defaultdict(list)
    for m,s in [('clean',0),*[('speckle',s) for s in (TRAIN,*DEV)]]:
        imgs=inputs(m,s)
        if s!=TRAIN:frames,_=bank.load(DB,m,s)
        else:frames={}
        for i,r in imgs.items():
            path=ROOT/r['path'];assert sha(path)==r['tiff_sha256']
            im=decoded(path);measures=blocks(im[1])
            if s==TRAIN:frames[i]=wire(extract(extractor(LIVE),im,False)[0])
            if m=='clean':
                regions[i]=measures
                for fg,b,c,_ in measures:
                    if fg:blockrefs[i,int(b)].append(c)
            else:
                for band in range(3):
                    ix=[n for n,(fg,b,*_) in enumerate(regions[i]) if fg and b==band]
                    if len(ix)>=3:
                        a=mean(regions[i][n][2] for n in ix);b=mean(measures[n][2] for n in ix)
                        loss=(a-b)/max(1,a);dataset[s,band][i]=loss
                    else:a=b=loss=None
                    features.append(dict(seed=s,finger=finger(i),shot=i%8+1,brightness_bin=band,
                        foreground_blocks=len(ix),clean_contrast=a,speckle_contrast=b,relative_loss=loss))
        rawframes[s]=frames;views[s]={i:adapted(v,matrix) for i,v in frames.items()}
    save(OUT/'contrast-images.csv',features)
    pairrows=[];pairs={}
    for s in (0,TRAIN,*DEV):
        for i,j in combinations(sorted(views[s]),2):
            z=branch_pair(views[s][i],views[s][j])
            assert z[0]==compare_raw(native,rawframes[s][i],rawframes[s][j])
            pairs[s,i,j]=z
            if s:
                old=pairs[0,i,j]
                pairrows.append(dict(seed=s,finger_a=finger(i),shot_a=i%8+1,finger_b=finger(j),shot_b=j%8+1,
                    clean=old[0],speckle=z[0],clean_texture=old[1],speckle_texture=z[1],clean_minutiae=old[2],speckle_minutiae=z[2]))
    path=OUT/'speckle-branches.csv.gz'
    with gzip.open(path,'wt',newline='') as f:
        w=csv.DictWriter(f,pairrows[0]);w.writeheader();w.writerows(pairrows)
    save(OUT/'archives-b.csv',[audit_gz(path,len(pairrows))])
    tests=[];gates=[]
    def test(ids,s,band,branch,klass):
        loss={i:x for i,x in dataset[s,band].items() if finger(i) in ids}
        x=[];y=[]
        for i,j in combinations(sorted(loss),2):
            if (finger(i)==finger(j))!=(klass=='genuine'):continue
            delta=pairs[s,i,j][branch]-pairs[0,i,j][branch]
            x.append((loss[i]+loss[j])/2);y.append(-delta if klass=='genuine' else delta)
        return dict(nimages=len(loss),pairs=len(x),median_loss=median(loss.values()) if loss else None,rho=rho(x,y))
    for a,b in FOLDS:
        train=set(IDS)-{a,b};choices=[]
        for band in range(3):
            for branch in (1,2):
                for klass in ('genuine','impostor'):
                    result=test(train,TRAIN,band,branch,klass)
                    meta=dict(hold_a=a,hold_b=b,brightness_bin=band,branch=('texture','minutiae')[branch-1],pair_class=klass)
                    tests.append(dict(**meta,split='train',seed=TRAIN,**result))
                    if result['rho'] is not None and result['median_loss']>0 and result['rho']>=.20:
                        choices.append((result['rho'],meta,branch))
        if not choices:
            gates.append(dict(hold_a=a,hold_b=b,bin=None,branch=None,klass=None,reference=None,passed=0,why='no qualifying training hypothesis'));continue
        _,meta,branch=max(choices,key=lambda c:c[0]);band=meta['brightness_bin'];klass=meta['pair_class']
        passes=[]
        for s in DEV:
            result=test({a,b},s,band,branch,klass)
            passes.append(result['rho'] is not None and result['rho']>=.15 and result['median_loss']>0)
            tests.append(dict(**meta,split='held-dev',seed=s,**result))
        ref=median(v for (i,k),arr in blockrefs.items() if finger(i) in train and k==band for v in arr)
        gates.append(dict(hold_a=a,hold_b=b,bin=band,branch=meta['branch'],klass=klass,reference=ref,
            passed=int(all(passes)),why='both seeds' if all(passes) else 'held-dev replication failed'))
    save(OUT/'speckle-tests.csv',tests);save(OUT/'speckle-gate.csv',gates)
    print('B replicated folds',sum(r['passed'] for r in gates),'/ 10',flush=True)
    return gates

if __name__=='__main__':evidence()
