"""Check the two native views, score the development folds and freeze the final build."""
import csv
import ctypes as ct
import gzip
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from itertools import combinations
from time import perf_counter
import sys
from acquire import CFG,CELLS,DB,DIST,HISTORY,OUT,ROOT,Frames,compare_raw,decoded,extractor,finger,input_rows,matcher,read,save,sha,wire
from build import BUILD,DLL,WORK,make
from develop import calibrated
from goal_banks import run

def built():
    record=json.loads((OUT/'build.json').read_text())
    assert record['dll']==sha(DLL) and record['baseline']==sha(DIST)
    assert record['runtime']==sha(DLL.with_name('onnxruntime.dll'))==sha(DIST.with_name('onnxruntime.dll'))
    assert record['decision_sha256']==sha(OUT/'decision.json') and record['protocol']==sha(OUT/'protocol.json')
    return record

def api_extract(api, image, attempt):
    kind,pixels=image
    buf=ct.create_string_buffer(1_000_000)
    size=ct.c_int();err=ct.c_int();message=ct.create_string_buffer(256)
    fn=api.KISA_Attempt if attempt else api.KISA_Enroll
    start=perf_counter()
    ok=fn(kind,pixels,buf,ct.byref(size),ct.byref(err),message)
    elapsed=(perf_counter()-start)*1000
    assert ok and not err.value and 0<size.value<=len(buf),message.value
    return buf.raw[:size.value],elapsed

def parts(frame):
    assert frame[:6]==b'DPMR\x01\x03' and all(n in (1,2) for n in frame[6:8])
    pos=16+2056*frame[6]
    a,b=frame[8:pos],frame[pos:]
    for n,v in zip(frame[6:8],(a,b)):
        assert len(v)==8+2056*n and v[:8]==b'DPRC\x01\x03'+bytes((n,0))
    return a,b

class Inputs:
    def __init__(self,record):
        self.rec=record
        self.folder=WORK/'templates'/record['dll']
        self.folder.mkdir(parents=True,exist_ok=True)
        self.api=extractor(DLL)

    def capture(self, rows, stage):
        table={}
        for row in rows:
            path=ROOT/row['path'];key=row['tiff_sha256']
            assert sha(path)==key
            table.setdefault(key,(path,int(row['shot'])))
        known={}
        for name in ('dev',stage):
            p=OUT/(name+'-templates.csv')
            if p.exists():
                known.update({r['input_sha256']:r for r in read(p)
                    if r['dll']==self.rec['dll'] and r['runtime']==self.rec['runtime']})
        def one(item):
            key,(path,shot)=item
            dest=self.folder/(key+'.bin')
            if key in known and dest.exists() and sha(dest)==known[key]['template_sha256']:
                return known[key]
            frame,ms=api_extract(self.api,decoded(path),shot%2==0)
            a,b=parts(frame)
            dest.write_bytes(frame)
            return dict(input_sha256=key,template_sha256=sha(dest),original_sha256=hashlib.sha256(a).hexdigest(),
                mirror_sha256=hashlib.sha256(b).hexdigest(),size=len(frame),dll=self.rec['dll'],runtime=self.rec['runtime'],ms=ms)
        receipt=[]
        with ThreadPoolExecutor(max_workers=4) as workers:
            for record in workers.map(one,table.items()):
                receipt.append(record)
                if len(receipt)%200==0:print(stage,'candidate templates',len(receipt),'/',len(table),flush=True)
        save(OUT/(stage+'-templates.csv'),receipt)
        return {r['input_sha256']:r for r in receipt}

    def load(self,rows,receipts):
        frames={}
        for r in rows:
            key=r['tiff_sha256'];path=self.folder/(key+'.bin')
            assert sha(path)==receipts[key]['template_sha256']
            frames[(int(r['finger'])-101)*8+int(r['shot'])-1]=wire(path.read_bytes())
        return frames

def dev_inputs(m,s):
    return [r for r in input_rows(DB,m,s)[1] if int(r['finger']) in CFG['ids']]

def rejected(func,a,b):
    result=ct.c_double();err=ct.c_int();message=ct.create_string_buffer(256)
    return func(a,b,ct.byref(result),ct.byref(err),message),err.value

def acquire_dev():
    rec=built()
    inputs=Inputs(rec)
    receipts=inputs.capture((r for m,s in CELLS for r in dev_inputs(m,s)),'dev')
    base=Frames('dev')
    mirrors={r['tiff_sha256']:r for r in read(OUT/'extraction.csv')}
    with gzip.open(OUT/'native-pairs.csv.gz','rt') as stream:
        expected={(r['mode'],int(r['seed']),int(r['i']),int(r['j'])):(int(r['release']),int(r['reflected'])) for r in csv.DictReader(stream)}
    proc=matcher(DLL).KISA_Compare
    oldproc=matcher(DIST).KISA_Compare
    rows=[]
    for m,s in CELLS:
        subset=dev_inputs(m,s)
        old,_=base.load(DB,m,s);new=inputs.load(subset,receipts)
        for r in subset:
            key=r['tiff_sha256'];i=(int(r['finger'])-101)*8+int(r['shot'])-1
            assert receipts[key]['original_sha256']==hashlib.sha256(bytes(old[i])).hexdigest()
            assert receipts[key]['mirror_sha256']==mirrors[key]['template_sha256']
        for i,j in combinations(sorted(new),2):
            raw,mirror=expected[m,s,i,j]
            assert compare_raw(proc,new[i],new[j])==calibrated(raw,(mirror-raw)*.25,rec['offset'])
            assert compare_raw(proc,old[i],new[j])==compare_raw(proc,new[i],old[j])==raw
            assert rejected(oldproc,new[i],old[j])==(0,4)
        rows.append(dict(mode=m,seed=s,pairs=780,candidate_offline_differences=0,old_new_differences=0,
                         new_old_differences=0,old_reader_rejected=780))
    save(OUT/'dev-native.csv',rows)

def fold(offset):
    rec=built()
    scores=matcher(BUILD/'IndustryAlgorithm.dll').KISA_Compare
    indices={(int(r['held_a']),int(r['held_b'])) for r in read(OUT/'folds.csv') if int(r['reflection_offset'])==offset}
    inputs=Inputs(rec);receipts={r['input_sha256']:r for r in read(OUT/'dev-templates.csv')}
    @lru_cache(None)
    def values(m,s):return inputs.load(dev_inputs(m,s),receipts)
    count=0
    with gzip.open(OUT/'development-pairs.csv.gz','rt') as stream:
        for r in csv.DictReader(stream):
            if (int(r['held_a']),int(r['held_b'])) not in indices:continue
            frames=values(r['mode'],int(r['seed']))
            i=(int(r['finger_a'])-101)*8+int(r['shot_a'])-1
            j=(int(r['finger_b'])-101)*8+int(r['shot_b'])-1
            assert compare_raw(scores,frames[i],frames[j])==int(r['reflection'])
            count+=1
    assert count==1560*len(indices)
    print('Public API offset',offset,'verified',count,flush=True)

def freeze():
    rec=built()
    acquire_dev()
    rows=[]
    offsets=[int(r['reflection_offset']) for r in read(OUT/'folds.csv')]
    for offset in sorted(set(offsets)):
        dll=make(offset)
        run(sys.executable,'-B','-u',__file__,'fold',offset)
        rows.append(dict(offset=offset,dll_sha256=sha(dll),pairs=offsets.count(offset)*1560,score_differences=0))
    assert sum(r['pairs'] for r in rows)==15600
    assert sha(make(rec['offset']))==rec['dll']
    save(OUT/'native-fold-parity.csv',rows)
    old=json.loads((HISTORY/'frozen.json').read_text())
    assert old['thresholds'][DB]==rec['fixed']
    locked=dict(**rec,thresholds=old['thresholds'],development_pairs=15600,fold_differences=0,
                fixed_development_differences=0,parity_hash=sha(OUT/'native-fold-parity.csv'))
    dest=OUT/'frozen.json'
    if dest.exists():assert json.loads(dest.read_text())==locked
    else:dest.write_text(json.dumps(locked,indent=2))
    print('Frozen after actual development verification',rec['dll'],flush=True)

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='fold':fold(int(sys.argv[2]))
    else:freeze()
