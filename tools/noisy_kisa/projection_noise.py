"""Prepare paired template banks and per-fold adapters for the projection/noise study."""
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from zipfile import ZipFile

import dist_run as banks
from goal_banks import DB, DEV, EVEN, EXE, HEADER, MODEL, NOISE, ROOT, input_rows, run, save, sha

OUT = ROOT/'log/fvc-projection-noise'
WORK = ROOT/'build/fvc-projection-noise'
BUILD = WORK/'dll-build'
SOURCE = WORK/'source'
HISTORY = ROOT/'log/fvc-dist-study'
DIST = ROOT/'dist/IndustryAlgorithm.dll'
LIB = BUILD/'IndustryAlgorithm.dll'
PROTO = OUT/'protocol.json'
CFG = json.loads(PROTO.read_text())
LOCK = json.loads((HISTORY/'frozen.json').read_text())
OLD = ROOT/'models/release/deepprint_texminu_512.onnx'
TRAINER = ROOT/'build/fvc-held-tools/trainer.exe'
FOLDS = list(combinations(CFG['development'],2))
PRIMARY = [('clean',0)]+[(m,s) for s in DEV for m in NOISE]
banks.WORK = WORK


def model():
    # The release recipe inserts the mask node before every projection. Locate
    # each complete deployed tensor by its packed bytes, checking uniqueness.
    assert sha(OLD)=='a2b34f4d8c588288fb4b6579ca35db18b988cea88b26372d7e60bef11f817ffb'
    weights = (MODEL.parent/'ft-ordinary-gate-projections.f32').read_bytes()
    assert sha(MODEL)==LOCK['model']
    target = bytearray(MODEL.read_bytes())
    start = 0
    with OLD.open('rb') as f:
        for offset,length in [(492805,1572864),(2065696,1024),(91734264,1048576),(92782885,1024)]:
            tensor = weights[start:start+length]
            at = target.find(tensor)
            assert at>=0 and target.find(tensor,at+1)<0
            f.seek(offset)
            target[at:at+length] = f.read(length)
            start += length
    assert start==len(weights)
    path = WORK/'pretrained-with-release-gate.onnx'
    path.write_bytes(target)
    return path


def build(arm,onnx):
    opts = dict(LOCK['options'], FINGERPRINT_DEEPPRINT_MODEL=onnx.as_posix())
    cmake = ROOT/'build/dependencies/cmake/bin/cmake.exe'
    with (OUT/(arm+'-build.log')).open('w') as f:
        run(cmake,'-S',SOURCE,'-B',BUILD,'-G','MinGW Makefiles',*['-D'+k+'='+v for k,v in opts.items()],stdout=f,stderr=f)
        run(cmake,'--build',BUILD,'--target','IndustryAlgorithm','--parallel','4',stdout=f,stderr=f)
    banks.dump(OUT/(arm+'-build.json'),dict(options=opts,dll=sha(LIB),runtime=sha(LIB.with_name('onnxruntime.dll')),
        model=sha(onnx),adapter=sha(HEADER),protocol=sha(PROTO),source_archive=sha(HISTORY/'build-sources.zip')))


def bank(arm,db,m,s):
    return WORK/'banks'/arm/f'{db}_{m}_{s}_{EVEN}.bank'


def baseline_bank(db,m,s):
    prior = ROOT/'build/fvc-dist-study/banks/combined'/bank('reference',db,m,s).name
    if not prior.is_file():
        return banks.collect_bank('reference',DIST,db,m,s,EVEN)
    note=json.loads(prior.with_suffix('.json').read_text())
    manifest,images=input_rows(db,m,s)
    selected=[r for r in images if int(r['finger']) in CFG['development']]
    hashes=[banks.digest(ROOT/r['path']) for r in selected]
    assert hashes==[r['tiff_sha256'] for r in selected]
    assert note['identity']==[[LOCK['dll'],LOCK['runtime'],banks.digest(manifest)],db,m,s,EVEN,banks.digest(EXE),hashes]
    assert sha(prior)==note['sha256']
    return prior


def prepare():
    assert sha(DIST)==LOCK['dll']==CFG['reference']
    assert sha(DIST.with_name('onnxruntime.dll'))==LOCK['runtime'] and sha(HEADER)==LOCK['coefficients']
    SOURCE.mkdir(parents=True,exist_ok=True)
    with ZipFile(HISTORY/'build-sources.zip') as z:
        for name,h in LOCK['source_blobs'].items():
            path=SOURCE/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(z.read(h))
            assert sha(path)==h
    for name in ['include','tools/fvc','tools/evaluation','tools/noise']:
        shutil.copytree(ROOT/name,SOURCE/name,dirs_exist_ok=True)
    for p in (ROOT/'src').rglob('*.in'):
        shutil.copy2(p,SOURCE/p.relative_to(ROOT))
    save(OUT/'assets.csv',[dict(path=str(p.relative_to(ROOT)),sha256=sha(p)) for p in
        (DIST,DIST.with_name('onnxruntime.dll'),MODEL,OLD,HEADER,TRAINER,EXE,PROTO,HISTORY/'frozen.json')])
    build('reference',MODEL)
    def parity(job):
        db,m,s=job
        a=banks.collect_bank('fresh-dist',DIST,db,m,s,EVEN,force=True)
        b=banks.collect_bank('fresh-build',LIB,db,m,s,EVEN,force=True)
        assert sha(a)==sha(b)==sha(baseline_bank(db,m,s))
        x=banks.native(a,a,DIST,db)
        assert x==banks.native(b,b,LIB,db) and len(x)==780
        return dict(db=db,mode=m,seed=s,pairs=len(x),score_differences=0,bank_sha256=sha(a))
    with ThreadPoolExecutor(3) as pool:
        save(OUT/'baseline-parity.csv',pool.map(parity,[(db,m,s) for db in DB for m,s in [('clean',0),('g40',DEV[0])]]))
    print('baseline parity done',flush=True)
    build('pretrained',model())
    def collect(job):
        db,arm,m,s=job
        p=baseline_bank(db,m,s) if arm=='release' else banks.collect_bank(arm,LIB,db,m,s,EVEN)
        return dict(db=db,arm=arm,mode=m,seed=s,path=str(p.relative_to(ROOT)),sha256=sha(p))
    jobs=[(db,'release',m,s) for db in DB for m,s in PRIMARY]
    jobs.extend((db,'release',m,13513) for db,modes in [(DB[1],NOISE),(DB[2],['g40','mixed'])] for m in modes)
    jobs.extend((DB[2],'pretrained',m,s) for m,s in PRIMARY+[('g40',13513),('mixed',13513)])
    with ThreadPoolExecutor(3) as pool:save(OUT/'banks.csv',pool.map(collect,jobs))
    print('banks ready',flush=True)


def train_head(head,lookup,mask,label):
    directory=WORK/'training'/head/label
    directory.mkdir(parents=True,exist_ok=True)
    for m,s,stem in [('clean',0,'0-clean'),('g40',13513,'13513-g40'),('mixed',13513,'13513-mixed')]:
        data=lookup[DB[2],head,m,s].read_bytes()
        chunks=[]
        for i in range(80):
            if mask&(1<<(i//8)):
                assert data[i*2056:i*2056+5]==b'DPTM\x03'
                chunks.append(data[i*2056+8:(i+1)*2056])
            else:chunks.append(bytes(2048))
        (directory/(stem+'.f32')).write_bytes(b''.join(chunks))
    env=os.environ.copy()
    env['PATH']=str(ROOT/'experiments/noisy-kisa/research')+os.pathsep+env['PATH']
    with (directory/'training.log').open('w') as log:
        run(TRAINER,'development-templates',MODEL,directory,directory,mask,20,'ordinary',env=env,stdout=log,stderr=log)
    header=(directory/'continued.h').read_text()
    coeff=[]
    for part in ('down','up'):
        block=re.search(r'sensorAdapter_'+part+r'\[2\]\[4096\]\s*=\s*(.*?);',header,re.S)[1]
        coeff.extend(float(v) for v in re.findall(r'([-+\d.eE]+)f',block))
    path=directory/'matrix.bin'
    path.write_bytes(struct.pack('<16384f',*coeff))
    return path


if __name__=='__main__':
    if sys.argv[1:] == ['prepare']:prepare()
