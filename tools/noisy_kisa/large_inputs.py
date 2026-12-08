"""Build and identify the auxiliary templates once for all 18 candidates."""
import csv
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
from time import perf_counter
from statistics import mean
import shutil

from goal_banks import DB, DEV, EVEN, NOISE, ROOT, batch, input_rows, read, run, save, sha
from goal_score import cells
from large_baselines import OUT

WORK=ROOT/'build/fvc-large-study'
EXE=WORK/'features.exe'
BANKS=WORK/'features'
PROTOCOL=OUT/'protocol.json'
CFG=json.loads(PROTOCOL.read_text())
FIT=[tuple(c) for c in CFG['fit_conditions']]
PRIMARY=cells(DEV)
ROT=[('rot-10',0),('rot10',0)]

def evaluations(db):
    rows=[(m,s,'nn') for m,s in PRIMARY]+[(m,s,'clean_noisy') for m,s in ROT]
    if db==DB[1]:
        rows.extend(('g40',s,d) for s in DEV for d in ('clean_noisy','noisy_clean'))
    return rows

def paths(db,m,s,orient='nn',mask=EVEN):
    return BANKS/f'{db}-{m}-{s}-{mask}-{orient}.csv'

def build():
    BANKS.mkdir(exist_ok=True,parents=True)
    run('g++','-std=c++17','-O3','-Wl,--no-insert-timestamp','-Iinclude','-Isrc','-Itools/fvc','-Itools/noise',
        'tools/noisy_kisa/large_features.cpp','tools/fvc/tiff_image.cpp','tools/noise/image_transform.cpp',
        'tools/noise/gaussian_noise.cpp','-lwindowscodecs','-lole32','-luuid','-o',EXE)

@lru_cache(None)
def bank(db,m,s,mask=EVEN):
    p=BANKS/f'{db}-{m}-{s}-{mask}.bin'
    receipt=p.with_suffix('.json')
    manifest,images=input_rows(db,m,s)
    images=[r for r in images if mask&(1<<(int(r['finger'])-101))]
    assert all(sha(ROOT/r['path'])==r['tiff_sha256'] for r in images)
    key=[sha(EXE),sha(manifest),mask,m,s,[r['tiff_sha256'] for r in images]]
    if receipt.exists() and p.exists():
        note=json.loads(receipt.read_text())
        if note['identity']==key and sha(p)==note['sha256']:return p
    t=perf_counter()
    tmp=p.with_suffix('.tmp')
    angle=int(m[3:]) if m.startswith('rot') else 0
    proc=run(EXE,'extract',(ROOT/images[0]['path']).parent,mask,angle,tmp,DB.index(db)+1,capture_output=True,text=True)
    timing=list(csv.reader(proc.stdout.splitlines()))
    assert len(timing)==len(images)
    size=int(timing[0][1])
    assert tmp.stat().st_size==size*len(timing)
    tmp.replace(p)
    receipt.write_text(json.dumps(dict(identity=key,sha256=sha(p),feature_bytes=size,images=len(images),
        extract_us=mean(float(r[2]) for r in timing),wall_seconds=perf_counter()-t)))
    return p

def feature_scores(db,m,s,orient,mask=EVEN):
    a=bank(db,'clean',0,mask) if orient=='clean_noisy' else bank(db,m,s,mask)
    b=bank(db,'clean',0,mask) if orient=='noisy_clean' else bank(db,m,s,mask)
    out=paths(db,m,s,orient,mask)
    receipt=out.with_suffix('.json')
    key=[sha(EXE),sha(a),sha(b),mask]
    if receipt.exists() and out.exists():
        note=json.loads(receipt.read_text())
        if note['identity']==key and sha(out)==note['sha256']:return
    t=perf_counter()
    p=run(EXE,'compare',a,b,mask,DB.index(db)+1,capture_output=True)
    elapsed=perf_counter()-t
    n=8*mask.bit_count()
    assert len(p.stdout.splitlines())==n*(n-1)//2
    header=b'i,j,ridge,patch,spread' if db==DB[2] else b'i,j,coherence'
    out.write_bytes(header+b'\n'+p.stdout.replace(b'\r\n',b'\n'))
    receipt.write_text(json.dumps(dict(identity=key,sha256=sha(out),pairs=n*(n-1)//2,wall_seconds=elapsed)))

def main():
    build()
    pilotfile=OUT/'pilot.json'
    pilot=[(DB[2],m,DEV[0],'nn') for m in NOISE]
    elapsed=perf_counter()
    free=shutil.disk_usage(WORK).free
    before={p:p.stat().st_size for p in BANKS.iterdir()}
    for job in pilot:feature_scores(*job)
    elapsed=perf_counter()-elapsed
    growth=sum(p.stat().st_size-before.get(p,0) for p in BANKS.iterdir())
    if not pilotfile.exists():
        pilotfile.write_text(json.dumps(dict(db=DB[2],seed=DEV[0],conditions=6,seconds=elapsed,
            peak_incremental_scratch_bytes=growth,free_before=free,free_after=shutil.disk_usage(WORK).free,
            projected_serial_feature_seconds_38_jobs=elapsed*38/6,projected_scratch_bytes=round(growth*38/6),
            method='sequential features only; bank tmp atomically renamed, retained outputs grow monotonically; excludes compiler, KISA extraction, scoring and reports'),indent=2))
    jobs=[(db,m,s,d) for db in DB[1:] for m,s,d in [*evaluations(db),*((m,s,'nn') for m,s in FIT)]]
    # Extract unique banks first so a one-sided and a two-sided cell cannot overwrite the same bank.
    unique=list(dict.fromkeys((db,m,s) for db,m,s,_ in jobs))
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda j:bank(*j),unique))
        list(pool.map(lambda j:feature_scores(*j),dict.fromkeys(jobs)))
    batch([('current',db,m,s,EVEN) for db,m,s in unique])
    rows=[]
    for db,m,s in unique:
        p=bank(db,m,s)
        note=json.loads(p.with_suffix('.json').read_text())
        rows.append(dict(db=db,mode=m,seed=s,path=str(p.relative_to(ROOT)),
                         **{k:note[k] for k in ('sha256','images','feature_bytes','extract_us','wall_seconds')}))
    save(OUT/'features.csv',rows)
    print('Feature banks and input receipts verified',len(rows),flush=True)

if __name__=='__main__': main()
