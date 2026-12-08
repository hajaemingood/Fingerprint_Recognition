"""Materialize the deployed source snapshot and a dedicated sensor-3 gated matcher."""
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile
from pathlib import Path

from restore_ridges import (CODE, DB, DEV, DIST, EVEN, EXE, HEADER, HISTORY, LOCK, MODEL, NOISE, PRIMARY,
                            ROOT, SENSOR, TRAIN, banks, input_rows, read, run, save, sha)

OUT=ROOT/'log/fvc2004-noise-gate'
WORK=ROOT/'build/fvc2004-noise-gate'
PRIOR=ROOT/'log/fvc2004-restore-ridges'
SOURCE=WORK/'source'
BUILD=WORK/'dll-build'
LIB=BUILD/'IndustryAlgorithm.dll'
CFG=json.loads((OUT/'protocol.json').read_text())
banks.WORK=WORK


def replace_once(text,old,new):
    assert text.count(old)==1,old
    return text.replace(old,new)


def build(frozen_header=None):
    assert sha(DIST)==CFG['reference']==LOCK['dll'] and sha(DIST.with_name('onnxruntime.dll'))==LOCK['runtime']
    assert sha(MODEL)==LOCK['model'] and sha(HEADER)==LOCK['coefficients']
    SOURCE.mkdir(parents=True,exist_ok=True)
    with ZipFile(HISTORY/'build-sources.zip') as archive:
        for name,h in LOCK['source_blobs'].items():
            p=SOURCE/name;p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(archive.read(h))
            assert sha(p)==h
    for name in ['include','tools/fvc','tools/evaluation','tools/noise']:
        shutil.copytree(ROOT/name,SOURCE/name,dirs_exist_ok=True)
    for p in (ROOT/'src').rglob('*.in'):shutil.copy2(p,SOURCE/p.relative_to(ROOT))
    p=SOURCE/'src/api/kisa_api.cpp'
    shutil.copy2(CODE/'noise_gate_quality.h',p.parent)
    text='#include "noise_gate_quality.h"\n#include "image_format.h"\n'+p.read_text()
    definition='void adaptSensorPair(int sensor, fingerprint::Features& gallery, fingerprint::Features& probe)'
    config='''static AdapterMatrix gateDown{},gateUp{};
static int gateThreshold=256;
constexpr int encodeThreshold=1;
extern "C" __declspec(dllexport) void StudyNoiseGate(const float* m,int threshold) {
    std::memcpy(gateDown,m,sizeof gateDown); std::memcpy(gateUp,m+8192,sizeof gateUp);
    gateThreshold=threshold;
}
''' if frozen_header is None else '#include "gate_weights.h"\nconstexpr int encodeThreshold=gateThreshold;\n'
    if frozen_header:shutil.copy2(frozen_header,p.parent/'gate_weights.h')
    text=replace_once(text,definition,config+definition)
    needle='*outputSize = fingerprint::encodeSensorTemplate(descriptor, iType, output);'
    text=replace_once(text,needle,needle+'''
        if (iType==3) {
            const auto fmt=fingerprint::imageFormat(iType);
            const int q=noiseLevel(image,fmt.width,fmt.height);
            if(q>=encodeThreshold) { output[4]=4; output[5]=static_cast<unsigned char>(q); }
        }''')
    hook='int report(int code,'
    text=replace_once(text,hook,'''bool decodeGate(const unsigned char* bytes,fingerprint::Features& v,int& sensor,int& q) {
    q=-1;
    if(bytes[4]!=4)return fingerprint::decodeSensorTemplate(bytes,v,sensor);
    std::array<unsigned char,fingerprint::kTemplateSize> legacy;
    std::memcpy(legacy.data(),bytes,legacy.size());
    q=bytes[5]; legacy[4]=3; legacy[5]=3;
    return fingerprint::decodeSensorTemplate(legacy.data(),v,sensor);
}

'''+hook)
    text=replace_once(text,'int gallerySensor = 0, probeSensor = 0;','int gallerySensor=0, probeSensor=0, galleryQ=-1, probeQ=-1;')
    text=replace_once(text,'fingerprint::decodeSensorTemplate(enroll, enrolled, gallerySensor)','decodeGate(enroll,enrolled,gallerySensor,galleryQ)')
    text=replace_once(text,'fingerprint::decodeSensorTemplate(attempt, probe, probeSensor)','decodeGate(attempt,probe,probeSensor,probeQ)')
    hook='    if (gallerySensor == probeSensor)\n'
    text=replace_once(text,hook,'''    if (gallerySensor==3 && probeSensor==3) {
        if(galleryQ>=gateThreshold) adapt(enrolled,gateDown,gateUp);
        if(probeQ>=gateThreshold) adapt(probe,gateDown,gateUp);
    }
'''+hook)
    p.write_text(text)
    cmake=ROOT/'build/dependencies/cmake/bin/cmake.exe'
    arm='frozen' if frozen_header else 'development'
    with (OUT/(arm+'-build.log')).open('w') as log:
        run(cmake,'-S',SOURCE,'-B',BUILD,'-G','MinGW Makefiles',*['-D'+k+'='+v for k,v in LOCK['options'].items()],stdout=log,stderr=log)
        run(cmake,'--build',BUILD,'--target','IndustryAlgorithm','--parallel','4',stdout=log,stderr=log)
    banks.dump(OUT/(arm+'-build.json'),dict(options=LOCK['options'],dll=sha(LIB),runtime=sha(LIB.with_name('onnxruntime.dll')),
        reference=sha(DIST),source=sha(p),model=sha(MODEL),adapter=sha(HEADER),source_commit=LOCK['source_commit'],
        archive=sha(HISTORY/'build-sources.zip'),protocol=sha(OUT/'protocol.json'),quality=sha(CODE/'noise_gate_quality.h')))


def prepare():
    build()
    refs={(r['db'],r['mode'],int(r['seed'])):r for r in read(PRIOR/'template-and-zero-parity.csv')}
    def extract(job):
        db,m,s=job
        ref=refs[job];old=ROOT/ref['reference_bank']
        assert sha(old)==ref['bank_sha256']
        bank=banks.collect_bank('gate-study',LIB,db,m,s,EVEN)
        expected=old.read_bytes();actual=bank.read_bytes();quality=[]
        for i in range(80):
            a=actual[2056*i:2056*(i+1)];b=expected[2056*i:2056*(i+1)]
            if not a[0] or db!=SENSOR:assert a==b;continue
            assert (a==b or a[:4]==b[:4] and a[4]==4 and a[5]>=1 and a[6:]==b[6:])
            quality.append(dict(mode=m,seed=s,i=i,finger=101+i//8,shot=i%8+1,q=a[5] if a[4]==4 else 0))
        return dict(db=db,mode=m,seed=s,bank=str(bank.relative_to(ROOT)),sha256=sha(bank),
                    original=str(old.relative_to(ROOT)),original_sha256=sha(old)),quality
    jobs=[(db,m,s) for m,s in PRIMARY for db in DB]+[(SENSOR,m,s) for m,s in TRAIN]
    with ThreadPoolExecutor(3) as pool:results=list(pool.map(extract,jobs))
    save(OUT/'banks.csv',[r for r,_ in results]);save(OUT/'image-quality.csv',[i for _,rows in results for i in rows])


if __name__=='__main__':prepare()
