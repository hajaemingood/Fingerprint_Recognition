import ctypes as ct
import hashlib
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from common import *

def digest(data):
    return hashlib.sha256(data).hexdigest()

@lru_cache(None)
def deployed_cache():
    result={}
    for name in ('dev','final'):
        for r in read(PREV/(name+'-templates.csv')):
            assert (r['dll'],r['runtime'])==(LOCK['dll'],LOCK['runtime'])
            key=r['input_sha256']
            result[key]=(ORIGINAL.parent/'templates'/LOCK['dll']/(key+'.bin'),r['template_sha256'])
    previous=json.loads((OUT.parent/'fvc2004-repair-crosscheck-validation/frozen.json').read_text())['dll']
    for db in DB[:2]:
        for r in read(PREV/(db+'-template-regression.csv')):
            key=r['input_sha256']
            assert r['candidate_template']==r['release_template']
            result[key]=(ROOT/'build/fvc2004-repair-crosscheck-study/templates'/previous/(key+'.bin'),
                         r['candidate_template'])
    return result

class Bank:
    def __init__(self, path, use_release_cache=False):
        self.path=path
        self.hash=sha(path)
        self.api=extractor(path)
        self.compare=matcher(path).KISA_Compare
        self.directory=WORK/'templates'/self.hash
        self.directory.mkdir(parents=True,exist_ok=True)
        self.known=deployed_cache() if use_release_cache and self.hash==LOCK['dll'] else {}
        self.receipts={}

    def capture(self, r, force=False):
        key=r['tiff_sha256']
        src=ROOT/r['path']
        assert sha(src)==key
        dest=self.directory/(key+'.bin')
        receipt=dest.with_suffix('.sha256')
        if not force and key in self.known:
            p,expected=self.known[key]
            data=p.read_bytes()
            assert digest(data)==expected
            method='prior_verified_template'
        elif not force and dest.exists() and receipt.exists():
            data=dest.read_bytes()
            assert digest(data)==receipt.read_text()
            method='study_verified_template'
        else:
            image=decoded(src)
            data,ms=api_extract(self.api,image,int(r['shot'])%2==0)
            expected=self.known.get(key)
            if expected:assert digest(data)==expected[1]
            dest.write_bytes(data)
            receipt.write_text(digest(data))
            method='native_extraction'
        self.receipts[key]=dict(input_sha256=key,template_sha256=digest(data),bytes=len(data),
                                extractor=self.hash,source=method)
        return data

    def cell(self, db, mode, seed, force_first=False):
        _,rows=input_rows(db,mode,seed)
        assert [(int(r['finger']),int(r['shot'])) for r in rows]==[(finger(i),i%8+1) for i in range(80)]
        first=rows[0]['tiff_sha256']
        with ThreadPoolExecutor(max_workers=4) as pool:
            frames=list(pool.map(lambda r:self.capture(r,force_first and r['tiff_sha256']==first),rows))
        return frames

    def save_receipts(self, name):
        path=OUT/name
        previous={r['input_sha256']:r for r in read(path)} if path.exists() else {}
        for key,row in self.receipts.items():
            methods={row['source']}
            if key in previous:
                old=previous[key]
                assert old['extractor']==self.hash and old['template_sha256']==row['template_sha256']
                methods.update(old.get('observed_sources',old['source']).split('|'))
            row['observed_sources']='|'.join(sorted(methods))
        save_rows(name,self.receipts.values())

def score(bank, left, right=None):
    a=list(map(wire,left))
    b=a if right is None else list(map(wire,right))
    return {ij:compare_raw(bank.compare,a[ij[0]],b[ij[1]]) for ij in PAIRS}

def checked_active(arm):
    receipt=json.loads((OUT/f'build-{arm}.json').read_text())
    assert sha(BINARY)==receipt['dll'] and sha(BINARY.with_name('onnxruntime.dll'))==LOCK['runtime']
    assert receipt['protocol']==sha(OUT/'protocol.json')

def parity():
    checked_active('off')
    live=Bank(LIVE,True)
    off=Bank(BINARY,True)
    table=[]
    for db in DB:
        for mode,seed in [('clean',0),('g40',DEV[0])]:
            l=live.cell(db,mode,seed,True)
            b=off.cell(db,mode,seed,True)
            l_scores=score(live,l)
            assert score(off,b)==l_scores and l==b
            table.append(dict(db=db,mode=mode,seed=seed,pairs=len(l_scores),score_differences=0,
                              template_differences=0,dist=live.hash,off=off.hash))
            print('parity',db,mode,flush=True)
    save_rows('off-parity.csv',table)

if __name__=='__main__':
    parity()
