"""Isolate the study build and establish pixel-to-score parity before scoring candidates."""
import ctypes as ct
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from zipfile import ZipFile

from goal_banks import DB,EVEN,ROOT,read,save,sha,run
from noise_gate_build import CODE,DIST,HEADER,HISTORY,LOCK,MODEL,banks,replace_once
from noise_gate_screen import compare_raw,matcher,payload
from projection_noise_evaluate import load_matrix

OUT=ROOT/'log/fvc2004-capture-residual'
WORK=ROOT/'build/fvc2004-capture-residual'
BUILD=WORK/'dll-build'
SOURCE=WORK/'source'
LIB=BUILD/'IndustryAlgorithm.dll'
FINAL=ROOT/'build/fvc2004-capture-residual-final'/LIB.name
LAST=ROOT/'log/fvc2004-branch-corroboration'
TONE=ROOT/'log/fvc2004-gaussian-speckle'
GATE=ROOT/'log/fvc2004-noise-gate'
PREVIOUS=ROOT/'build/fvc2004-branch-corroboration-final'/LIB.name
SENSOR=DB[2]
API='src/api/kisa_api.cpp'
CFG=json.loads((OUT/'protocol.json').read_text())
MODES={'dist':0,'full':1,'half':2,'pair':3}


def data(p):return json.loads(p.read_text())


def write_assets():
    assert sha(DIST)==CFG['dist']==LOCK['dll'] and sha(PREVIOUS)==CFG['previous']==data(LAST/'frozen.json')['dll']
    assert sha(MODEL)==LOCK['model'] and sha(HEADER)==LOCK['coefficients']
    assert sha(DIST.with_name('onnxruntime.dll'))==sha(PREVIOUS.with_name('onnxruntime.dll'))==LOCK['runtime']
    paths=[DIST,DIST.with_name('onnxruntime.dll'),PREVIOUS,PREVIOUS.with_name('onnxruntime.dll'),MODEL,HEADER,
           GATE/'final-restore.bin',HISTORY/'build-sources.zip',LAST/'source-overlay.zip',OUT/'protocol.json']
    save(OUT/'assets.csv',[dict(path=str(p.relative_to(ROOT)),bytes=p.stat().st_size,sha256=sha(p)) for p in paths])


def header(matrix):
    from struct import unpack
    values=unpack('<16384f',matrix.read_bytes())
    lines=[]
    for offset,name in ((0,'gateDown'),(8192,'gateUp')):
        branches=[','.join(v.hex()+'f' for v in values[start:start+4096]) for start in (offset,offset+4096)]
        lines.append('static constexpr AdapterMatrix '+name+'={{'+branches[0]+'},{'+branches[1]+'}};')
    return '\n'.join(lines)+'\n'


def build(stage,arm=None,cut=None,matrix=None):
    write_assets()
    parent=ROOT/'build/fvc2004-branch-corroboration/source'
    shutil.copytree(parent,SOURCE,dirs_exist_ok=True)
    p=SOURCE/API
    with ZipFile(HISTORY/'build-sources.zip') as archive:
        for name,h in LOCK['source_blobs'].items():
            target=SOURCE/name
            if target==p:target.write_bytes(archive.read(h))
            assert sha(target)==h
    if stage!='off':
        with ZipFile(LAST/'source-overlay.zip') as overlay:
            for name in (API,'src/api/noise_gate_quality.h'): (SOURCE/name).write_bytes(overlay.read(name))
        assert sha(p)==data(LAST/'frozen-build.json')['api']
        src=p.read_text()
        old='#include "gate_weights.h"\nconstexpr int encodeThreshold=gateThreshold;\nconstexpr int corroboration=2, restoreThreshold=32;'
        if stage=='development':
            config='''static AdapterMatrix gateDown{},gateUp{};
constexpr int encodeThreshold=1;
static int studyArm=0, restoreThreshold=256;
extern "C" __declspec(dllexport) void StudyCapture(const float* m,int arm,int cut) {
    std::memcpy(gateDown,m,sizeof gateDown);
    std::memcpy(gateUp,m+8192,sizeof gateUp);
    studyArm=arm; restoreThreshold=cut;
}'''
        else:
            assert stage=='frozen' and arm in ('half','pair')
            (p.parent/'study_weights.h').write_text(header(matrix))
            config='#include "study_weights.h"\n'+f'constexpr int studyArm={MODES[arm]},restoreThreshold={cut},encodeThreshold={25 if arm=="half" else 256};'
        src=replace_once(src,old,config+'''
void restoreCapture(fingerprint::Features& x) {
    if(studyArm!=2) { adapt(x,gateDown,gateUp); return; }
    const auto before=x;
    adapt(x,gateDown,gateUp);
    for(size_t i=0;i<x.size();++i) x[i]=before[i]+0.5f*(x[i]-before[i]);
}''')
        src=replace_once(src,'corroboration!=0 &&','(studyArm==1 || studyArm==2) &&')
        src=replace_once(src,'if (galleryQ>=restoreThreshold) adapt(enrolled,gateDown,gateUp);','if (galleryQ>=restoreThreshold) restoreCapture(enrolled);')
        src=replace_once(src,'if (probeQ>=restoreThreshold) adapt(probe,gateDown,gateUp);','if (probeQ>=restoreThreshold) restoreCapture(probe);')
        src=replace_once(src,'corroboration==2 && restored.texture<=original.texture','restored.texture<=original.texture')
        start=src.index('        if (corroboration==3)');end=src.index('        *score=',start)
        src=src[:start]+src[end:]
        needle='        adaptSensorPair(gallerySensor, enrolled, probe);'
        src=replace_once(src,needle,needle+'''
    if(studyArm==3 && gallerySensor==3 && probeSensor==3) {
        adapt(enrolled,gateDown,gateUp);
        adapt(probe,gateDown,gateUp);
    }''')
        p.write_text(src)
    cmake=ROOT/'build/dependencies/cmake/bin/cmake.exe'
    with (OUT/(stage+'-build.log')).open('w') as log:
        run(cmake,'-S',SOURCE,'-B',BUILD,'-G','MinGW Makefiles',*['-D'+k+'='+v for k,v in LOCK['options'].items()],stdout=log,stderr=log)
        run(cmake,'--build',BUILD,'--target','IndustryAlgorithm','--parallel','4',stdout=log,stderr=log)
    with ZipFile(OUT/(stage+'-source.zip'),'w',compression=8) as z:
        z.write(p,API)
        if stage!='off':z.write(p.parent/'noise_gate_quality.h','src/api/noise_gate_quality.h')
        if stage=='frozen':z.write(p.parent/'study_weights.h','src/api/study_weights.h')
    banks.dump(OUT/(stage+'-build.json'),dict(dll=sha(LIB),runtime=sha(LIB.with_name('onnxruntime.dll')),
        model=sha(MODEL),package_adapter=sha(HEADER),source_commit=LOCK['source_commit'],options=LOCK['options'],
        source_archive=sha(HISTORY/'build-sources.zip'),overlay=sha(OUT/(stage+'-source.zip')),api=sha(p),generator=sha(CODE/'capture_residual_build.py'),
        protocol=sha(OUT/'protocol.json')))


def configure(dll,arm,mat,cut):
    dll.StudyCapture.argtypes=[ct.c_void_p,ct.c_int,ct.c_int]
    dll.StudyCapture.restype=None
    dll.StudyCapture(load_matrix(mat),MODES[arm],cut)


def off():
    build('off')
    banks.WORK=WORK
    new=matcher(LIB);dist=matcher(DIST)
    def check(job):
        db,m,s=job
        n=banks.collect_bank('study-off',LIB,db,m,s,EVEN)
        b=banks.collect_bank('dist-fresh',DIST,db,m,s,EVEN)
        assert n.read_bytes()==b.read_bytes()
        x,y=payload(n),payload(b)
        assert len(x)==40
        for i,j in combinations(x,2):
            assert compare_raw(new.KISA_Compare,x[i],x[j])==compare_raw(dist.KISA_Compare,y[i],y[j])
        return dict(db=db,mode=m,seed=s,images=40,pairs=780,score_differences=0,template_differences=0,
                    dist_bank=str(b.relative_to(ROOT)),off_bank=str(n.relative_to(ROOT)),bank_sha256=sha(n))
    jobs=[(db,m,s) for db in DB for m,s in [('clean',0),('g40',13217)]]
    with ThreadPoolExecutor(3) as pool: rows=list(pool.map(check,jobs))
    save(OUT/'off-parity.csv',rows)
    print('off parity',sum(r['pairs'] for r in rows),flush=True)


if __name__=='__main__':
    if sys.argv[1:]==['off']:off()
    elif sys.argv[1:]==['development']:
        assert len(read(OUT/'off-parity.csv'))==6
        build('development')
    else:raise SystemExit('expected off or development')
