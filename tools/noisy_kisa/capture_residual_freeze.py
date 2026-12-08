"""Freeze the development survivor using only the five even IDs."""
import ctypes as ct
import shutil

import projection_noise_evaluate as vectors
from capture_residual_build import (CFG,CODE,DB,DIST,FINAL,GATE,LAST,LIB,LOCK,OUT,ROOT,SENSOR,
                                    banks,build,data,read,save,sha)
from capture_residual_math import development_banks,expected,frames,held_pairs,train,initialise
from dist_final_run import held_matcher
from dist_screen import eer
from goal_banks import NOISE
from goal_score import calibrated_path
from noise_gate_screen import compare_raw,matcher,payload,setup
from tone_screen import fit,load_features

MATRIX=OUT/'final-coefficients.bin'


def freeze():
    d=data(OUT/'decision.json');arm=d['winner']
    assert arm in ('half','pair') and d['selection']==sha(OUT/'selection.csv') and d['protocol']==sha(OUT/'protocol.json')
    assert d['native_checks']==115200 and all(int(r['differences'])==0 for r in read(OUT/'regression.csv')+read(OUT/'compatibility.csv'))
    table=development_banks();setup();ids=CFG['dev_ids'];prior=data(LAST/'frozen.json')
    if arm=='half':
        indices=[i for i in range(80) if 101+i//8 in ids]
        def samples(m,s):
            raw=table[SENSOR,m,s][1].read_bytes()
            return b''.join(raw[i*2056+8:(i+1)*2056] for i in indices)
        clean=ct.create_string_buffer(samples('clean',0))
        noisy=ct.create_string_buffer(b''.join(samples(m,CFG['train_seed']) for m in NOISE))
        out=vectors.MATRIX();energy=(ct.c_double*8)()
        vectors.TOOLS.fit_restore.argtypes=[ct.c_void_p,ct.c_void_p,ct.c_int,ct.c_void_p,ct.c_void_p]
        assert vectors.TOOLS.fit_restore(clean,noisy,len(indices),out,energy)==1
        MATRIX.write_bytes(bytes(out))
        assert sha(MATRIX)==prior['restore']
        cut=fit(load_features(),ids,prior['encode_threshold'],'magnitude')
        assert cut==prior['cut']
    else:
        p,_=train(initialise(),table,ids,calibrated_path(SENSOR,'package'),'all-even')
        shutil.copy2(p,MATRIX);cut=0
    operating={}
    for db in DB:
        bank=payload(table[db,'clean',0][1]);operating[db]={}
        for name,dll in [('package',DIST),('fair',held_matcher(db)[0])]:
            reader=matcher(dll)
            operating[db][name]=eer(((i,j),compare_raw(reader.KISA_Compare,bank[i],bank[j])) for i,j in held_pairs(ids))[1]
    assert operating==LOCK['thresholds']
    build('frozen',arm,cut,MATRIX)
    FINAL.parent.mkdir(parents=True,exist_ok=True)
    for p in (LIB,LIB.with_name('onnxruntime.dll')):
        dest=FINAL.with_name(p.name)
        if dest.exists():assert sha(p)==sha(dest)
        else:shutil.copy2(p,dest)
    dll=matcher(FINAL);assert not hasattr(dll,'StudyCapture')
    records=[]
    for m,s in [('clean',0),('g40',13217),('mixed',13219)]:
        tag,old=table[SENSOR,m,s];wire=payload(tag)
        rep=frames(old,tag,calibrated_path(SENSOR,'package'),MATRIX,arm,cut)
        for i,j in held_pairs(ids):
            assert compare_raw(dll.KISA_Compare,wire[i],wire[j])==expected(rep,rep,i,j,arm,SENSOR)[0]
        records.append(dict(mode=m,seed=s,pairs=780,differences=0))
    save(OUT/'frozen-development-parity.csv',records)
    banks.dump(OUT/'frozen.json',dict(arm=arm,cut=cut,encode_threshold=25 if arm=='half' else 256,
        train_ids=ids,train_seed=CFG['train_seed'],operating=operating,coefficients=sha(MATRIX),
        dll=sha(FINAL),runtime=sha(FINAL.with_name('onnxruntime.dll')),protocol=d['protocol'],selection=d['selection'],
        decision=sha(OUT/'decision.json'),build=sha(OUT/'frozen-build.json'),generator=sha(CODE/'capture_residual_build.py'),
        source=sha(OUT/'frozen-source.zip'),path=str(FINAL.relative_to(ROOT))))
    print('frozen',arm,cut,sha(FINAL),flush=True)


def frozen():
    lock=data(OUT/'frozen.json')
    for k,p in [('dll',FINAL),('runtime',FINAL.with_name('onnxruntime.dll')),('coefficients',MATRIX),
                ('protocol',OUT/'protocol.json'),('decision',OUT/'decision.json'),('selection',OUT/'selection.csv'),
                ('source',OUT/'frozen-source.zip'),('build',OUT/'frozen-build.json')]:
        assert lock[k]==sha(p),k
    return lock


if __name__=='__main__':freeze()
