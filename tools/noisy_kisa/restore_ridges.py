"""Build a sensor-3-only experiment and verify unchanged extraction and matching."""
import csv
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

import dist_run as banks
from goal_banks import DB, DEV, EVEN, EXE, HEADER, MODEL, NOISE, ROOT, input_rows, read, run, save, sha
from projection_noise import DIST, HISTORY, LOCK, FOLDS, PRIMARY

OUT=ROOT/'log/fvc2004-restore-ridges'
WORK=ROOT/'build/fvc2004-restore-ridges'
SOURCE=WORK/'source'
BUILD=WORK/'dll-build'
LIB=BUILD/'IndustryAlgorithm.dll'
PROTOCOL=OUT/'protocol.json'
CFG=json.loads(PROTOCOL.read_text())
CODE=ROOT/'tools/noisy_kisa'
banks.WORK=WORK
TRAIN=[(m,13513) for m in NOISE]
SENSOR=DB[2]


def reference(db,m,s):
    name=f'{db}_{m}_{s}_{EVEN}.bank'
    prior=[ROOT/'build/fvc-dist-study/banks/combined'/name,ROOT/'build/fvc-projection-noise/banks/reference'/name]
    for p in prior:
        if not p.exists():continue
        note=json.loads(p.with_suffix('.json').read_text())
        manifest,rows=input_rows(db,m,s)
        selected=[r for r in rows if int(r['finger']) in CFG['development']]
        hashes=[banks.digest(ROOT/r['path']) for r in selected]
        assert len(hashes)==40 and hashes==[r['tiff_sha256'] for r in selected]
        key=[[LOCK['dll'],LOCK['runtime'],banks.digest(manifest)],db,m,s,EVEN,banks.digest(EXE),hashes]
        assert note['identity']==key and sha(p)==note['sha256']
        return p
    return banks.collect_bank('reference',DIST,db,m,s,EVEN)


def build():
    assert sha(DIST)==CFG['reference']==LOCK['dll']
    assert sha(MODEL)==LOCK['model'] and sha(HEADER)==LOCK['coefficients']
    assert sha(DIST.with_name('onnxruntime.dll'))==LOCK['runtime']
    SOURCE.mkdir(parents=True,exist_ok=True)
    with ZipFile(HISTORY/'build-sources.zip') as z:
        for name,h in LOCK['source_blobs'].items():
            p=SOURCE/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(z.read(h))
            assert sha(p)==h
    for name in ['include','tools/fvc','tools/evaluation','tools/noise']:
        shutil.copytree(ROOT/name,SOURCE/name,dirs_exist_ok=True)
    for p in (ROOT/'src').rglob('*.in'):shutil.copy2(p,SOURCE/p.relative_to(ROOT))
    p=SOURCE/'src/api/kisa_api.cpp'
    source=p.read_text()
    hook='void adaptSensorPair(int sensor, fingerprint::Features& gallery, fingerprint::Features& probe)'
    assert source.count(hook)==1
    source=source.replace(hook,'''static AdapterMatrix restoreDown{}, restoreUp{};
// Development harness sets one trained model for the entire fold before scoring.
extern "C" __declspec(dllexport) void StudyRestoreWeights(const float* matrix) {
    std::memcpy(restoreDown, matrix, sizeof restoreDown);
    std::memcpy(restoreUp, matrix+8192, sizeof restoreUp);
}
'''+hook)
    needle='    if (sensor == 2)\n'
    assert source.count(needle)==1
    p.write_text('#include <cstring>\n'+source.replace(needle,'    if (sensor == 3) apply(restoreDown, restoreUp);\n'+needle))
    cmake=ROOT/'build/dependencies/cmake/bin/cmake.exe'
    with (OUT/'build.log').open('w') as f:
        run(cmake,'-S',SOURCE,'-B',BUILD,'-G','MinGW Makefiles',*['-D'+k+'='+v for k,v in LOCK['options'].items()],stdout=f,stderr=f)
        run(cmake,'--build',BUILD,'--target','IndustryAlgorithm','--parallel','4',stdout=f,stderr=f)
    banks.dump(OUT/'build.json',dict(dll=sha(LIB),runtime=sha(LIB.with_name('onnxruntime.dll')),reference=sha(DIST),
        model=sha(MODEL),coefficients=sha(HEADER),source_patch_result=sha(p),options=LOCK['options'],protocol=sha(PROTOCOL),
        frozen_sources=sha(HISTORY/'build-sources.zip')))


def banks_and_regression():
    build()
    jobs=[(db,m,s) for db in DB for m,s in PRIMARY]+[(SENSOR,m,s) for m,s in TRAIN]
    def check(job):
        db,m,s=job
        a=reference(db,m,s)
        primary=(m,s) in PRIMARY
        b=banks.collect_bank('study',LIB,db,m,s,EVEN) if primary else None
        if b:
            assert a.read_bytes()==b.read_bytes()
            x=banks.native(a,a,DIST,db)
            y=banks.native(b,b,LIB,db)
            assert x==y and len(x)==780
        return dict(db=db,mode=m,seed=s,reference_bank=str(a.relative_to(ROOT)),bank_sha256=sha(a),
            study_bank=str(b.relative_to(ROOT)) if b else '',pairs=780 if b else 0,
            template_differences=0 if b else '',score_differences=0 if b else '')
    with ThreadPoolExecutor(3) as pool:save(OUT/'template-and-zero-parity.csv',pool.map(check,jobs))


if __name__=='__main__':banks_and_regression()
