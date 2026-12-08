"""Rebuild the frozen package and extract representative held inputs again."""
import csv
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from dist_run import BUILD, DB, OUT, PROTOCOL, ROOT, WORK, native, read, save, sha
from goal_banks import EXE, input_rows, run


def verify():
    lock=json.loads((OUT/'frozen.json').read_text())
    for asset in read(OUT/'protected.csv'):
        assert sha(ROOT/asset['path'])==asset['sha256'],asset['path']
    if not lock['dll']:
        return
    for path,expected in lock['source_blobs'].items():
        assert sha(ROOT/path)==expected,path
    assert sha(PROTOCOL)==lock['protocol']
    frozen=ROOT/lock['path']
    assert sha(frozen)==lock['dll'] and sha(frozen.with_name('onnxruntime.dll'))==lock['runtime']
    cmake=ROOT/'build/dependencies/cmake/bin/cmake.exe'
    run(cmake,'-S',ROOT,'-B',BUILD,'-G','MinGW Makefiles',*['-D'+key+'='+v for key,v in lock['options'].items()])
    run(cmake,'--build',BUILD,'--target','IndustryAlgorithm','--parallel','4')
    rebuilt=BUILD/'IndustryAlgorithm.dll'
    assert sha(rebuilt)==lock['dll'] and sha(rebuilt.with_name('onnxruntime.dll'))==lock['runtime']
    records=[]
    ids=(101,103)
    mask=sum(1<<(finger-101) for finger in ids)
    with TemporaryDirectory(dir=WORK) as tmp:
        bank=Path(tmp)/'direct.bank'
        for db in DB:
            wanted={('clean',0):{},('g40',10501):{}}
            with gzip.open(OUT/'final'/(db+'-pairs.csv.gz'),'rt',newline='') as pairs:
                for row in csv.DictReader(pairs):
                    if (row['split'],row['coefficients'],row['direction'])!=('held-5','package','nn'):
                        continue
                    key=row['mode'],int(row['seed'])
                    a,b=int(row['finger_a']),int(row['finger_b'])
                    if key in wanted and a in ids and b in ids:
                        i,j=(a-101)*8+int(row['shot_a'])-1,(b-101)*8+int(row['shot_b'])-1
                        wanted[key][i,j]=int(row['final'])
            for (mode,seed),expected in wanted.items():
                _,images=input_rows(db,mode,seed)
                for image in images:
                    if int(image['finger']) in ids:assert sha(ROOT/image['path'])==image['tiff_sha256']
                run(EXE,'extract',rebuilt,(ROOT/images[0]['path']).parent,mask,0,bank,capture_output=True)
                result={ij:v[0] for ij,v in native(bank,bank,rebuilt,db).items()}
                assert len(expected)==120 and result==expected,(db,mode)
                records.append(dict(db=db,mode=mode,seed=seed,ids='101|103',pairs=len(result),
                                    differences=0,rebuilt_sha256=lock['dll'],bank_sha256=sha(bank)))
    save(OUT/'final/rebuilt-verification.csv',records)
    print('Verified frozen rebuild and all 720 freshly extracted pair scores.')
