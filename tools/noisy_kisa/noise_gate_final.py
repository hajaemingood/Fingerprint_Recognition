"""Freeze the one development survivor, verify it and run the primary held and all-ID evaluations."""
import csv
import ctypes as ct
import gzip
import json
import shutil
import struct
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from statistics import mean

import projection_noise_evaluate as vectors
from dist_final_run import held_matcher
from dist_screen import audit_gz,counts,eer
from goal_banks import ALL,ODD,TEST
from goal_score import calibrated_path,cells
from noise_gate_build import (CFG,DB,DIST,DEV,EVEN,EXE,HEADER,HISTORY,LIB,LOCK,MODEL,NOISE,OUT,PRIMARY,PRIOR,ROOT,
                              SENSOR,TRAIN,WORK,banks,build,input_rows,read,run,save,sha)
from noise_gate_screen import (choose_frames,load_inputs,matcher,payload,score,setup,threshold)

SHIP=ROOT/'build/fvc2004-noise-gate-final'
FINAL=SHIP/'IndustryAlgorithm.dll'
MATRIX=OUT/'final-restore.bin'
HEADER_FILE=OUT/'final-weights.h'
RECEIPT=OUT/'frozen.json'
ANGLES=(-15,-10,-5,0,5,10,15)


def eligible():
    return next(r for r in read(OUT/'selection.csv') if r['arm']=='gate')['passed']=='1'


def fit_all(table,levels):
    ids=CFG['development']
    q,_,_=threshold(levels,ids)
    slots=[i for i in range(80) if 101+i//8 in ids]
    def samples(m,s):
        bank=table[SENSOR,m,s][1].read_bytes()
        return b''.join(bank[i*2056+8:(i+1)*2056] for i in slots)
    lib=vectors.TOOLS
    lib.fit_restore.argtypes=[ct.c_void_p,ct.c_void_p,ct.c_int,ct.c_void_p,ct.c_void_p]
    def fit(slots_subset):
        nonlocal slots
        slots=slots_subset
        x=ct.create_string_buffer(samples('clean',0)); y=ct.create_string_buffer(b''.join(samples(m,s) for m,s in TRAIN))
        out=vectors.MATRIX();energies=(ct.c_double*8)()
        assert lib.fit_restore(x,y,len(slots),out,energies)==1
        return bytes(out)
    full_slots=slots[:]
    test=read(PRIOR/'training.csv')[0]
    train_ids=set(map(int,test['train_ids'].split('|')))
    assert fit([i for i in full_slots if 101+i//8 in train_ids])==(ROOT/test['weights']).read_bytes()
    MATRIX.write_bytes(fit(full_slots))
    vals=struct.unpack('<16384f',MATRIX.read_bytes())
    header=[f'static constexpr int gateThreshold={q};']
    for offset,name in [(0,'gateDown'),(8192,'gateUp')]:
        branches=[','.join(float(v).hex()+'f' for v in vals[start:start+4096]) for start in (offset,offset+4096)]
        header.append('static constexpr AdapterMatrix '+name+'={{'+branches[0]+'},{'+branches[1]+'}};')
    HEADER_FILE.write_text('\n'.join(header)+'\n')
    return q


def freeze():
    assert eligible()
    selection=sha(OUT/'selection.csv');protocol=sha(OUT/'protocol.json')
    if RECEIPT.exists() and FINAL.is_file():
        lock=json.loads(RECEIPT.read_text())
        assert lock['selection']==selection and lock['protocol']==protocol and lock['dll']==sha(FINAL)
        return
    # Load only the arithmetic helper and deployed baseline: the working DLL must be movable on Windows.
    helper=ROOT/'build/fvc2004-restore-ridges/restore-math.dll'
    assert sha(helper)==next(r['sha256'] for r in read(PRIOR/'reproduction.csv') if r['path']==str(helper.relative_to(ROOT)))
    vectors.TOOLS=ct.CDLL(str(helper)); vectors.TOOLS.residual.argtypes=[ct.c_void_p]*2;vectors.TOOLS.branches.argtypes=[ct.c_void_p]*3
    table,levels=load_inputs();q=fit_all(table,levels)
    operating={}
    for db in DB:
        p=table[db,'clean',0][1];operating[db]={}
        for label,dll,mat in [('package',DIST,calibrated_path(db,'package')),('fair',*held_matcher(db))]:
            vals=banks.native(p,p,dll,db,mat)
            operating[db][label]=eer((ij,v[0]) for ij,v in vals.items())[1]
    assert operating==LOCK['thresholds']
    dev_hash=json.loads((OUT/'development-build.json').read_text())['dll']
    parked=WORK/'parked-development.dll'
    if not parked.exists():
        assert sha(LIB)==dev_hash
        LIB.replace(parked)
    assert sha(parked)==dev_hash
    try:
        build(HEADER_FILE)
        SHIP.mkdir(parents=True,exist_ok=True)
        shutil.copy2(LIB,FINAL);shutil.copy2(LIB.with_name('onnxruntime.dll'),SHIP/'onnxruntime.dll')
        assert sha(FINAL)==json.loads((OUT/'frozen-build.json').read_text())['dll']
    finally:
        parked.replace(LIB)
    assert sha(LIB)==dev_hash and not hasattr(matcher(FINAL),'StudyNoiseGate')
    banks.dump(RECEIPT,dict(dll=sha(FINAL),runtime=sha(SHIP/'onnxruntime.dll'),path=str(FINAL.relative_to(ROOT)),
        model=sha(MODEL),package_adapter=sha(HEADER),restore=sha(MATRIX),header=sha(HEADER_FILE),
        training_ids=CFG['development'],train_seed=13513,noise_threshold=q,operating=operating,selection=selection,
        source_commit=LOCK['source_commit'],source_snapshot=sha(HISTORY/'build-sources.zip'),build=sha(OUT/'frozen-build.json'),
        protocol=protocol,source_generator=sha(ROOT/'tools/noisy_kisa/noise_gate_build.py')))


def frozen():
    lock=json.loads(RECEIPT.read_text())
    assert eligible() and lock['dll']==sha(FINAL) and lock['runtime']==sha(FINAL.with_name('onnxruntime.dll'))
    assert lock['restore']==sha(MATRIX) and lock['header']==sha(HEADER_FILE)
    assert lock['selection']==sha(OUT/'selection.csv') and lock['protocol']==sha(OUT/'protocol.json')
    return lock


def parity():
    lock=frozen();setup();dll=matcher(FINAL);dist=matcher(DIST)
    table,_=load_inputs();rows=[]
    # Real frozen extraction after encoding threshold and restoration are compiled in.
    for m,s in [('clean',0),('g40',DEV[0]),('mixed',DEV[0])]:
        b=banks.collect_bank('frozen-dev',FINAL,SENSOR,m,s,EVEN)
        dev,old=table[SENSOR,m,s]
        expected=bytearray(dev.read_bytes())
        for i in range(80):
            at=i*2056
            if expected[at+4]==4 and expected[at+5]<lock['noise_threshold']:expected[at+4:at+6]=bytes((3,3))
        assert expected==b.read_bytes()
        a,oracle,_=choose_frames(b,old,calibrated_path(SENSOR,'package'),MATRIX,lock['noise_threshold'])
        actual=score(dll,a,a,CFG['development'],SENSOR)
        assert actual==score(dist,oracle,oracle,CFG['development'],SENSOR)
        rows.append(dict(mode=m,seed=s,pairs=len(actual),template_differences=0,score_differences=0))
    save(OUT/'frozen-dev-parity.csv',rows)


def replay():
    lock=frozen()
    assert sha(ROOT/'tools/noisy_kisa/noise_gate_build.py')==lock['source_generator']
    assert sha(OUT/'frozen-build.json')==lock['build']
    dev_hash=json.loads((OUT/'development-build.json').read_text())['dll']
    assert sha(LIB)==dev_hash
    parked=WORK/'parked-replay-development.dll'
    assert not parked.exists()
    LIB.replace(parked)
    try:
        build(HEADER_FILE)
        assert sha(LIB)==lock['dll'] and sha(LIB.with_name('onnxruntime.dll'))==lock['runtime']
        assert sha(OUT/'frozen-build.json')==lock['build']
        save(OUT/'rebuild-verification.csv',[dict(source_commit=lock['source_commit'],threshold=lock['noise_threshold'],
            frozen=lock['dll'],rebuilt=sha(LIB),runtime=lock['runtime'],identical=1)])
    finally:
        parked.replace(LIB)


def bank_path(db,m,s,mask):
    return WORK/'banks/final'/f'{db}_{m}_{s}_{mask}.bank'


def original(db,m,s,mask):
    path=ROOT/'build/fvc-dist-study/banks'/('frozen-'+LOCK['dll'][:16])/bank_path(db,m,s,mask).name
    receipt=json.loads(path.with_suffix('.json').read_text())
    manifest,rows=input_rows(db,m,s)
    digests=[r['tiff_sha256'] for r in rows if mask&(1<<(int(r['finger'])-101))]
    assert receipt['identity']==[[LOCK['dll'],LOCK['runtime'],banks.digest(manifest)],db,m,s,mask,banks.digest(EXE),digests]
    assert receipt['sha256']==sha(path)
    return path


def inputs():
    frozen();banks.WORK=WORK
    assert len(read(OUT/'frozen-dev-parity.csv'))==3
    jobs=[(db,m,s,ALL) for m,s in cells(TEST) if m!='mixed' for db in DB]
    jobs.extend((db,f'rot{a}',0,ODD) for a in ANGLES for db in DB)
    def collect(job):
        db,m,s,mask=job
        p=banks.collect_bank('final',FINAL,db,m,s,mask)
        old=original(db,m,s,mask)
        raw=bytearray(p.read_bytes())
        tagged=0
        for off in range(0,len(raw),2056):
            if raw[off+4]==4:
                assert db==SENSOR
                tagged+=1;raw[off+4:off+6]=bytes((3,3))
        assert raw==old.read_bytes()
        return dict(db=db,mode=m,seed=s,mask=mask,tagged=tagged,bank=str(p.relative_to(ROOT)),sha256=sha(p),
                    original=str(old.relative_to(ROOT)),original_sha256=sha(old),source='direct frozen KISA extraction')
    with ThreadPoolExecutor(3) as pool:
        rows=[]
        for k,r in enumerate(pool.map(collect,jobs),1):
            rows.append(r)
            if k%12==0:print('direct banks',k,'/',len(jobs),flush=True)
    for db in DB:
        for s in TEST:
            lookup={}
            for m in NOISE[:-1]:
                _,images=input_rows(db,m,s);data=bank_path(db,m,s,ALL).read_bytes()
                for i,r in enumerate(images):lookup[i,r['tiff_sha256']]=data[i*2056:(i+1)*2056]
            _,mixed=input_rows(db,'mixed',s)
            assert all(banks.digest(ROOT/r['path'])==r['tiff_sha256'] for r in mixed)
            data=b''.join(lookup[i,r['tiff_sha256']] for i,r in enumerate(mixed))
            p=bank_path(db,'mixed',s,ALL);p.write_bytes(data)
            old=original(db,'mixed',s,ALL)
            raw=bytearray(data);tagged=0
            for off in range(0,len(raw),2056):
                if raw[off+4]==4:tagged+=1;raw[off+4:off+6]=bytes((3,3))
            assert raw==old.read_bytes()
            rows.append(dict(db=db,mode='mixed',seed=s,mask=ALL,tagged=tagged,bank=str(p.relative_to(ROOT)),
                sha256=sha(p),original=str(old.relative_to(ROOT)),original_sha256=sha(old),source='same frozen extraction, identical capture and TIFF hash'))
    save(OUT/'final-inputs.csv',rows)


if __name__=='__main__':
    if sys.argv[1:]==['freeze']:freeze();parity()
    elif sys.argv[1:]==['inputs']:inputs()
    elif sys.argv[1:]==['replay']:replay()
