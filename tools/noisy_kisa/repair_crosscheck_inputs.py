"""Run the public extraction API on hash-verified TIFFs and persist variable-length templates."""
import ctypes as ct
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from time import perf_counter
from goal_banks import DB, DEV, TEST, NOISE, input_rows, save, read, run, sha
from repair_crosscheck_build import CODE, DIST, DLL, OUT, ROOT, WORK

HELPER = WORK/'read-gray.dll'
EVEN_IDS = set(range(102,111,2))

def setup():
    run('g++','-shared','-std=c++17','-O2','-Wl,--no-insert-timestamp','-Iinclude','-Itools/fvc',
        CODE/'repair_crosscheck_pixels.cpp',ROOT/'tools/fvc/tiff_image.cpp',
        '-lwindowscodecs','-lole32','-luuid','-o',HELPER)

def scenarios(seeds):
    return [('clean',0)]+[(m,s) for s in seeds for m in NOISE]

@lru_cache(None)
def loader():
    lib=ct.CDLL(str(HELPER))
    lib.readGray.argtypes=[ct.c_wchar_p,ct.c_void_p,ct.c_int]
    return lib

@lru_cache(None)
def extractor(path):
    lib=ct.CDLL(str(path))
    for api in (lib.KISA_Attempt,lib.KISA_Enroll):
        api.argtypes=[ct.c_int]+[ct.c_void_p]*5
    return lib

def decoded(path):
    pixels=ct.create_string_buffer(640*480)
    typ=loader().readGray(str(path),pixels,len(pixels))
    assert typ, path
    return typ,pixels

def extract(lib, image, attempt):
    typ,pixels=image
    output=ct.create_string_buffer(1_000_000)
    size=ct.c_int();error=ct.c_int();message=ct.create_string_buffer(256)
    func=lib.KISA_Attempt if attempt else lib.KISA_Enroll
    start=perf_counter()
    ok=func(typ,pixels,output,ct.byref(size),ct.byref(error),message)
    ms=(perf_counter()-start)*1000
    assert ok==1 and error.value==0 and size.value in (2056,2064,4120),message.value
    return output.raw[:size.value],ms

def fresh(stage):
    sha_dll=sha(DLL);sha_runtime=sha(DLL.with_name('onnxruntime.dll'))
    if stage=='final':
        freeze=json.loads((OUT/'frozen.json').read_text())
        assert sha(DLL)==freeze['dll'] and sha(OUT/'protocol.json')==freeze['protocol_sha256']
    seeds=DEV if stage=='dev' else TEST
    dbs=(DB[2],) if stage=='dev' else DB
    table={}
    for db in dbs:
        for mode,seed in scenarios(seeds):
            _,rows=input_rows(db,mode,seed)
            for row in rows:
                if stage=='dev' and int(row['finger']) not in EVEN_IDS:continue
                p=ROOT/row['path'];key=row['tiff_sha256']
                assert sha(p)==key,p
                table.setdefault(key,(db,mode,seed,row,p))
    folder=WORK/'templates'/sha(DLL);folder.mkdir(parents=True,exist_ok=True)
    # Reuse only frames with prior validated receipts and the same extractor/runtime.
    from hashlib import sha256
    old={}
    for name in ('dev','final'):
        p=OUT/(name+'-extraction.csv')
        if p.exists():
            for r in read(p):
                if r['dll']==sha_dll and r['runtime']==sha_runtime:old[r['tiff']]=r
    lib=extractor(DLL)
    def one(item):
        k,(db,m,s,row,p)=item
        dest=folder/(k+'.bin')
        if k in old and dest.exists() and sha(dest)==old[k]['template']:return old[k]
        im=decoded(p);attempt=int(row['shot'])%2==0
        raw,ms=extract(lib,im,attempt)
        both=int(row['shot'])==1 and int(row['finger']) in (101,102)
        if both:assert extract(lib,im,not attempt)[0]==raw
        tmp=dest.with_suffix('.tmp');tmp.write_bytes(raw);tmp.replace(dest)
        return dict(db=db,mode=m,seed=s,finger=row['finger'],shot=row['shot'],tiff=k,
            template=sha256(raw).hexdigest(),size=len(raw),dll=sha_dll,runtime=sha_runtime,
            role='attempt' if attempt else 'enroll',verified_both_roles=int(both),extraction_ms=ms)
    records=[]
    with ThreadPoolExecutor(max_workers=5) as pool:
        for record in pool.map(one,table.items()):
            records.append(record)
            if len(records)%250==0:print(stage,len(records),'/',len(table),flush=True)
    save(OUT/(stage+'-extraction.csv'),records)
    print(stage,len(records),'unique TIFFs',flush=True)

if __name__=='__main__':
    {'setup':setup,'dev':lambda:fresh('dev'),'final':lambda:fresh('final')}[sys.argv[1]]()
