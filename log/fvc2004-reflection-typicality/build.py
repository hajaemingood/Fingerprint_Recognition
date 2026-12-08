"""Build from the frozen source of the current release, outside its build directories."""
import json
import shutil
from acquire import CFG, DIST, HISTORY, OUT, ROOT, sha
from goal_banks import run

WORK = ROOT/'build/fvc2004-reflection-typicality'
SOURCE = WORK/'source'
BUILD = WORK/'cmake'
PACKAGE = ROOT/'build/fvc2004-reflection-final'
DLL = PACKAGE/'IndustryAlgorithm.dll'
CM = ROOT/'build/dependencies/cmake/bin/cmake.exe'
VALIDATION = ROOT/'build/fvc2004-repair-crosscheck-study/source'

def prepare():
    original=json.loads((HISTORY/'frozen.json').read_text())
    assert sha(DIST)==CFG['baseline']==original['dll']
    name='src/api/kisa_api.cpp'
    assert sha(VALIDATION/name)==sha(HISTORY/'frozen-api.cpp')==original['api']
    base=json.loads((ROOT/'log/fvc-dist-study/frozen.json').read_text())
    for file,h in base['source_blobs'].items():
        if file.replace('\\','/')!=name:
            assert sha(VALIDATION/file)==h,file
    shutil.copytree(VALIDATION,SOURCE,dirs_exist_ok=True)
    api=(HISTORY/'frozen-api.cpp').read_bytes().replace(b'\r',b'').decode()
    old='int extract(int type,const unsigned char* image,'
    assert api.count(old)==1 and api.count('int __cdecl KISA_Compare(')==1
    api=api.replace(old,'int extractRelease(int type,const unsigned char* image,')
    api=api.replace('int __cdecl KISA_Compare(','static int __cdecl compareRelease(')
    (SOURCE/name).write_text('#include <algorithm>\n#include "reflection_offset.h"\n'+api+
        '\n'+(OUT/'reflection.inc').read_text(),encoding='utf-8')
    return original

def make(offset):
    (SOURCE/'src/api/reflection_offset.h').write_text(f'constexpr int reflectionOffset = {offset};\n')
    with (OUT/'build.log').open('a') as stream:
        run(CM,'--build',BUILD,'--target','IndustryAlgorithm','--parallel','4',stdout=stream,stderr=stream)
    return BUILD/'IndustryAlgorithm.dll'

def main():
    selected=json.loads((OUT/'decision.json').read_text())
    assert selected['selected']=='reflection' and selected['protocol']==sha(OUT/'protocol.json')
    original=prepare()
    (SOURCE/'src/api/reflection_offset.h').write_text(f"constexpr int reflectionOffset = {selected['offset']};\n")
    with (OUT/'build.log').open('w') as stream:
        run(CM,'-S',SOURCE,'-B',BUILD,'-G','MinGW Makefiles',
            *['-D'+k+'='+v for k,v in original['options'].items()],stdout=stream,stderr=stream)
    shared=make(selected['offset'])
    PACKAGE.mkdir(exist_ok=True)
    for p in (shared,BUILD/'onnxruntime.dll'):
        target=PACKAGE/p.name
        if not target.exists():
            shutil.copy2(p,target)
        assert sha(target)==sha(p)
    assert sha(DLL.with_name('onnxruntime.dll'))==original['runtime']
    record=dict(selected='reflection',offset=selected['offset'],fixed=selected['fixed'],dll=sha(DLL),
        runtime=original['runtime'],model=original['model'],coefficients=original['coefficients'],
        baseline=sha(DIST),protocol=selected['protocol'],decision_sha256=sha(OUT/'decision.json'),
        api_sha256=sha(SOURCE/'src/api/kisa_api.cpp'),patch_sha256=sha(OUT/'reflection.inc'),
        baseline_source=original['api'],source_commit=original['source_commit'],options=original['options'])
    (OUT/'build.json').write_text(json.dumps(record,indent=2))
    print('Built standalone candidate',DLL,record['dll'],flush=True)

if __name__=='__main__':
    main()
