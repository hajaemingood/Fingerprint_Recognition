from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import gzip
import json
from math import sqrt,ceil
from statistics import mean,median
import struct
from time import perf_counter

from view_tensor_run import *
from dist_screen import counts,eer,orientations

PROBE=WORK/'view-tensor-probe.exe'
VECTOR=struct.Struct('<512f')
FRAMESIZE=2056

def compile_probe():
    run('g++','-std=c++17','-O3','-Wl,--no-insert-timestamp','-DFVC_NEXT_DIAGNOSTICS=1','-DFVC_NEXT_TENSOR=0',
        '-Iinclude','-I'+str(SOURCE/'src'),'-Itools/fvc','-Itools/noise','-Itools/evaluation',CODE/'probe.cpp',
        'tools/fvc/tiff_image.cpp','tools/noise/image_transform.cpp','tools/noise/gaussian_noise.cpp',
        '-lwindowscodecs','-lole32','-luuid','-o',PROBE)

def probe(task,lib,db,m,s,tag):
    folder=WORK/'probe'/tag
    folder.mkdir(exist_ok=True,parents=True)
    base=folder/f'{db}-{m}-{s}'
    manifest,images=input_rows(db,m,s)
    imgs=[r for r in images if int(r['finger'])%2==0]
    hashes=[banks.digest(ROOT/r['path']) for r in imgs]
    assert hashes==[r['tiff_sha256'] for r in imgs] and len(imgs)==40
    files=base.with_suffix('.bin'),base.with_suffix('.csv')
    identity=[task,banks.version_hash(lib),banks.digest(PROBE),sha(manifest),hashes]
    receipt=base.with_suffix('.json')
    if receipt.exists():
        prev=json.loads(receipt.read_text())
        if prev['key']==identity and prev['files']==[sha(p) for p in files]:return files
    run(PROBE,task,lib,(ROOT/imgs[0]['path']).parent,EVEN,int(m[3:]) if m.startswith('rot') else 0,*files,capture_output=True)
    banks.dump(receipt,dict(key=identity,files=[sha(p) for p in files]))
    return files

def extract_views():
    assert len(read(OUT/'off-parity.csv'))==6
    compile_probe();build('views','-DFVC_NEXT_VIEWS=1')
    db=DB[2]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for job,_ in zip(banks.MODES,pool.map(lambda c:probe('views',LIB,db,*c,'A'),banks.MODES)):
            print('A views',job,flush=True)

def norm(xs):return sqrt(sum(v*v for v in xs))

def pooled(vectors):
    out=[]
    for o in (0,256):
        vv=[v[o:o+256] for v in vectors];size=[norm(v) for v in vv]
        if min(size)>0:
            summed=[sum(v[i]/n for v,n in zip(vv,size)) for i in range(256)]
            length=norm(summed)
            if length>0:
                out.extend(x*(size[0]/length) for x in summed)
                continue
        out.extend(vv[0])
    return out

def reference(db):
    for m,s in banks.MODES:reference_bank(db,m,s)
    for m,s,d in orientations():
        name=f'{db}-{m}-{s}-{d}-{EVEN}.csv.gz'
        src=PRIOR_CACHE/'scores/combined'/name
        a=path('release',db,'clean',0) if d=='probe' else path('release',db,m,s)
        b=path('release',db,'clean',0) if d=='enroll' else path('release',db,m,s)
        key=[sha(a),sha(b),LOCK['dll'],'package']
        assert json.loads(src.with_suffix('.json').read_text())==[key,sha(src)]
        dst=WORK/'scores/release'/name
        dst.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(src,dst);shutil.copyfile(src.with_suffix('.json'),dst.with_suffix('.json'))
    screen.evaluate('release',DEPLOYED,db)

def save_bank(arm,db,m,s,data):
    dest=path(arm,db,m,s)
    dest.parent.mkdir(exist_ok=True,parents=True);dest.write_bytes(data)

def offline_a():
    db=DB[2];reference(db)
    shots=[];zero=[]
    for m,s in banks.MODES:
        ref=path('release',db,m,s).read_bytes()
        p=WORK/'probe/A'/f'{db}-{m}-{s}'
        rawdata=p.with_suffix('.bin').read_bytes()
        assert len(rawdata)==40*3*VECTOR.size
        arms=['A','center-normalized']+(['left','right'] if m=='clean' else [])
        out={a:bytearray(ref) for a in arms}
        for k,r in enumerate(read(p.with_suffix('.csv'))):
            i=int(r['i']);offset=i*FRAMESIZE+8
            v=[VECTOR.unpack_from(rawdata,(3*k+j)*VECTOR.size) for j in range(3)]
            assert VECTOR.pack(*v[0])==ref[offset:offset+VECTOR.size],(m,s,i)
            options=dict(A=pooled(v),**{'center-normalized':pooled(v[:1])},left=v[1],right=v[2])
            for a,buf in out.items():VECTOR.pack_into(buf,offset,*options[a])
            row=dict(mode=m,seed=s,finger=101+i//8,shot=i%8+1,**r)
            cs=[]
            for o,name in ((0,'texture'),(256,'minutiae')):
                v0=v[0][o:o+256];row[name+'_center_norm']=norm(v0)
                for side,w in zip(('left','right'),v[1:]):
                    z=w[o:o+256];value=sum(x*y for x,y in zip(v0,z))/(norm(v0)*norm(z))
                    row[side+'_'+name]=value;cs.append(value)
            row['mean_cosine_loss']=1-mean(cs);shots.append(row)
        for a,buf in out.items():save_bank(a,db,m,s,buf)
        zero.append(dict(mode=m,seed=s,center_matches=40,center_differences=0,
                         normalization_changes=sum(ref[o:o+FRAMESIZE]!=out['center-normalized'][o:o+FRAMESIZE] for o in range(0,len(ref),FRAMESIZE))))
    save(OUT/'A-center-parity.csv',zero)
    save(OUT/'A-view-stability.csv',shots)
    for arm in ('center-normalized','A'):screen.evaluate(arm,DEPLOYED,db)
    clean=[r for r in shots if r['mode']=='clean']
    high={int(r['i']) for r in sorted(clean,key=lambda r:(-r['mean_cosine_loss'],int(r['i'])))[:10]}
    scores={arm:screen.raw(arm,DEPLOYED,db,'clean',0,'nn') for arm in ('release','left','right','center-normalized','A')}
    cutoff=eer((ij,v[0]) for ij,v in scores['release'].items())[1]
    pairs=[]
    for (i,j),v in scores['release'].items():
        genuine=i//8==j//8
        pairs.append(dict(finger_a=101+i//8,shot_a=i%8+1,finger_b=101+j//8,shot_b=j%8+1,genuine=int(genuine),
                          high_a=int(i in high),high_b=int(j in high),threshold=cutoff,base_fr=int(genuine and v[0]<cutoff),
                          **{a:x[i,j][0] for a,x in scores.items()}))
    save(OUT/'A-clean-pair-sensitivity.csv',pairs)
    diagnostic=[]
    for r in clean:
        i=int(r['i']);group=[p for p in pairs if (101+i//8,i%8+1) in [(p['finger_a'],p['shot_a']),(p['finger_b'],p['shot_b'])]]
        diagnostic.append(dict(**r,top_quartile=int(i in high),baseline_fr_involving_shot=sum(p['base_fr'] for p in group),
            mean_abs_genuine_delta=mean(abs(p[a]-p['release']) for p in group if p['genuine'] for a in ('left','right')),
            mean_abs_impostor_delta=mean(abs(p[a]-p['release']) for p in group if not p['genuine'] for a in ('left','right'))))
    save(OUT/'A-clean-shot-errors.csv',diagnostic)

def study(cmd):
    if cmd=='views':extract_views();return
    if cmd=='A':offline_a();return
    if cmd=='all':extract_views();offline_a()
    from view_tensor_finish import finish
    if cmd=='after-views':
        offline_a()
        finish('all')
        return
    finish(cmd)
