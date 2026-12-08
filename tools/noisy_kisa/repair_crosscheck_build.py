"""Build an isolated validation DLL from the content-addressed release source snapshot."""
import hashlib
import json
import shutil
from zipfile import ZipFile
from goal_banks import HEADER, MODEL, ROOT, run, sha

CODE=ROOT/'tools/noisy_kisa'
PREV=ROOT/'log/fvc2004-repair-crosscheck'
OUT=ROOT/'log/fvc2004-repair-crosscheck-validation'
WORK=ROOT/'build/fvc2004-repair-crosscheck-study'
FINAL=ROOT/'build/fvc2004-repair-crosscheck-final'
DLL=FINAL/'IndustryAlgorithm.dll'
REPAIR=ROOT/'build/fvc-noise-candidate/IndustryAlgorithm.dll'
HISTORY=ROOT/'log/fvc-dist-study'
LOCK=json.loads((HISTORY/'frozen.json').read_text())
# The baseline for this study is the archived release, even after a promotion.
DIST=ROOT/LOCK['path']
RULE=json.loads((PREV/'protocol.json').read_text())


def dump(path,data):
    path.write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    assert sha(DIST)==LOCK['dll']==RULE['deployment'] and sha(REPAIR)==RULE['repair']
    assert sha(MODEL)==LOCK['model'] and sha(HEADER)==LOCK['coefficients']
    assert sha(DIST.with_name('onnxruntime.dll'))==LOCK['runtime']
    src=WORK/'source'; build=WORK/'dll-build'
    for name in ('include','tools/fvc','tools/evaluation','tools/noise'):
        shutil.copytree(ROOT/name,src/name,dirs_exist_ok=True)
    with ZipFile(HISTORY/'build-sources.zip') as archive:
        for name,h in LOCK['source_blobs'].items():
            p=src/name;p.parent.mkdir(parents=True,exist_ok=True)
            data=archive.read(h)
            assert hashlib.sha256(data).hexdigest()==h
            p.write_bytes(data)
    for p in (ROOT/'src').rglob('*.in'):shutil.copy2(p,src/p.relative_to(ROOT))
    p=src/'src/api/kisa_api.cpp'
    # Some archived sources have CR-CR-LF sequences. Normalize only this generated translation unit.
    source=p.read_bytes().replace(b'\r',b'').decode()
    anchor='int extract(int iType,'
    assert source.count(anchor)==1 and source.count('int __cdecl KISA_Compare(')==1
    source=source.replace(anchor,'int extract(int,const unsigned char*,unsigned char*,int*,int*,char*);\nint extractBase(int iType,')
    source=source.replace('int __cdecl KISA_Compare(','static int __cdecl compareBase(')
    source='#include "feature/impulse_repair.h"\n#include "image_format.h"\n'+source+'\n'+(CODE/'repair_crosscheck_api.inc').read_text()
    p.write_text(source)
    cmake=ROOT/'build/dependencies/cmake/bin/cmake.exe'
    with (OUT/'build.log').open('w') as log:
        run(cmake,'-S',src,'-B',build,'-G','MinGW Makefiles',*['-D'+k+'='+v for k,v in LOCK['options'].items()],stdout=log,stderr=log)
        run(cmake,'--build',build,'--target','IndustryAlgorithm','--parallel','4',stdout=log,stderr=log)
    FINAL.mkdir(parents=True,exist_ok=True)
    for n in ('IndustryAlgorithm.dll','onnxruntime.dll'):
        target=FINAL/n
        if target.exists():
            if sha(target)!=sha(build/n):
                raise ValueError(f'Rebuild differs from preserved artifact: {target}')
        else:
            shutil.copy2(build/n,target)
    assert sha(FINAL/'onnxruntime.dll')==LOCK['runtime']
    shutil.copy2(p,OUT/'frozen-api.cpp')
    dump(OUT/'build.json',dict(path=str(DLL.relative_to(ROOT)),dll=sha(DLL),runtime=LOCK['runtime'],
        model=LOCK['model'],coefficients=LOCK['coefficients'],source_commit=LOCK['source_commit'],options=LOCK['options'],
        source_archive=sha(HISTORY/'build-sources.zip'),api=sha(p),rule=sha(PREV/'protocol.json'),
        baseline=sha(DIST),repair=sha(REPAIR)))
    print('Built',DLL,sha(DLL),flush=True)

if __name__=='__main__':main()
