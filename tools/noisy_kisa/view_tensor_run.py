"""Run a separate study against the promoted b3528a95 package."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile
import json
import shutil
import sys
from time import perf_counter

import dist_run as banks
import dist_screen as screen
from goal_banks import DB, DEV, EVEN, EXE, HEADER, MODEL, ROOT, TEST, input_rows, read, run, save, sha

HISTORY=ROOT/'log/fvc-dist-study'
OUT=ROOT/'log/fvc-view-tensor'
WORK=ROOT/'build/fvc-view-tensor'
SOURCE=WORK/'source'
BUILD=WORK/'dll-build'
PRIOR_CACHE=ROOT/'build/fvc-dist-study'
DEPLOYED=ROOT/'dist/IndustryAlgorithm.dll'
PROTOCOL=OUT/'protocol.json'
LOCK=json.loads((HISTORY/'frozen.json').read_text())
CFG=json.loads(PROTOCOL.read_text())
CODE=ROOT/'tools/noisy_kisa/view_tensor'
LIB=BUILD/'IndustryAlgorithm.dll'
banks.WORK=screen.WORK=WORK
screen.OUT=OUT

def source_tree():
    SOURCE.mkdir(parents=True,exist_ok=True)
    with ZipFile(HISTORY/'build-sources.zip') as archive:
        for name,h in LOCK['source_blobs'].items():
            p=SOURCE/name
            p.parent.mkdir(parents=True,exist_ok=True)
            data=archive.read(h)
            if not p.exists() or p.read_bytes()!=data:p.write_bytes(data)
    for name in ['include','tools/fvc','tools/evaluation','tools/noise']:
        shutil.copytree(ROOT/name,SOURCE/name,dirs_exist_ok=True)
    for p in (ROOT/'src').rglob('*.in'):
        shutil.copy2(p,SOURCE/p.relative_to(ROOT))
    if (CODE/'overlay.py').exists():
        from view_tensor.overlay import apply
        apply(SOURCE,OUT/'source-changes.patch')
    for p in CODE.glob('*.h'):shutil.copy2(p,SOURCE/'src/feature'/p.name)

def build(arm,flags=''):
    options=dict(LOCK['options'],CMAKE_CXX_FLAGS=flags)
    cmake=ROOT/'build/dependencies/cmake/bin/cmake.exe'
    with (OUT/(arm+'-build.log')).open('w') as log:
        run(cmake,'-S',SOURCE,'-B',BUILD,'-G','MinGW Makefiles',*['-D'+k+'='+v for k,v in options.items()],stdout=log)
        run(cmake,'--build',BUILD,'--target','IndustryAlgorithm','--parallel','4',stdout=log)
    info=dict(dll=sha(LIB),runtime=sha(LIB.with_name('onnxruntime.dll')),options=options,protocol=sha(PROTOCOL),
              model=sha(MODEL),coefficients=sha(HEADER),source_commit=LOCK['source_commit'],
              base_sources=sha(HISTORY/'build-sources.zip'),changes={p.name:sha(p) for p in sorted(CODE.glob('*')) if p.is_file()})
    banks.dump(OUT/(arm+'-build.json'),info)
    return LIB

def protected():
    assets={ROOT/r['path']:r['sha256'] for r in read(HISTORY/'protected.csv')}
    assets[DEPLOYED]=LOCK['dll']
    assets[ROOT/LOCK['path']]=LOCK['dll']
    receipt=read(HISTORY/'deployment-verification.csv')[0]
    assets[ROOT/receipt['rollback_path']]=receipt['rollback_sha256']
    for p in (ROOT/receipt['rollback_path'],ROOT/LOCK['path']):
        assets[p.with_name('onnxruntime.dll')]=LOCK['runtime']
    assert CFG['reference_sha256']==LOCK['dll']==receipt['live_sha256']
    for p,h in assets.items():assert sha(p)==h,p
    for p in (PROTOCOL,EXE,HISTORY/'frozen.json',HISTORY/'README.md',HISTORY/'final/summary.csv',HISTORY/'final/cells.csv',HISTORY/'deployment-verification.csv'):
        assets[p]=sha(p)
    save(OUT/'assets.csv',[dict(path=str(p.relative_to(ROOT)),sha256=h) for p,h in assets.items()])

def path(arm,db,m,s,mask=EVEN):
    return WORK/'banks'/arm/f'{db}_{m}_{s}_{mask}.bank'

def reference_bank(db,m,s,mask=EVEN):
    dst=path('release',db,m,s,mask)
    old=PRIOR_CACHE/'banks'/('combined' if mask==EVEN else 'frozen-'+LOCK['dll'][:16])/dst.name
    if not old.exists():return banks.collect_bank('release',DEPLOYED,db,m,s,mask,force=True)
    note=json.loads(old.with_suffix('.json').read_text())
    manifest,images=input_rows(db,m,s)
    hashes=[banks.digest(ROOT/r['path']) for r in images if mask&(1<<(int(r['finger'])-101))]
    assert hashes==[r['tiff_sha256'] for r in images if mask&(1<<(int(r['finger'])-101))]
    assert note['identity']==[[LOCK['dll'],LOCK['runtime'],banks.digest(manifest)],db,m,s,mask,banks.digest(EXE),hashes]
    assert sha(old)==note['sha256']
    dst.parent.mkdir(exist_ok=True,parents=True)
    if not dst.exists() or sha(dst)!=note['sha256']:shutil.copyfile(old,dst)
    banks.dump(dst.with_suffix('.json'),dict(**{k:v for k,v in note.items() if k!='source'},source=str(old.relative_to(ROOT))))
    return dst

def baseline():
    protected();source_tree();build('off')
    def check(job):
        db,m,s=job
        a=banks.collect_bank('release',DEPLOYED,db,m,s,EVEN,force=True)
        b=banks.collect_bank('off',LIB,db,m,s,EVEN,force=True)
        assert a.read_bytes()==b.read_bytes()
        old=PRIOR_CACHE/'banks/combined'/a.name
        assert sha(a)==sha(old)
        x=banks.native(a,a,DEPLOYED,db);y=banks.native(b,b,LIB,db)
        assert x==y and len(x)==780
        return dict(db=db,mode=m,seed=s,mask=EVEN,pairs=len(x),mismatches=0,bank_sha256=sha(a))
    with ThreadPoolExecutor(max_workers=3) as pool:
        save(OUT/'off-parity.csv',pool.map(check,[(db,m,s) for db in DB for m,s in [('clean',0),('g40',DEV[0])]]))
    print('Control parity matched 4680 scores and all frame bytes',flush=True)

def main():
    cmd=sys.argv[1] if len(sys.argv)>1 else 'all'
    if cmd in ('all','baseline'):baseline()
    if cmd!='baseline':
        from view_tensor_stages import study
        study(cmd)

if __name__=='__main__':main()
