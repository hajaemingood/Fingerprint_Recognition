"""Native KISA development scores with fold-specific transforms on template payloads."""
import array
import ctypes as ct
import csv
import gzip
from collections import Counter, defaultdict
from functools import lru_cache
from statistics import mean

from projection_noise import *
from dist_screen import counts, eer, audit_gz
from goal_score import calibrated_path
from goal_banks import read

F = ct.c_float
D = ct.c_double
P = ct.c_void_p
FEATURE = F*512
MATRIX = F*16384
TOOLS = None
NATIVE = None
PACKAGE = 'deployed-package'
CONTROLS = ['release-identity','release-trained','pretrained-identity','pretrained-trained']


def initialise():
    global TOOLS,NATIVE
    run('g++','-std=c++17','-O3','-shared','-static','-I'+str(SOURCE/'src'),
        ROOT/'tools/noisy_kisa/projection_noise_math.cpp',SOURCE/'src/matching/fingerprint_matcher.cpp',
        '-o',WORK/'study-math.dll')
    TOOLS=ct.CDLL(str(WORK/'study-math.dll'))
    TOOLS.residual.argtypes=[P,P]
    TOOLS.branches.argtypes=[P,P,P]
    TOOLS.fit_drift.argtypes=[P,ct.c_int,P,P]
    NATIVE=ct.CDLL(str(DIST)).KISA_Compare
    NATIVE.argtypes=[P,P,P,P,P]


def train_drift(lookup,mask,label):
    db=DB[1]
    def payload(mode,seed):
        bank=lookup[db,'release',mode,seed].read_bytes()
        return [struct.unpack_from('<512f',bank,i*2056+8) for i in range(80) if mask&(1<<(i//8))]
    clean=payload('clean',0)
    differences=array.array('d')
    for m in NOISE:
        for x,y in zip(clean,payload(m,13513)):
            differences.extend(b-a for a,b in zip(x,y))
    data=(D*len(differences)).from_buffer(differences)
    mat=MATRIX()
    diag=(D*8)()
    assert TOOLS.fit_drift(data,len(differences)//512,mat,diag)==1
    for b in range(2):
        for r in range(4):
            for s in range(r+1):
                dot=sum(mat[b*4096+r*256+j]*mat[b*4096+s*256+j] for j in range(256))
                assert abs(dot-(s==r))<1e-5
    path=WORK/'training/drift'/label/'matrix.bin'
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_bytes(bytes(mat))
    return path,sum(diag[:4]),sum(diag[4:])


def train(lookup):
    records=[]
    for a,b in FOLDS:
        label=f'{a}-{b}'
        ids=[i for i in CFG['development'] if i not in (a,b)]
        mask=sum(1<<(i-101) for i in ids)
        for head in ['release','pretrained','drift']:
            tex=mins=''
            if head=='drift':path,tex,mins=train_drift(lookup,mask,label)
            else:path=train_head(head,lookup,mask,label)
            records.append(dict(hold_a=a,hold_b=b,train_ids='|'.join(map(str,ids)),train_seed=13513,
                method=head,matrix=str(path.relative_to(ROOT)),sha256=sha(path),
                texture_explained_fraction=tex,minutiae_explained_fraction=mins))
        print('trained',label,flush=True)
    save(OUT/'fold-training.csv',records)


@lru_cache(None)
def load_matrix(p):
    return MATRIX.from_buffer_copy(p.read_bytes())


@lru_cache(maxsize=56)
def prepared(path,transform,legacy,package):
    data=bytearray(path.read_bytes())
    frames={}
    for i in range(80):
        at=i*2056
        if not data[at]:continue
        assert data[at:at+5]==b'DPTM\x03'
        v=FEATURE.from_buffer(data,at+8)
        if transform:TOOLS.residual(v,load_matrix(transform))
        if legacy:
            data[at+4:at+6]=b'\x01\x00'
            # KISA v1 bounds each float. For any large adapted vector, align
            # scale with the template contract without changing branch cosine.
            for k in (0,256):
                largest=max(abs(j) for j in v[k:k+256])
                if largest>1.0:
                    for j in range(k,k+256):v[j]/=largest
        representation=FEATURE.from_buffer_copy(v)
        if package:TOOLS.residual(representation,load_matrix(package))
        frames[i]=((ct.c_ubyte*2056).from_buffer(data,at),representation)
    return frames


def scores(left,right,ids,db):
    result={}
    err=ct.c_int()
    msg=ct.create_string_buffer(256)
    score=D()
    parts=(D*2)()
    weight=.5 if db==DB[0] else .22
    for i,j in combinations(sorted(i for i in left if 101+i//8 in ids),2):
        l,x=left[i]
        r,y=right[j]
        assert NATIVE(l,r,ct.byref(score),ct.byref(err),msg)==1 and err.value==0,msg.value
        TOOLS.branches(x,y,parts)
        k=int(1000*score.value+.5)
        assert k==int(1000*(weight*parts[0]+(1-weight)*parts[1])+.5),(i,j,k,parts[:])
        result[i,j]=(k,parts[0],parts[1])
    return result


def lookup_banks():
    lookup={}
    for r in read(OUT/'banks.csv'):
        p=ROOT/r['path']
        assert sha(p)==r['sha256']
        lookup[r['db'],r['arm'],r['mode'],int(r['seed'])]=p
    return lookup


def evaluate(lookup):
    matrices={}
    for r in read(OUT/'fold-training.csv'):
        p=ROOT/r['matrix']
        assert sha(p)==r['sha256']
        matrices[r['method'],int(r['hold_a']),int(r['hold_b'])]=p
    detail=[];pooled=[];summaries=[];audits=[];shifts=[]
    for db in DB:
        arms=([PACKAGE]+CONTROLS if db==DB[2] else [PACKAGE,'drift'] if db==DB[1] else [PACKAGE])
        modes=[(m,s,'both') for m,s in PRIMARY]
        if db!=DB[0]:
            modes.extend(('g40',s,d) for s in DEV for d in ('enroll','probe'))
        package=calibrated_path(db,'package')
        def frames(head,m,s,d,mat,legacy,pack):
            x=lookup[db,head,'clean',0] if d=='probe' else lookup[db,head,m,s]
            y=lookup[db,head,'clean',0] if d=='enroll' else lookup[db,head,m,s]
            return prepared(x,mat,legacy,pack),prepared(y,mat,legacy,pack)
        clean=scores(*frames('release','clean',0,'both',None,False,package),CFG['development'],db)
        cuts={(a,b):eer((ij,v[0]) for ij,v in clean.items() if all(101+i//8 not in (a,b) for i in ij))[1] for a,b in FOLDS}
        archive=OUT/(db+'-pairs.csv.gz')
        total=0
        with gzip.open(archive,'wt',newline='') as f:
            w=csv.writer(f)
            w.writerow('arm,hold_a,hold_b,mode,seed,direction,angle,finger_a,shot_a,finger_b,shot_b,threshold,dist,score,dist_accept,accept,dist_texture,texture,dist_minutiae,minutiae'.split(','))
            for m,s,d in modes:
                ref=scores(*frames('release',m,s,d,None,False,package),CFG['development'],db)
                for arm in arms:
                    items=[];changes=Counter()
                    for (a,b),cut in cuts.items():
                        if arm==PACKAGE:v={ij:z for ij,z in ref.items() if all(101+i//8 in (a,b) for i in ij)}
                        else:
                            head='pretrained' if arm.startswith('pretrained') else 'release'
                            mat=matrices['drift',a,b] if arm=='drift' else matrices[head,a,b] if arm.endswith('trained') else None
                            is_head=arm in CONTROLS
                            v=scores(*frames(head,m,s,d,mat,is_head,None if is_head else package),[a,b],db)
                        assert len(v)==120
                        local=[]
                        for (i,j),(score,t,k) in v.items():
                            base,bt,bk=ref[i,j]
                            old,new=base>=cut,score>=cut
                            if old!=new:
                                error='fr' if i//8==j//8 else 'fa'
                                changes[('recovered_' if new==(i//8==j//8) else 'new_')+error]+=1
                            local.append((i,j,score,cut))
                            w.writerow([arm,a,b,m,s,d,0,101+i//8,i%8+1,101+j//8,j%8+1,cut,base,score,
                                        int(old),int(new),bt,t,bk,k])
                        total+=len(local);items.extend(local)
                        detail.append(dict(db=db,arm=arm,split='dev-held-two',hold_a=a,hold_b=b,mode=m,seed=s,direction=d,
                            angle=0,fixed_threshold=cut/1000,threshold_source='complementary 3 IDs, dist clean',**counts(local)))
                    pooled.append(dict(db=db,arm=arm,mode=m,seed=s,direction=d,**counts(items)))
                    shifts.append(dict(db=db,arm=arm,mode=m,seed=s,direction=d,
                        **{key:changes[key] for key in ('new_fa','recovered_fa','new_fr','recovered_fr')}))
        audits.append(audit_gz(archive,total))
        for arm in arms:
            rows=[r for r in pooled if r['db']==db and r['arm']==arm and r['direction']=='both']
            assert len(rows)==13
            summary=dict(db=db,arm=arm,clean=rows[0]['eer_pct'],noise=mean(r['eer_pct'] for r in rows[1:]),
                **{f'noise_{s}':mean(r['eer_pct'] for r in rows if r['seed']==s) for s in DEV},
                **{key:sum(r[key] for r in rows) for key in ('fa','fr')})
            if arm==PACKAGE:
                base=summary
                reasons=['reference']
                previous=read(ROOT/'log/fvc-view-tensor'/db/'release/summary.csv') if db!=DB[0] else []
                if previous:
                    assert all(abs(float(previous[0][k])-summary[k])<1e-10 for k in ('clean','noise','fa','fr'))
            else:
                reasons=[k for k in ('clean','noise_13217','noise_13219','fa','fr') if summary[k]>base[k]+1e-10]
                if all(summary[k]>=base[k]-1e-10 for k in ('clean','noise')):reasons.append('no_strict_gain')
            summaries.append(dict(**summary,passed=int(not reasons),reason='|'.join(reasons)))
        print('scored',db,flush=True)
    for name,rows in [('cells',detail),('pooled',pooled),('selection',summaries),('error-changes',shifts),('archives',audits)]:
        save(OUT/(name+'.csv'),rows)


if __name__=='__main__':
    initialise()
    lookup=lookup_banks()
    train(lookup)
    evaluate(lookup)
