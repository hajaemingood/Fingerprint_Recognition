"""Build a fold-configurable matcher and freeze the single development survivor."""
import csv
import ctypes as ct
import gzip
import json
import shutil
import sys

from branch_corroboration import ARMS,CONFIG,DB,GATE,OUT,PRIOR,ROOT,WORK,read,save,sha
from goal_banks import DB as DATABASES, EVEN, run
from noise_gate_build import CODE,DIST,HEADER,HISTORY,LOCK,MODEL,banks,replace_once
from noise_gate_screen import compare_raw,matcher,payload
from projection_noise_evaluate import load_matrix
from tone_screen import fit,load_features

SOURCE=WORK/'source'
BUILD=WORK/'dll-build'
LIB=BUILD/'IndustryAlgorithm.dll'
SHIP=ROOT/'build/fvc2004-branch-corroboration-final'
FINAL=SHIP/LIB.name
API='src/api/kisa_api.cpp'
MAT=GATE/'final-restore.bin'


def data(path):return json.loads(path.read_text())


def compile_dll(fixed=None):
    baseline=data(GATE/'frozen-build.json')
    assert sha(DIST)==CONFIG['reference']==baseline['reference']
    assert sha(DIST.with_name('onnxruntime.dll'))==baseline['runtime']
    assert sha(MODEL)==baseline['model'] and sha(HEADER)==baseline['adapter']
    base_source=ROOT/'build/fvc2004-noise-gate/source'
    assert sha(base_source/API)==baseline['source']
    for name,h in LOCK['source_blobs'].items():
        if name.replace('\\','/')!=API:assert sha(base_source/name)==h
    shutil.copytree(base_source,SOURCE,dirs_exist_ok=True)
    p=SOURCE/API
    assert sha(p.parent/'gate_weights.h')==data(GATE/'frozen.json')['header']
    assert sha(p.parent/'noise_gate_quality.h')==baseline['quality']
    src=p.read_text()
    config='#include "gate_weights.h"\nconstexpr int encodeThreshold=gateThreshold;'
    if fixed:
        rule,cut=fixed
        config_new=config+f'\nconstexpr int corroboration={ARMS.index(rule)}, restoreThreshold={cut};'
    else:
        config_new='''static AdapterMatrix gateDown{},gateUp{};
constexpr int encodeThreshold=1;
static int corroboration=0, restoreThreshold=256;
extern "C" __declspec(dllexport) void StudyCorroboration(const float* matrix,int arm,int threshold) {
    std::memcpy(gateDown,matrix,sizeof gateDown);
    std::memcpy(gateUp,matrix+8192,sizeof gateUp);
    corroboration=arm; restoreThreshold=threshold;
}'''
    src=replace_once(src,config,config_new)
    start=src.index('    if (gallerySensor==3 && probeSensor==3)')
    end=src.index('\n#else',start)
    src=src[:start]+'''    const bool restore = corroboration!=0 && gallerySensor==3 && probeSensor==3 &&
        (galleryQ>=restoreThreshold || probeQ>=restoreThreshold);
    if (restore) {
        auto originalGallery = enrolled;
        auto originalProbe = probe;
        adaptSensorPair(3, originalGallery, originalProbe);
        const auto original = fingerprint::compareBranches(originalGallery, originalProbe);
        if (galleryQ>=restoreThreshold) adapt(enrolled,gateDown,gateUp);
        if (probeQ>=restoreThreshold) adapt(probe,gateDown,gateUp);
        adaptSensorPair(3,enrolled,probe);
        auto restored=fingerprint::compareBranches(enrolled,probe);
        if (corroboration==2 && restored.texture<=original.texture)
            restored.minutiae=std::min(restored.minutiae,original.minutiae);
        if (corroboration==3)
            restored.minutiae=std::min(restored.minutiae,original.minutiae+std::max(0.,restored.texture-original.texture));
        *score=std::round(1000.*fingerprint::fuseBranchScores(restored,weight))/1000.;
        return report(0,"",errorCode,errorMessage);
    }
    if (gallerySensor == probeSensor)
        adaptSensorPair(gallerySensor, enrolled, probe);
#endif
    const double similarity = fingerprint::fuseBranchScores(fingerprint::compareBranches(enrolled, probe), weight);'''+src[end:]
    p.write_text(src)
    tag='frozen' if fixed else 'development'
    cmake=ROOT/'build/dependencies/cmake/bin/cmake.exe'
    with (OUT/(tag+'-build.log')).open('w') as log:
        run(cmake,'-S',SOURCE,'-B',BUILD,'-G','MinGW Makefiles',*['-D'+k+'='+v for k,v in LOCK['options'].items()],stdout=log,stderr=log)
        run(cmake,'--build',BUILD,'--target','IndustryAlgorithm','--parallel','4',stdout=log,stderr=log)
    banks.dump(OUT/(tag+'-build.json'),dict(dll=sha(LIB),runtime=sha(LIB.with_name('onnxruntime.dll')),
        source_commit=LOCK['source_commit'],source_archive=sha(HISTORY/'build-sources.zip'),api=sha(p),
        source_generator=sha(CODE/'branch_corroboration_native.py'),base_api=baseline['source'],options=LOCK['options'],
        model=sha(MODEL),package_adapter=sha(HEADER),dist=sha(DIST),protocol=sha(OUT/'protocol.json')))


def dev_banks():
    by_cell={}
    for row in read(GATE/'banks.csv')+read(GATE/'rotation-banks.csv'):
        if row.get('db',DB)!=DB:continue
        key=(row['mode'],int(row['seed'])) if 'mode' in row else ('rot'+row['angle'],0)
        path=ROOT/row['bank']
        assert sha(path)==row['sha256']
        by_cell[key]=path
    return by_cell


def spot_extract(dll,dev):
    banks.WORK=WORK
    mode='development' if dev else 'frozen'
    refs=read(GATE/'banks.csv')
    records=[]
    for db in DATABASES:
        for m,s in [('clean',0),('g40',13217)]:
            row=next(r for r in refs if (r['db'],r['mode'],int(r['seed']))==(db,m,s))
            p=banks.collect_bank('check-'+mode,dll,db,m,s,EVEN)
            old=ROOT/row['bank'];assert sha(old)==row['sha256']
            expected=bytearray(old.read_bytes())
            if not dev:
                threshold=data(GATE/'frozen.json')['noise_threshold']
                for off in range(0,len(expected),2056):
                    if expected[off+4]==4 and expected[off+5]<threshold:expected[off+4:off+6]=bytes((3,3))
            assert p.read_bytes()==expected
            records.append(dict(db=db,mode=m,seed=s,images=40,template_differences=0,bank=str(p.relative_to(ROOT)),sha256=sha(p)))
    save(OUT/(mode+'-extraction.csv'),records)


def development():
    compile_dll()
    spot_extract(LIB,True)
    dll=matcher(LIB)
    dll.StudyCorroboration.argtypes=[ct.c_void_p,ct.c_int,ct.c_int]
    files=dev_banks()
    grouped={}
    with gzip.open(OUT/'development-pairs.csv.gz','rt',newline='') as f:
        for r in csv.DictReader(f):
            fold=int(r['hold_a']),int(r['hold_b'])
            grouped.setdefault(fold,[]).append(r)
    results=[]
    for row in read(PRIOR/'training.csv'):
        fold=int(row['hold_a']),int(row['hold_b'])
        mat=ROOT/f'build/fvc2004-restore-ridges/training/{fold[0]}-{fold[1]}.bin'
        assert sha(mat)==row['restore_sha256']
        for n,arm in enumerate(ARMS):
            dll.StudyCorroboration(load_matrix(mat),n,max(int(row['magnitude']),int(row['minimum'])))
            for r in grouped[fold]:
                k=(r['mode'],int(r['seed']))
                l=files[('clean',0) if r['direction']=='probe' else k]
                h=files[('clean',0) if r['direction']=='enroll' else k]
                observed=compare_raw(dll.KISA_Compare,payload(l)[int(r['i'])],payload(h)[int(r['j'])])
                assert observed==int(r[arm]),(arm,fold,k,observed,r[arm])
            results.append(dict(hold_a=fold[0],hold_b=fold[1],arm=arm,pairs=len(grouped[fold]),score_differences=0))
    assert sum(r['pairs'] for r in results)==115200
    save(OUT/'native-parity.csv',results)


def freeze():
    decision=data(OUT/'decision.json')
    arm=decision['winner']
    assert arm in ARMS[2:] and decision['selection']==sha(OUT/'selection.csv') and decision['protocol']==sha(OUT/'protocol.json')
    assert sum(int(r['pairs']) for r in read(OUT/'native-parity.csv') if not int(r['score_differences']))==115200
    previous=data(GATE/'frozen.json')
    assert previous['training_ids']==CONFIG['development'] and previous['train_seed']==CONFIG['train_seed']
    assert sha(MAT)==previous['restore']
    cut=max(previous['noise_threshold'],fit(load_features(),CONFIG['development'],previous['noise_threshold'],'magnitude'))
    compile_dll((arm,cut))
    SHIP.mkdir(parents=True,exist_ok=True)
    for p in (LIB,LIB.with_name('onnxruntime.dll')):
        if (SHIP/p.name).exists():assert sha(SHIP/p.name)==sha(p)
        else:shutil.copy2(p,SHIP/p.name)
    assert not hasattr(matcher(FINAL),'StudyCorroboration')
    banks.dump(OUT/'frozen.json',dict(arm=arm,cut=cut,encode_threshold=previous['noise_threshold'],development=CONFIG['development'],
        training_seed=CONFIG['train_seed'],operating=previous['operating'],restore=sha(MAT),selection=decision['selection'],
        protocol=decision['protocol'],build=sha(OUT/'frozen-build.json'),runtime=sha(FINAL.with_name('onnxruntime.dll')),
        dll=sha(FINAL),path=str(FINAL.relative_to(ROOT)),development_parity=sha(OUT/'native-parity.csv')))
    spot_extract(FINAL,False)


if __name__=='__main__':
    if sys.argv[1:]==['development']:development()
    elif sys.argv[1:]==['freeze']:freeze()
    else:raise SystemExit('expected development or freeze')
