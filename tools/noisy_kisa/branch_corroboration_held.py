"""Independent end-to-end check of all held package pairs with fresh image extraction."""
import ctypes as ct
import hashlib
import struct
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

from branch_corroboration_native import DATABASES,FINAL,GATE,OUT,ROOT,WORK,data,read,save,sha
from goal_banks import ALL,EXE,ODD,TEST,input_rows,run
from goal_score import cells
from noise_gate_screen import compare_raw,matcher


def verify():
    lock=data(OUT/'frozen.json')
    assert sha(FINAL)==lock['dll'] and sha(FINAL.with_name('onnxruntime.dll'))==lock['runtime']
    ref={(r['db'],r['mode'],int(r['seed'])):r for r in read(GATE/'final-inputs.csv') if int(r['mask'])==ALL}
    perm=[i for i in range(80) if ODD & (1<<(i//8))]
    dll=matcher(FINAL)
    def measure(job):
        start=time.perf_counter()
        db,m,s=job
        manifest,images=input_rows(db,m,s)
        selected=[images[i] for i in perm]
        assert len(selected)==40 and all(sha(ROOT/r['path'])==r['tiff_sha256'] for r in selected)
        old=ROOT/ref[job]['bank']
        assert sha(old)==ref[job]['sha256']
        expected=old.read_bytes()
        with tempfile.TemporaryDirectory(prefix='held-',dir=WORK) as folder:
            p=Path(folder)/'templates.bank'
            run(EXE,'extract',FINAL,(ROOT/selected[0]['path']).parent,ODD,0,p,capture_output=True)
            bank=p.read_bytes()
        assert len(bank)==80*2056
        frames={}
        for i in perm:
            offset=i*2056
            raw=bank[offset:offset+2056]
            assert raw==expected[offset:offset+2056]
            frames[i]=(ct.c_ubyte*2056).from_buffer_copy(raw)
        digest=hashlib.sha256()
        for i,j in combinations(perm,2):
            value=compare_raw(dll.KISA_Compare,frames[i],frames[j])
            digest.update(struct.pack('<BBH',i,j,value))
        return dict(db=db,mode=m,seed=s,images=40,pairs=780,template_differences=0,
            score_sha256=digest.hexdigest(),manifest_sha256=sha(manifest),
            template_sha256=hashlib.sha256(bank).hexdigest(),seconds=time.perf_counter()-start)
    jobs=[(db,m,s) for m,s in cells(TEST) for db in DATABASES]
    start=time.perf_counter();rows=[]
    with ThreadPoolExecutor(3) as pool:
        for r in pool.map(measure,jobs):
            rows.append(r)
            if len(rows)%12==0:print('direct held cells',len(rows),'of',len(jobs),flush=True)
    assert len(rows)==93 and sum(r['pairs'] for r in rows)==72540
    save(OUT/'direct-held.csv',rows)
    save(OUT/'direct-held-timing.csv',[dict(cells=93,images=3720,pairs=72540,seconds=time.perf_counter()-start,workers=3)])


if __name__=='__main__':verify()
