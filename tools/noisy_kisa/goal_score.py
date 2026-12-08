"""Pairwise native/offline scores. Partition by fingerprint before fitting cutoffs."""
from goal_banks import *
import gzip
import math
import tempfile
from collections import Counter
from statistics import mean

def cells(seeds):
    return [('clean',0)]+[(m,s) for s in seeds for m in NOISE]

def calibrated_path(db,arm):
    return WORK/'coeff'/db/(arm+'.bin') if arm!='none' else '-'

@lru_cache(maxsize=128)
def pairs(arm,db,mode,seed,mask,orientation,adapter='none',native=''):
    pa=bankpath(arm,db,'clean' if orientation=='clean_noisy' else mode,0 if orientation=='clean_noisy' else seed,mask)
    pb=bankpath(arm,db,'clean' if orientation=='noisy_clean' else mode,0 if orientation=='noisy_clean' else seed,mask)
    matrix=calibrated_path(db,adapter)
    hashes=[sha(pa),sha(pb),sha(matrix) if matrix!='-' else '-',hash_asset(LIBS[native]) if native else '-',hash_asset(EXE)]
    cache=WORK/'pairs'/(hashlib.sha256(' '.join(hashes).encode()).hexdigest()+'.gz')
    cache.parent.mkdir(exist_ok=True)
    if not cache.exists():
        data=run(EXE,'score',pa,pb,matrix,LIBS[native] if native else '-',capture_output=True).stdout
        with tempfile.NamedTemporaryFile(dir=cache.parent,delete=False,suffix='.tmp') as f:
            f.write(gzip.compress(data,compresslevel=1))
            tmp=Path(f.name)
        try:
            os.link(tmp,cache)
        except FileExistsError:
            pass
        finally:
            tmp.unlink()
    rows=[]
    for line in gzip.decompress(cache.read_bytes()).splitlines():
        i,j,t,m,q,n=line.split(b',')
        rows.append((int(i),int(j),float(t),float(m),float(q),int(n)))
    expected=8*mask.bit_count()
    assert len(rows)==expected*(expected-1)//2
    return rows

def rule(db):
    return dict(center=.5 if db==DB[0] else .22,shift=0.,cutoff=0.)

def scored(rows,settings,native=False):
    items=[]
    for i,j,t,m,q,n in rows:
        w=max(0.,min(1.,settings['center']+(settings['shift'] if q>=settings['cutoff'] else -settings['shift'])))
        s=int(1000*(w*t+(1-w)*m)+.5)
        if native and n<0:raise ValueError('Missing KISA score')
        items.append((i,j,n if native else s,t,m))
    return items

def metrics(items,mask,fixed=None):
    own=Counter();other=Counter();gs=ms=0.
    for i,j,s,t,m in items:
        if not ((mask>> (i//8)) & (mask>>(j//8)) & 1):continue
        if i//8==j//8:
            own[s]+=1;gs+=t;ms+=m
        else:other[s]+=1
    g,n=sum(own.values()),sum(other.values())
    count=mask.bit_count()
    assert g==28*count and n==32*count*(count-1) and n>0
    best=(.5,1001);ap=an=0
    for v in sorted(own.keys()|other.keys(),reverse=True):
        ap+=other[v];an+=own[v]
        f=ap/n;r=(g-an)/g;cur=((f+r)/2,v)
        if f==r:best=cur;break
        if f>r:
            if cur[0]<best[0]:best=cur
            break
        best=cur
    if fixed is None:fixed=best[1]
    fa=sum(k for s,k in other.items() if s>=fixed);fr=sum(k for s,k in own.items() if s<fixed)
    return dict(eer_pct=100*best[0],eer_cutoff=best[1]/1000,fixed_cutoff=fixed/1000,genuine=g,impostor=n,
                fa=fa,fr=fr,far_pct=100*fa/n,frr_pct=100*fr/g,genuine_texture=gs/g,genuine_minutiae=ms/g,
                extract_failures=0,compare_failures=0)

def basecut(db):
    return round(metrics(scored(pairs('current',db,'clean',0,EVEN,'nn'),rule(db)),EVEN)['eer_cutoff']*1000)

def row(arm,db,mode,seed,orientation,split,stats):
    return dict(arm=arm,db=db,mode=mode,seed=seed,angle=int(mode[3:]) if mode.startswith('rot') else 0,
                orientation=orientation,split=split,**stats)

def means(rows):
    clean=[r['eer_pct'] for r in rows if r['mode']=='clean']
    noise=[r['eer_pct'] for r in rows if r['mode'] in NOISE]
    return mean(clean),mean(noise)

def orientations(mode):
    return ('nn',) if mode=='clean' else ('nn','clean_noisy','noisy_clean')

def variants():
    selections={db:'current' for db in DB}
    output=[];choices=[];changes=[]
    for db,arms,modes in ((DB[2],('current','roi','less-center','no-repair','combo'),('impulse','mixed')),
                          (DB[1],('current','weaker-direction','narrower-direction'),('g40','mixed'))):
        byarm={}
        for a in arms:
            byarm[a]=[]
            for m,s in [('clean',0)]+[(m,s) for s in DEV for m in modes]:
                for orient in orientations(m):
                    points=scored(pairs(a,db,m,s,EVEN,orient),rule(db))
                    st=metrics(points,EVEN,basecut(db));out=row(a,db,m,s,orient,'dev',st)
                    output.append(out)
                    if orient=='nn':byarm[a].append(out)
                    if a=='current':continue
                    base=scored(pairs('current',db,m,s,EVEN,orient),rule(db))
                    for (i,j,v,t,k),(_,_,old,ot,om) in zip(points,base):
                        cutoff=basecut_cached(db)
                        if (v>=cutoff)!=(old>=cutoff) or (db==DB[1] and i//8==j//8 and 101+i//8 in (106,110)):
                            changes.append(dict(arm=a,db=db,mode=m,seed=s,orientation=orient,finger_a=101+i//8,shot_a=1+i%8,
                                finger_b=101+j//8,shot_b=1+j%8,old=old,new=v,old_accept=int(old>=cutoff),new_accept=int(v>=cutoff),
                                old_texture=ot,texture=t,old_minutiae=om,minutiae=k))
        c0,n0=means(byarm['current'])
        for a,rs in byarm.items():
            c,n=means(rs)
            # One-variable screen; do not trade clean performance for a noise improvement.
            eligible=c<=c0 and n<=n0 and (c<c0 or n<n0)
            choices.append(dict(db=db,arm=a,clean=c,target_noise=n,eligible=eligible))
        eligible=[r for r in choices if r['db']==db and r['eligible']]
        if eligible:selections[db]=min(eligible,key=lambda r:(r['clean']+r['target_noise'],r['clean']))['arm']
    save('preprocessing.csv',output);save('preprocessing-selection.csv',choices)
    if changes:save('development-pair-errors.csv',changes)
    return selections

basecut_cached=lru_cache(None)(basecut)
