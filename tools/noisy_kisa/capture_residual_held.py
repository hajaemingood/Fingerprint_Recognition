"""Run the frozen extractor and matcher from the input TIFFs on all held primary cells."""
import hashlib
import struct
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

from capture_residual_build import CFG,DB,FINAL,GATE,OUT,ROOT,WORK,banks,read,save,sha
from capture_residual_freeze import frozen
from capture_residual_math import held_pairs
from goal_banks import ALL,ODD,TEST
from goal_score import cells
from noise_gate_screen import compare_raw,matcher,payload


def direct():
    lock=frozen();banks.WORK=WORK
    references={(r['db'],r['mode'],int(r['seed'])):r for r in read(GATE/'final-inputs.csv') if int(r['mask'])==ALL}
    dll=matcher(FINAL);start=perf_counter()
    def job(key):
        db,m,s=key
        ref=references[key]
        column='bank' if lock['arm']=='half' else 'original'
        p=ROOT/ref[column]
        assert sha(p)==ref['sha256' if column=='bank' else 'original_sha256']
        bank=banks.collect_bank('fresh-held-'+lock['dll'][:16],FINAL,db,m,s,ODD)
        actual,old=payload(bank),payload(p)
        assert len(actual)==40 and all(bytes(v)==bytes(old[i]) for i,v in actual.items())
        h=hashlib.sha256()
        for i,j in held_pairs(CFG['held_ids']):
            h.update(struct.pack('<BBH',i,j,compare_raw(dll.KISA_Compare,actual[i],actual[j])))
        return dict(db=db,mode=m,seed=s,images=40,pairs=780,template_differences=0,path=str(bank.relative_to(ROOT)),
                    template_sha256=sha(bank),score_sha256=h.hexdigest(),input_receipt=sha(bank.with_suffix('.json')))
    jobs=[(db,m,s) for m,s in cells(TEST) for db in DB]
    rows=[]
    with ThreadPoolExecutor(3) as pool:
        for r in pool.map(job,jobs):
            rows.append(r)
            if len(rows)%12==0:print('direct held',len(rows),'/',len(jobs),flush=True)
    save(OUT/'direct-held.csv',rows)
    save(OUT/'direct-held-timing.csv',[dict(seconds=perf_counter()-start,cells=len(rows),images=40*len(rows),pairs=780*len(rows))])


if __name__=='__main__':direct()
