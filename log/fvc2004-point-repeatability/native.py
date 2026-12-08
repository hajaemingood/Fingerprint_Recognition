import ctypes as ct
from functools import lru_cache
from common import *

LIB=WORK/'measure.dll'
P=ct.c_void_p
def build():
    WORK.mkdir(parents=True,exist_ok=True)
    src=ROOT/'tools/noisy_kisa/mcc_probe.cpp'
    hashes={r['path']:r['sha256'] for r in read(MCC/'assets.csv')}
    for p in (src,ROOT/'src/feature/skeleton_minutiae.h',ROOT/'src/feature/median3.h',ROOT/'src/matching/minutiae_geometry.h'):
        assert sha(p)==hashes[str(p.relative_to(ROOT))]
    (WORK/'mcc_core.h').write_text(src.read_text().split('int main(int argc,char** argv)')[0])
    run('g++','-O3','-std=c++17','-shared','-static','-Wl,--no-insert-timestamp','-Iinclude','-Isrc','-Itools/fvc',
        '-I'+str(WORK),OUT/'measure.cpp',ROOT/'tools/noisy_kisa/projection_noise_math.cpp',
        ROOT/'src/matching/fingerprint_matcher.cpp','-o',LIB)

@lru_cache(None)
def helper():
    lib=ct.CDLL(str(LIB))
    for name,args,result in [('points',[P,P,P],ct.c_int),('cylinder',[P,ct.c_int,P,ct.c_ulonglong],P),
        ('releasePrint',[P],None),('local',[P,P,P],ct.c_double),('blocks',[P,P],None),
        ('residual',[P,P],None),('branches',[P,P,P],None)]:
        fun=getattr(lib,name);fun.argtypes=args;fun.restype=result
    return lib

class Capture:
    def __init__(self,r):
        self.key=r['tiff_sha256'];path=ROOT/r['path'];assert sha(path)==self.key
        _,pix=decoded(path)
        self.points=(ct.c_double*(36*6))();self.mask=(ct.c_ubyte*256)()
        self.n=helper().points(pix,self.points,self.mask)
        self.rows=[tuple(self.points[i*6:i*6+6]) for i in range(self.n)]
        self.prints={}

    def descriptor(self,indices):
        bits=sum(1<<k for k in indices)
        if bits not in self.prints:
            self.prints[bits]=helper().cylinder(self.points,self.n,self.mask,bits)
        return self.prints[bits]

    def close(self):
        for p in self.prints.values():helper().releasePrint(p)
        self.prints.clear()

def similarity(left,right):
    support=ct.c_int()
    val=helper().local(left,right,ct.byref(support))
    return val,support.value

if __name__=='__main__':build()
