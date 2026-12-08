"""Fresh extraction and KISA scoring for every original baseline and one strong-noise cell."""
import csv
import io
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

from goal_banks import ALL, DB, EXE, LIBS, OUT, ROOT, WORK, bankpath, input_rows, read, run, save, sha
from goal_verify import historical_metric


def measure(job):
    arm,db,mode,seed=job
    lib=LIBS[arm]
    manifest,images=input_rows(db,mode,seed)
    for image in images:
        assert sha(ROOT/image['path'])==image['tiff_sha256']
    directory=(ROOT/images[0]['path']).parent
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        bank=Path(tmp)/'direct.bank'
        run(EXE,'extract',lib,directory,ALL,0,bank,capture_output=True)
        digest=sha(bank)
        assert digest==sha(bankpath(arm,db,mode,seed,ALL))
        output=run(EXE,'score',bank,bank,'-',lib,capture_output=True).stdout
    actual={}
    for line in output.splitlines():
        i,j,_,_,_,score=line.split(b',')
        actual[int(i),int(j)]=int(score)
    with ZipFile(OUT/'native-pairs.zip') as z:
        source=z.read(f'{arm}/{db}/{mode}-{seed}-nn.csv')
    archived={}
    for r in csv.DictReader(io.StringIO(source.decode())):
        i,j=(8*(int(r['finger_'+side])-101)+int(r['shot_'+side])-1 for side in ('a','b'))
        archived[i,j]=int(r['kisa_milliscore'])
    assert actual==archived and len(actual)==3160
    original=next(r for r in read(OUT/'final-cells.csv') if (r['arm'],r['db'],r['mode'],r['seed'],r['orientation'],r['split'])
                  ==(arm,db,mode,str(seed),'nn','all-10'))
    stats=historical_metric()(actual,'full',round(1000*float(original['fixed_cutoff'])))
    assert all(abs(v-float(original[k]))<1e-9 for k,v in stats.items())
    return dict(arm=arm,db=db,mode=mode,seed=seed,fresh_images=80,genuine=280,impostor=2880,
                directly_matched_scores=len(actual),bank_sha256=digest,dll_sha256=sha(lib),
                runtime_sha256=sha(lib.with_name('onnxruntime.dll')),manifest_sha256=sha(manifest),**stats)


if __name__=='__main__':
    jobs=[(arm,db,'clean',0) for arm in ('release','current') for db in DB]
    jobs+=[(arm,DB[1],'g40',10501) for arm in ('release','current')]
    with ThreadPoolExecutor(max_workers=4) as pool:
        save('baseline-fresh-verification.csv',list(pool.map(measure,jobs)))
    print('Fresh baseline extraction and KISA scores verified for eight complete cells.')
