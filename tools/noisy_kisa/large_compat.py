"""Exercise the proposed reader with real v3 enrollments and the unchanged baseline DLL."""
import ctypes
from itertools import combinations
from statistics import mean
from time import perf_counter

from goal_banks import DB,DEV,EVEN,LIBS,ROOT,bankpath,batch,read,save,sha
from goal_score import pairs
from goal_score import metrics,rule,scored
from large_inputs import BANKS,OUT,PRIMARY,EXE,paths

SIZE=2056

def encode(template,payload,sensor):
    if template[:8]!=b'DPTM'+bytes([3,sensor,0,2]):raise ValueError('Invalid v3 prefix')
    if sensor==1:
        if payload:raise ValueError('Unexpected FVC2000 extension')
        return template
    if len(payload)!={2:4,3:4156}[sensor]:raise ValueError('Wrong extension size')
    return template[:4]+bytes([4])+template[5:]+payload

def decode(template):
    version,sensor=template[4:6]
    if version==3 and len(template)==SIZE:return template,b''
    if version==4 and sensor in (2,3) and len(template)==SIZE+{2:4,3:4156}[sensor]:
        base=template[:4]+bytes([3])+template[5:SIZE]
        if base[:8]!=b'DPTM'+bytes([3,sensor,0,2]):raise ValueError('Invalid extension prefix')
        return base,template[SIZE:]
    raise ValueError('Unsupported template')

def main():
    dll=ctypes.CDLL(str(LIBS['current']),winmode=0x900)
    fn=dll.KISA_Compare
    fn.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.POINTER(ctypes.c_double),
                 ctypes.POINTER(ctypes.c_int),ctypes.c_void_p]
    def score(a,b):
        value=ctypes.c_double();err=ctypes.c_int();msg=ctypes.create_string_buffer(256)
        if fn(a,b,ctypes.byref(value),ctypes.byref(err),msg)!=1 or err.value:raise ValueError(msg.value)
        return round(value.value*1000)
    out=[]
    regression=[]
    for sensor,db in enumerate(DB,1):
        entries=PRIMARY if sensor==1 else [('clean',0),('g40',DEV[0])]
        batch([('current',db,m,s,EVEN) for m,s in entries])
        fixed=round(1000*metrics(scored(pairs('current',db,'clean',0,EVEN,'nn',native='current'),
                                        rule(db),native=True),EVEN)['eer_cutoff'])
        for mode,seed in entries:
            base=bankpath('current',db,mode,seed,EVEN).read_bytes()
            p=BANKS/f'{db}-{mode}-{seed}-{EVEN}.bin'
            aux=p.read_bytes() if sensor!=1 else b''
            indices=[i for i in range(80) if EVEN&(1<<(i//8))]
            size=len(aux)//len(indices)
            original={i:base[i*SIZE:(i+1)*SIZE] for i in indices}
            extended={i:encode(original[i],aux[k*size:(k+1)*size],sensor) for k,i in enumerate(indices)}
            for k,i in enumerate(indices):
                assert decode(extended[i])==(original[i],aux[k*size:(k+1)*size])
            ref={(i,j):n for i,j,_,_,_,n in pairs('current',db,mode,seed,EVEN,'nn',native='current')}
            timings=[]
            points=[]
            for i,j in combinations(indices,2):
                a,x=decode(extended[i]);b,y=decode(extended[j])
                start=perf_counter()
                first=score(original[i],b)
                timings.append(perf_counter()-start)
                assert first==score(a,original[j])==ref[i,j]
                points.append((i,j,first,0,0))
                if sensor==1:assert original[i]==extended[i] and original[j]==extended[j]
            out.append(dict(db=db,mode=mode,seed=seed,split='development',sensor=sensor,legacy_bytes=SIZE,
                proposed_bytes=SIZE+size,identical_mixed_scores_per_direction=len(ref),
                mismatches=0,reference='actual current KISA / cached bank, identical v3 base and section',
                legacy_kisa_us=1e6*mean(timings)))
            if sensor==1:
                st=metrics(points,EVEN,fixed)
                for k in ('genuine_texture','genuine_minutiae'):del st[k]
                regression.append(dict(db=db,mode=mode,seed=seed,orientation='nn',split='development-regression',
                     angle=0,threshold_source='current packaged DLL on five development original IDs; descriptive',
                     identical_templates=len(indices),identical_scores=len(ref),**st))
    save(OUT/'template-compatibility.csv',out)
    save(OUT/'fvc2000-regression.csv',regression)
    print('Template round trip and real legacy-gallery comparisons verified',sum(r['identical_mixed_scores_per_direction'] for r in out))
if __name__=='__main__':main()
