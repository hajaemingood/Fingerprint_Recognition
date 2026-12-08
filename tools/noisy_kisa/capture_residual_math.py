"""Independent vector-level reproduction, including post-package pair-preserving training."""
import ctypes as ct
from functools import lru_cache
from itertools import combinations

import projection_noise_evaluate as vectors
from capture_residual_build import CODE,GATE,OUT,ROOT,SENSOR,WORK,read,run,sha
from goal_banks import NOISE
from noise_gate_screen import payload,setup


def initialise():
    setup()
    path=WORK/'capture-rank.dll'
    run('g++','-O3','-std=c++17','-shared','-static','-Wl,--no-insert-timestamp',CODE/'capture_rank.cpp','-o',path)
    dll=ct.CDLL(str(path))
    dll.fit_capture.argtypes=[ct.c_void_p,ct.c_int,ct.c_void_p,ct.c_void_p]
    return dll


def development_banks():
    table={}
    for r in read(GATE/'banks.csv')+read(GATE/'rotation-banks.csv'):
        key=(r['db'],r['mode'],int(r['seed'])) if 'db' in r else (SENSOR,'rot'+r['angle'],0)
        new,old=ROOT/r['bank'],ROOT/r['original']
        assert sha(new)==r['sha256'] and sha(old)==r['original_sha256']
        table[key]=new,old
    return table


def train(trainer,table,ids,package,label):
    indices=[i for i in range(80) if 101+i//8 in ids]
    raw=bytearray()
    for m,s in [('clean',0),*((m,13513) for m in NOISE)]:
        records=vectors.prepared(table[SENSOR,m,s][1],None,False,package)
        for i in indices:raw.extend(bytes(records[i][1]))
    matrix=vectors.MATRIX();trace=(ct.c_double*120)()
    assert trainer.fit_capture((ct.c_char*len(raw)).from_buffer(raw),len(ids),matrix,trace)==1
    path=OUT/'training'/(label+'.bin')
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_bytes(bytes(matrix))
    return path,list(trace)


@lru_cache(maxsize=80)
def frames(old,tagged,package,mat,arm,cut):
    base=vectors.prepared(old,None,False,package)
    use_tags=payload(tagged)
    result={}
    for i,(wire,calibrated) in base.items():
        tag=use_tags[i]
        enabled=arm in ('half','full') and tag[4]==4 and tag[5]>=cut
        v=calibrated
        if arm=='pair':
            v=vectors.FEATURE.from_buffer_copy(calibrated)
            vectors.TOOLS.residual(v,vectors.load_matrix(mat))
        elif enabled:
            raw=vectors.FEATURE.from_buffer_copy(wire,8)
            v=vectors.FEATURE.from_buffer_copy(raw)
            vectors.TOOLS.residual(v,vectors.load_matrix(mat))
            if arm=='half':
                for j in range(512):
                    v[j]=raw[j]+.5*ct.c_float(v[j]-raw[j]).value
            vectors.TOOLS.residual(v,vectors.load_matrix(package))
        result[i]=calibrated,v
    return result


def branches(a,b):
    out=(ct.c_double*2)()
    vectors.TOOLS.branches(a,b,out)
    return tuple(out)


def expected(left,right,i,j,arm,db):
    a,x=left[i];b,y=right[j]
    t0,m0=branches(a,b)
    t,m=(t0,m0) if x is a and y is b else branches(x,y)
    use_m=min(m,m0) if arm in ('full','half') and t<=t0 else m
    w=.5 if db=='FVC2000_DB3_B' else .22
    return int(1000*(w*t+(1-w)*use_m)+.5),t0,m0,t,m,use_m


def keys(mode,seed,direction):
    cell=mode,seed
    return (('clean',0) if direction=='probe' else cell,('clean',0) if direction=='enroll' else cell)


def held_pairs(ids):
    return combinations([i for i in range(80) if 101+i//8 in ids],2)
