"""Cache both deployment templates per unique TIFF and record the two input-only residuals."""
import csv
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from goal_banks import HEADER, MODEL, ROOT, input_rows, read, run, save, sha

OUT=ROOT/'log/fvc2004-conditional-median'
WORK=ROOT/'build/fvc2004-conditional-median'
CODE=ROOT/'tools/noisy_kisa'
DIST=ROOT/'dist/IndustryAlgorithm.dll'
TRANSFER=ROOT/'log/fvc2004-eer-analysis'
PRIOR=ROOT/'log/fvc2004-capture-residual'
CFG=json.loads((OUT/'protocol.json').read_text())
DB=CFG['db']
IDS=CFG['development_ids']
SEEDS=CFG['development_seeds']
NOISE=CFG['noise']
TRAIN=CFG['training_seed']
PRIMARY=[('clean',0)]+[(m,s) for s in SEEDS for m in NOISE]
TRAINING=[('clean',0)]+[(m,TRAIN) for m in NOISE]
FIELDS='tiff_sha256,A,B,blocks,rows,columns,B_valid,median_ms,A_ms,B_ms,raw_extract_ms,median_extract_ms'.split(',')


def main():
    start=perf_counter()
    WORK.mkdir(exist_ok=True,parents=True)
    exe=WORK/'median-probe.exe'
    runtime=DIST.with_name('onnxruntime.dll')
    assets=[DIST,runtime,MODEL,HEADER,OUT/'protocol.json',CODE/'conditional_median.h',
            CODE/'conditional_median_probe.cpp',ROOT/'src/feature/median3.h',ROOT/'src/feature/deepprint_preprocessing.cpp',
            ROOT/'tools/fvc/tiff_image.cpp',TRANSFER/'development-filter-transfer.csv']
    assert sha(DIST)==CFG['baseline']
    old={r['path']:r['sha256'] for r in read(PRIOR/'assets.csv')}
    for p in assets[:4]: assert sha(p)==old[str(p.relative_to(ROOT))]
    run('g++','-std=c++17','-O3','-Wl,--no-insert-timestamp','-Iinclude','-Isrc','-Itools/fvc','-Itools/evaluation',
        CODE/'conditional_median_probe.cpp','tools/fvc/tiff_image.cpp','-lwindowscodecs','-lole32','-luuid','-o',exe)
    save(OUT/'assets.csv',[dict(path=str(p.relative_to(ROOT)),bytes=p.stat().st_size,sha256=sha(p)) for p in assets+[exe]])
    identity=hashlib.sha256(''.join(sha(p) for p in [DIST,runtime,MODEL,HEADER,exe]).encode()).hexdigest()
    cache=WORK/'templates'/identity
    cache.mkdir(parents=True,exist_ok=True)
    unique={}; inventory=[]
    for mode,seed in dict.fromkeys(PRIMARY+TRAINING):
        manifest,rows=input_rows(DB,mode,seed)
        manifest_hash=sha(manifest)
        selected=[r for r in rows if int(r['finger']) in IDS]
        assert len(selected)==40
        for r in selected:
            p=ROOT/r['path']; h=r['tiff_sha256']
            assert sha(p)==h
            unique[h]=p
            inventory.append(dict(db=DB,mode=mode,seed=seed,finger=r['finger'],shot=r['shot'],path=r['path'],
                                  tiff_sha256=h,manifest_sha256=manifest_hash))
    index=cache/'index.csv'
    existing={}
    for r in read(index) if index.exists() else []:
        f=cache/(r['tiff_sha256']+'.bin')
        if f.exists() and f.stat().st_size==4112 and sha(f)==r['template_sha256']:
            existing[r['tiff_sha256']]=r
    jobs=[(h,p) for h,p in unique.items() if h not in existing]
    def extract(chunk):
        if not chunk:return []
        with TemporaryDirectory(dir=WORK) as stage:
            proc=run(exe,DIST,stage,input=''.join(f'{h} {p}\n' for h,p in chunk),text=True,capture_output=True)
            records=list(csv.DictReader(io.StringIO(proc.stdout),fieldnames=FIELDS))
            assert [r['tiff_sha256'] for r in records]==[h for h,p in chunk]
            for r in records:
                h=r['tiff_sha256']; f=Path(stage)/(h+'.bin')
                assert f.stat().st_size==4112
                r['template_sha256']=sha(f);r['bank']=str((cache/f.name).relative_to(ROOT))
                f.replace(cache/f.name)
            return records
    with ThreadPoolExecutor(3) as pool:
        chunks=[jobs[i:i+32] for i in range(0,len(jobs),32)]
        for batch in pool.map(extract,chunks):
            existing.update((r['tiff_sha256'],r) for r in batch)
            save(index,existing.values())
            print('cached',len(existing),'/',len(unique),flush=True)
    save(OUT/'inputs.csv',[{**r,**existing[r['tiff_sha256']]} for r in inventory])
    print('inputs',len(inventory),'unique',len(unique),'elapsed',round(perf_counter()-start,2),flush=True)


if __name__=='__main__':
    main()
