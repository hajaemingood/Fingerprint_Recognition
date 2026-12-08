"""Prepare hash-identified evaluation inputs for the FVC held-finger experiment."""
import csv
import hashlib
import io
import json
import os
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
K=ROOT/'experiments/noisy-kisa'
OLD=K/'fvc-eer-goal'
OUT=ROOT/'log/fvc-held-tuning'
WORK=ROOT/'build/fvc-held-tools'
FINAL=ROOT/'build/fvc-held-final'
TRIAL=ROOT/'build/fvc-held-trial'
EXE=WORK/'goal_native.exe'
DB=('FVC2000_DB3_B','FVC2002_DB2_B','FVC2004_DB1_B')
NOISE=('g5','g20','g40','impulse','speckle','mixed')
CFG=json.loads((OLD/'protocol.json').read_text(encoding='utf-8-sig'))
DEV=tuple(CFG['development_noise_seeds'])
TEST=tuple(CFG['final_noise_seeds'])
EVEN=682
ODD=341
ALL=1023
LIBS={'release':ROOT/'dist/IndustryAlgorithm.dll','current':ROOT/'build/fvc-noise-candidate/IndustryAlgorithm.dll',
      'roi':ROOT/'build/fvc-goal-roi/IndustryAlgorithm.dll','final':FINAL/'IndustryAlgorithm.dll',
      **{a:OLD/a/'IndustryAlgorithm.dll' for a in ('less-center','weaker-direction','narrower-direction')}}
LIBS.update({a:WORK/'controls'/a/'IndustryAlgorithm.dll' for a in ('no-repair','combo')})
MODEL=ROOT/'models/release/deepprint_ft_ordinary_gate.onnx'
HEADER=ROOT/'models/release/fvc-benchmark-adapters.h'

def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def save(name,rows):
    p=OUT/name
    p.parent.mkdir(parents=True,exist_ok=True)
    rows=iter(rows)
    first=next(rows,None)
    if first is None:raise ValueError(f'Empty table {p}')
    tmp=p.with_suffix(p.suffix+'.tmp')
    with tmp.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,first);w.writeheader();w.writerow(first);w.writerows(rows)
    tmp.replace(p)

def run(*args,**kwargs):
    return subprocess.run(list(map(str,args)),cwd=ROOT,check=True,**kwargs)

def setup():
    WORK.mkdir(parents=True,exist_ok=True);OUT.mkdir(parents=True,exist_ok=True)
    files=['tools/noisy_kisa/goal_native.cpp','tools/fvc/tiff_image.cpp','tools/noise/image_transform.cpp',
           'tools/noise/gaussian_noise.cpp','src/matching/fingerprint_matcher.cpp']
    run('g++','-std=c++17','-O3','-Iinclude','-Isrc','-Itools/fvc','-Itools/noise','-Itools/evaluation',
        *files,'-lwindowscodecs','-lole32','-luuid','-o',EXE)
    assert sha(LIBS['release'])==CFG['deployment_sha256'] and sha(LIBS['current'])==CFG['previous_candidate_sha256']
    assets=[MODEL,HEADER,OLD/'protocol.json',K/'manifest.csv',*[K/f'manifest-{s}.csv' for s in (*DEV,*TEST,13513)]]
    for label,lib in LIBS.items():
        if label not in ('final','no-repair','combo'):assets.extend([lib,lib.with_name('onnxruntime.dll')])
    save('baseline-assets.csv',[dict(path=str(p.relative_to(ROOT)),sha256=sha(p)) for p in assets])

@lru_cache(None)
def input_rows(db,mode,seed):
    manifest=K/(f'manifest-{seed}.csv' if seed else 'manifest.csv')
    source='clean' if mode.startswith('rot') else ('g40' if mode=='g40rot10' else mode)
    rows=[r for r in read(manifest) if r['database']==db and r['condition']==source and int(r['base_seed'])==seed]
    assert len(rows)==80
    return manifest,rows

def bankpath(arm,db,mode,seed,mask):
    return WORK/'banks'/arm/f'{db}_{mode}_{seed}_{mask}.bank'

@lru_cache(None)
def hash_asset(path):return sha(path)

def convert(old,mask):
    stream=io.BytesIO(old.read_bytes());chunks=[]
    for i in range(80):
        assert struct.unpack('<II',stream.read(8))==(101+i//8,1+i%8)
        roles=[]
        for _ in range(2):
            n,_=struct.unpack('<id',stream.read(12))
            assert n==2056
            roles.append(stream.read(n))
        assert roles[0]==roles[1]
        chunks.append(roles[0] if mask&(1<<(i//8)) else bytes(2056))
    assert not stream.read()
    return b''.join(chunks)

def extract(job):
    arm,db,mode,seed,mask=job
    lib=LIBS[arm];p=bankpath(*job);p.parent.mkdir(exist_ok=True,parents=True)
    receipt=p.with_suffix('.json')
    manifest,rows=input_rows(db,mode,seed)
    key=[hash_asset(lib),hash_asset(lib.with_name('onnxruntime.dll')),hash_asset(manifest)]
    for r in rows:
        if mask & (1<<(int(r['finger'])-101)):assert hash_asset(ROOT/r['path'])==r['tiff_sha256']
    angle=int(mode[3:]) if mode.startswith('rot') else (10 if mode=='g40rot10' else 0)
    identity=dict(arm=arm,db=db,mode=mode,seed=seed,mask=mask,assets=key,helper=hash_asset(EXE))
    if receipt.exists() and p.exists():
        old=json.loads(receipt.read_text())
        if old['identity']==identity and sha(p)==old['sha256']:return
    source=None
    if arm!='final' and not mode.startswith('rot'):
        for f in (K/'cache').glob(f'*/{db}_{mode}_{seed}.bin.id'):
            if f.read_text().split()[:3]==key and f.with_suffix('').is_file():
                source=f.with_suffix('');break
    if source:
        data=convert(source,mask);p.write_bytes(data)
    else:
        directory=(ROOT/rows[0]['path']).parent
        tmp=p.with_suffix('.tmp')
        proc=run(EXE,'extract',lib,directory,mask,angle,tmp,capture_output=True)
        p.with_suffix('.pixels').write_bytes(proc.stdout)
        tmp.replace(p)
    receipt.write_text(json.dumps(dict(identity=identity,sha256=sha(p),source=str(source.relative_to(ROOT)) if source else 'direct KISA extraction')))
    print(arm,db,mode,seed,'cached-input' if source else 'direct',flush=True)

def batch(jobs):
    with ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(extract,dict.fromkeys(jobs)))

def full_banks(arm,rotations=False):
    batch([(arm,db,'clean',0,ALL) for db in DB]+[(arm,db,m,s,ALL) for s in TEST for db in DB for m in NOISE[:-1]])
    for db in DB:
        for s in TEST:
            parts={};ident={}
            for m in NOISE[:-1]:
                p=bankpath(arm,db,m,s,ALL)
                parts[m]=p.read_bytes()
                ident[m]=[r['tiff_sha256'] for r in input_rows(db,m,s)[1]]
            manifest,rows=input_rows(db,'mixed',s);data=[]
            for i,r in enumerate(rows):
                assert (int(r['finger']),int(r['shot']))==(101+i//8,1+i%8)
                m=NOISE[(i//8+i%8+s)%5]
                assert sha(ROOT/r['path'])==r['tiff_sha256']==ident[m][i]
                data.append(parts[m][i*2056:(i+1)*2056])
            p=bankpath(arm,db,'mixed',s,ALL);p.write_bytes(b''.join(data))
            p.with_suffix('.json').write_text(json.dumps(dict(source='same-DLL templates, verified TIFF SHA-256; mixed assignment from manifest',
                sha256=sha(p),dll_sha256=sha(LIBS[arm]),manifest_sha256=sha(manifest))))
    if rotations:
        batch([(arm,db,f'rot{d}',0,ODD) for db in DB for d in (-15,-10,-5,0,5,10,15)]+[(arm,db,'clean',0,ODD) for db in DB])

def development():
    jobs=[]
    for arm in ('current','release'):
        for degree in (-10,0,10):jobs.append((arm,DB[1],f'rot{degree}',0,EVEN))
    for db in DB:
        for arm in ('current','release'):
            for mode,seed in [('clean',0)]+[(f'rot{d}',0) for d in (-15,-10,-5,0,5,10,15)]:
                jobs.append((arm,db,mode,seed,EVEN))
        for seed in DEV:
            for mode in NOISE:jobs.append(('current',db,mode,seed,EVEN))
        for mode,seed in [('g40',13513),('mixed',13513)]:jobs.append(('current',db,mode,seed,EVEN))
    for arm in ('roi','less-center','release'):
        for mode,seed in [('clean',0)]+[(m,s) for m in ('impulse','mixed') for s in DEV]:
            jobs.append((arm,DB[2],mode,seed,EVEN))
    for arm in ('weaker-direction','narrower-direction'):
        for mode,seed in [('clean',0)]+[(m,s) for m in ('g40','mixed') for s in DEV]:
            jobs.append((arm,DB[1],mode,seed,EVEN))
    batch(jobs)

if __name__=='__main__':
    if sys.argv[1]=='prepare':setup();development()
    elif sys.argv[1]=='inputs':development()
    if sys.argv[1]=='baseline':
        for arm in ('release','current'):full_banks(arm)
