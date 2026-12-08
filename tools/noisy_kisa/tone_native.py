"""Independent development DLL: compute both statistics during extraction, and select inside KISA_Compare."""
import csv
import ctypes as ct
import gzip
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile

from noise_gate_build import EXE,HEADER,HISTORY,MODEL,banks,replace_once
from noise_gate_screen import matcher,payload,compare_raw
from goal_banks import DB,EVEN,run
from tone_features import CFG,CODE,DIST,LOCK,OUT,PREV,PRIMARY,ROOT,ROT,SENSOR,WORK,read,save,sha
from projection_noise_evaluate import load_matrix

SOURCE=WORK/'source'
BUILD=WORK/'dll-build'
LIB=BUILD/'IndustryAlgorithm.dll'


def build():
    assert sha(DIST)==CFG['reference'] and sha(MODEL)==LOCK['model'] and sha(HEADER)==LOCK['coefficients']
    SOURCE.mkdir(parents=True,exist_ok=True)
    with ZipFile(HISTORY/'build-sources.zip') as z:
        for name,h in LOCK['source_blobs'].items():
            p=SOURCE/name;p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(z.read(h))
            assert sha(p)==h
    for name in ('include','tools/fvc','tools/evaluation','tools/noise'):
        shutil.copytree(ROOT/name,SOURCE/name,dirs_exist_ok=True)
    for p in (ROOT/'src').rglob('*.in'):shutil.copy2(p,SOURCE/p.relative_to(ROOT))
    p=SOURCE/'src/api/kisa_api.cpp'
    shutil.copy2(CODE/'tone_detail.h',p.parent)
    src='#include "tone_detail.h"\n#include "image_format.h"\n'+p.read_text()
    needle='void adaptSensorPair(int sensor, fingerprint::Features& gallery, fingerprint::Features& probe)'
    src=replace_once(src,needle,'''static AdapterMatrix toneDown{},toneUp{};
static int strategy=0, minimumQ=256, separator=0;
extern "C" __declspec(dllexport) void StudyTone(const float* weights,int arm,int minimum,int cut) {
    std::memcpy(toneDown,weights,sizeof toneDown);
    std::memcpy(toneUp,weights+8192,sizeof toneUp);
    strategy=arm; minimumQ=minimum; separator=cut;
}
struct ToneTag { int q=-1; int slope=255; };
bool useRestore(ToneTag t) {
    if(t.q<minimumQ)return false;
    if(strategy==1)return t.q>=separator;
    if(strategy==2)return t.slope!=255 && t.slope<=separator;
    return strategy==3;
}
bool decodeTone(const unsigned char* input,fingerprint::Features& v,int& sensor,ToneTag& tag) {
    if(input[4]!=5)return fingerprint::decodeSensorTemplate(input,v,sensor);
    if(input[6]>200 && input[6]!=255)return false;
    tag.q=input[5];tag.slope=input[6]==255?255:int(input[6])-100;
    std::array<unsigned char,fingerprint::kTemplateSize> copy;
    std::memcpy(copy.data(),input,copy.size());
    copy[4]=3;copy[5]=3;copy[6]=0;
    return fingerprint::decodeSensorTemplate(copy.data(),v,sensor);
}
'''+needle)
    needle='*outputSize = fingerprint::encodeSensorTemplate(descriptor, iType, output);'
    src=replace_once(src,needle,needle+'''
        if(iType==3) {
            const auto fmt=fingerprint::imageFormat(iType);
            const auto detail=tone_detail::measure(image,fmt.width,fmt.height);
            output[4]=5;output[5]=static_cast<unsigned char>(detail.q);
            output[6]=detail.valid?static_cast<unsigned char>(detail.slope+100):255;
        }''')
    src=replace_once(src,'int gallerySensor = 0, probeSensor = 0;','int gallerySensor=0,probeSensor=0; ToneTag left{},right{};')
    src=replace_once(src,'fingerprint::decodeSensorTemplate(enroll, enrolled, gallerySensor)','decodeTone(enroll,enrolled,gallerySensor,left)')
    src=replace_once(src,'fingerprint::decodeSensorTemplate(attempt, probe, probeSensor)','decodeTone(attempt,probe,probeSensor,right)')
    needle='    if (gallerySensor == probeSensor)\n'
    src=replace_once(src,needle,'''    if(gallerySensor==3 && probeSensor==3) {
        if(useRestore(left))adapt(enrolled,toneDown,toneUp);
        if(useRestore(right))adapt(probe,toneDown,toneUp);
    }
'''+needle)
    p.write_text(src)
    cmake=ROOT/'build/dependencies/cmake/bin/cmake.exe'
    with (OUT/'build.log').open('w') as log:
        run(cmake,'-S',SOURCE,'-B',BUILD,'-G','MinGW Makefiles',*['-D'+k+'='+v for k,v in LOCK['options'].items()],stdout=log,stderr=log)
        run(cmake,'--build',BUILD,'--target','IndustryAlgorithm','--parallel','4',stdout=log,stderr=log)
    banks.dump(OUT/'research-build.json',dict(dll=sha(LIB),runtime=sha(LIB.with_name('onnxruntime.dll')),dist=sha(DIST),
        options=LOCK['options'],source_commit=LOCK['source_commit'],source=sha(p),overlay=sha(CODE/'tone_native.py'),
        quality=sha(CODE/'tone_detail.h'),model=sha(MODEL),coefficients=sha(HEADER),source_archive=sha(HISTORY/'build-sources.zip'),
        protocol=sha(OUT/'protocol.json')))


def verify():
    from tone_screen import load_features,reference_banks
    banks.WORK=WORK
    features=load_features();refs=reference_banks()
    all_refs={(r['db'],r['mode'],int(r['seed'])):r for r in read(PREV/'banks.csv')}
    def extract(job):
        db,m,s=job
        p=banks.collect_bank('tone',LIB,db,m,s,EVEN)
        if db==SENSOR:old=refs[m,s]
        else:
            row=all_refs[job];old=ROOT/row['original'];assert sha(old)==row['original_sha256']
        actual=bytearray(p.read_bytes())
        if db==SENSOR:
            for i,(q,d,valid) in features[m,s].items():
                off=2056*i
                assert actual[off+4:off+7]==bytes((5,q,d+100 if valid else 255))
                actual[off+4:off+7]=bytes((3,3,0))
        assert actual==old.read_bytes()
        return dict(db=db,mode=m,seed=s,images=40,path=str(p.relative_to(ROOT)),sha256=sha(p),baseline_sha256=sha(old),
            feature_payload_differences=0,tag_errors=0)
    jobs=[(SENSOR,m,s) for m,s in PRIMARY+ROT]+[(db,m,s) for db in DB[:2] for m,s in [('clean',0),('g40',13217)]]
    with ThreadPoolExecutor(3) as pool:rows=list(pool.map(extract,jobs))
    save(OUT/'native-extractions.csv',rows)
    files={(r['mode'],r['seed']):ROOT/r['path'] for r in rows if r['db']==SENSOR}
    dll=matcher(LIB);dist=matcher(DIST)
    dll.StudyTone.argtypes=[ct.c_void_p,ct.c_int,ct.c_int,ct.c_int]
    with gzip.open(OUT/'development-pairs.csv.gz','rt',newline='') as f:
        group={}
        for r in csv.DictReader(f):
            key=int(r['hold_a']),int(r['hold_b']),r['mode'],int(r['seed']),r['direction']
            group.setdefault(key,[]).append((int(r['i']),int(r['j']),[int(r[a]) for a in ('dist','magnitude','brightness','previous')]))
    parity=[];compat=[]
    for r in read(OUT/'training.csv'):
        fold=int(r['hold_a']),int(r['hold_b'])
        mat=ROOT/f'build/fvc2004-restore-ridges/training/{fold[0]}-{fold[1]}.bin'
        assert sha(mat)==r['restore_sha256']
        for a,arm in enumerate(('dist','magnitude','brightness','previous')):
            dll.StudyTone(load_matrix(mat),a,int(r['minimum']),int(r[arm]) if arm in ('magnitude','brightness') else 0)
            n=0;mixed=0
            for (x,y,m,s,d),observations in group.items():
                if (x,y)!=fold:continue
                k1=('clean',0) if d=='probe' else (m,s)
                k2=('clean',0) if d=='enroll' else (m,s)
                left=payload(files[k1]);right=payload(files[k2])
                for i,j,values in observations:
                    assert compare_raw(dll.KISA_Compare,left[i],right[j])==values[a]
                    n+=1
                if m in ('clean','g40') and d=='both':
                    # v3 is always inactive. Zeroing a v5 side to below-minimum
                    # q is the exact oracle for that same side from a legacy enrollment.
                    for i,j,_ in observations:
                        enroll,probe=left[i],right[j]
                        lo=type(enroll).from_buffer_copy(enroll);lo[5]=0
                        ro=type(probe).from_buffer_copy(probe);ro[5]=0
                        assert compare_raw(dll.KISA_Compare,payload(refs[k1])[i],probe)==compare_raw(dll.KISA_Compare,lo,probe)
                        assert compare_raw(dll.KISA_Compare,enroll,payload(refs[k2])[j])==compare_raw(dll.KISA_Compare,enroll,ro)
                        mixed+=2
            parity.append(dict(hold_a=fold[0],hold_b=fold[1],arm=arm,pairs=n,score_differences=0))
            compat.append(dict(hold_a=fold[0],hold_b=fold[1],arm=arm,comparisons=mixed,differences=0))
    save(OUT/'native-parity.csv',parity);save(OUT/'legacy.csv',compat)
    regress=[]
    for db in DB[:2]:
        for m,s in PRIMARY:
            rr=all_refs[db,m,s];p=ROOT/rr['original'];assert sha(p)==rr['original_sha256']
            frames=payload(p);n=0
            for i in frames:
                for j in frames:
                    if i<j:
                        assert compare_raw(dll.KISA_Compare,frames[i],frames[j])==compare_raw(dist.KISA_Compare,frames[i],frames[j])
                        n+=1
            regress.append(dict(db=db,mode=m,seed=s,pairs=n,differences=0))
    save(OUT/'unaffected-scores.csv',regress)


if __name__=='__main__':build();verify()
