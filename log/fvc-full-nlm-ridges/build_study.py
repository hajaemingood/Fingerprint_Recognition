"""Reconstruct the installed source/options in one dedicated compilation directory."""
import json
import shutil
import sys
from common import *

def build(arm):
    if arm not in ('off','A'):
        raise ValueError('Available KISA builds: off, A. B stopped at the ridge diagnostic gate.')
    baseline()
    blobs=json.loads((OUT.parent/'fvc-dist-study/frozen.json').read_text())['source_blobs']
    for rel,digest in blobs.items():
        p=ORIGINAL/rel
        assert sha(p)==(LOCK['api_sha256'] if p.name=='kisa_api.cpp' else digest),rel
    assert (ORIGINAL/'src/api/reflection_offset.h').read_text().strip()=='constexpr int reflectionOffset = 7;'
    shutil.copytree(ORIGINAL,SOURCE,dirs_exist_ok=True)
    generated=SOURCE/'src/feature/nlm.h'
    if arm=='off' and generated.exists():
        assert sha(generated)==sha(OUT/'nlm.h') and not (ORIGINAL/'src/feature/nlm.h').exists()
        generated.unlink()
    if 'A' in arm:
        p=SOURCE/'src/feature/directional_denoising.h'
        data=p.read_text()
        left=data.index('                    const double neighbors')
        right=data.index('#endif',left)+len('#endif')
        p.write_text('#include "nlm.h"\n'+data[:left]+
            '                    result[index] = studyNlm(filtered, width, height, x, y);'+data[right:])
        shutil.copy2(OUT/'nlm.h',p.with_name('nlm.h'))
    cmd=[CM,'-S',SOURCE,'-B',BINARY.parent,'-G','MinGW Makefiles',
         *['-D'+k+'='+v for k,v in LOCK['options'].items()]]
    with (OUT/f'build-{arm}.log').open('w') as log:
        run(*cmd,stdout=log,stderr=-2)
        run(CM,'--build',BINARY.parent,'--target','IndustryAlgorithm','--parallel','4',stdout=log,stderr=-2)
    receipt=dict(arm=arm,dll=sha(BINARY),runtime=sha(BINARY.with_name('onnxruntime.dll')),
                 protocol=sha(OUT/'protocol.json'),baseline=sha(LIVE),options=LOCK['options'],
                 sources={str(p.relative_to(SOURCE)):sha(p) for p in sorted(SOURCE.rglob('*')) if p.is_file()})
    assert receipt['runtime']==LOCK['runtime']
    if arm=='off':assert receipt['dll']==LOCK['dll']
    (OUT/f'build-{arm}.json').write_text(json.dumps(receipt,indent=2))
    (WORK/'active.json').write_text(json.dumps({'arm':arm,'dll':receipt['dll']}))
    print(arm,receipt['dll'],flush=True)

if __name__=='__main__':
    build(sys.argv[1])
