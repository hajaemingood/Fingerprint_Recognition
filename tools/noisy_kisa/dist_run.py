"""Build isolated sensor ablations and score the actual export against dist."""
import csv
import gzip
import hashlib
import io
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from itertools import combinations
from statistics import mean
from time import perf_counter
from zipfile import ZipFile,ZIP_DEFLATED

from goal_banks import ALL,DB,DEV,EVEN,EXE,HEADER,K,LIBS,MODEL,NOISE,ODD,OUT as PRIOR,ROOT,TEST,bankpath,convert,input_rows,read,run,save,sha
from goal_score import calibrated_path,cells
from goal_verify import historical_metric

OUT=ROOT/'log/fvc-dist-study'
WORK=ROOT/'build/fvc-dist-study'
BUILD=WORK/'dll-build'
FROZEN=ROOT/'build/fvc-dist-final'
PROTOCOL=OUT/'protocol.json'
CFG=json.loads(PROTOCOL.read_text())
PRIMARY=cells(DEV)
ROT=[(f'rot{a}',0) for a in (-15,-10,-5,0,5,10,15)]
MODES=PRIMARY+ROT
digest=lru_cache(None)(sha)

@lru_cache(None)
def _version_hash(path,mtime,size):
    return sha(path)

def version_hash(path):
    st=path.stat()
    return _version_hash(path,st.st_mtime_ns,st.st_size)

def dump(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')

def build(arm,direction=False,quality=False,repair=False,guard=False):
    ref=ROOT/'build/release/CMakeCache.txt'
    keep=('FINGERPRINT_','CMAKE_CXX_COMPILER:','CMAKE_MAKE_PROGRAM:','CMAKE_BUILD_TYPE:')
    options={line.split(':',1)[0]:line.split('=',1)[1] for line in ref.read_text().splitlines()
             if line.startswith(keep) and '=' in line}
    options.update(BUILD_TESTING='OFF',FINGERPRINT_BUILD_GUI='OFF',FINGERPRINT_FUSION_SETTINGS='',
        FINGERPRINT_FVC2004_STABLE_ROI='OFF',FINGERPRINT_ADAPTIVE_MEDIAN='ON' if direction else 'OFF',
        FINGERPRINT_DIRECTIONAL_DENOISING='ON' if direction else 'OFF',
        FINGERPRINT_FVC2004_IMPULSE_REPAIR='ON' if repair else 'OFF',
        CMAKE_CXX_FLAGS=' '.join(x for x,on in [('-DFVC_DIST_QUALITY_GATE=1',quality),('-DFVC_DIST_TIP_GUARD=1',guard)] if on),
        CMAKE_SHARED_LINKER_FLAGS='-Wl,--no-insert-timestamp')
    cmake=ROOT/'build/dependencies/cmake/bin/cmake.exe'
    log=OUT/(arm+'-build.log')
    with log.open('w') as stream:
        run(cmake,'-S',ROOT,'-B',BUILD,'-G','MinGW Makefiles',*['-D'+k+'='+v for k,v in options.items()],stdout=stream)
        run(cmake,'--build',BUILD,'--target','IndustryAlgorithm','--parallel','4',stdout=stream)
    lib=BUILD/'IndustryAlgorithm.dll'
    info=dict(arm=arm,options=options,dll=sha(lib),runtime=sha(lib.with_name('onnxruntime.dll')),
              model=sha(MODEL),coefficients=sha(HEADER),protocol=sha(PROTOCOL),
              source_commit=run('git','rev-parse','HEAD',capture_output=True,text=True).stdout.strip())
    src=list((ROOT/'src').rglob('*.h'))+list((ROOT/'src').rglob('*.cpp'))+[ROOT/'CMakeLists.txt']
    archive=OUT/'build-sources.zip'
    with ZipFile(archive,'a',ZIP_DEFLATED) as z:
        known=set(z.namelist())
        for p in src:
            h=sha(p)
            info.setdefault('source_blobs',{})[str(p.relative_to(ROOT))]=h
            if h not in known:z.write(p,h);known.add(h)
    dump(OUT/(arm+'-build.json'),info)
    print('built',arm,info['dll'][:12],flush=True)
    return lib

def collect_bank(arm,lib,db,m,s,mask,force=False):
    p=WORK/'banks'/arm/f'{db}_{m}_{s}_{mask}.bank'
    p.parent.mkdir(parents=True,exist_ok=True)
    manifest,images=input_rows(db,m,s)
    images=[r for r in images if mask&(1<<(int(r['finger'])-101))]
    assert len(images)==8*mask.bit_count() and all(digest(ROOT/r['path'])==r['tiff_sha256'] for r in images)
    key=[version_hash(lib),version_hash(lib.with_name('onnxruntime.dll')),digest(manifest)]
    identity=[key,db,m,s,mask,digest(EXE),[r['tiff_sha256'] for r in images]]
    note=p.with_suffix('.json')
    if not force and note.exists() and p.exists():
        old=json.loads(note.read_text())
        if old['identity']==identity and old['sha256']==sha(p):return p
    src=None
    if not force and arm in ('release','current'):
        orig=bankpath(arm,db,m,s,mask)
        if orig.exists() and orig.with_suffix('.json').exists():
            old=json.loads(orig.with_suffix('.json').read_text())
            if old.get('identity',{}).get('assets')==key and sha(orig)==old['sha256']:
                src=orig
        if src is None and not m.startswith('rot'):
            for tag in (K/'cache').glob(f'*/{db}_{m}_{s}.bin.id'):
                if tag.read_text().split()[:3]==key and tag.with_suffix('').is_file():
                    src=tag.with_suffix('')
                    break
    tmp=p.with_suffix('.tmp')
    if src:
        if src.suffix=='.bin':tmp.write_bytes(convert(src,mask))
        else:shutil.copyfile(src,tmp)
    else:
        angle=int(m[3:]) if m.startswith('rot') else 0
        run(EXE,'extract',lib,(ROOT/images[0]['path']).parent,mask,angle,tmp,capture_output=True)
    assert tmp.stat().st_size==80*2056
    tmp.replace(p)
    dump(note,dict(identity=identity,sha256=sha(p),source=str(src.relative_to(ROOT)) if src else 'direct KISA extraction'))
    return p

def native(a,b,lib,db,matrix=None):
    matrix=matrix or calibrated_path(db,'package')
    raw=run(EXE,'score',a,b,matrix,lib,capture_output=True).stdout
    values={}
    for line in raw.splitlines():
        i,j,t,k,_,n=line.split(b',')
        t,k,n=float(t),float(k),int(n)
        w=.5 if db==DB[0] else .22
        assert int(1000*(w*t+(1-w)*k)+.5)==n,(db,i,j,'branch reconstruction')
        values[int(i),int(j)]=(n,t,k)
    return values

def archive_values(z,arm,db,m,s):
    data=z.read(f'{arm}/{db}/{m}-{s}-nn.csv')
    return {(8*(int(r['finger_a'])-101)+int(r['shot_a'])-1,8*(int(r['finger_b'])-101)+int(r['shot_b'])-1):
            int(r['kisa_milliscore']) for r in csv.DictReader(io.StringIO(data.decode()))}

def parity():
    assert sha(LIBS['release'])==CFG['reference_sha256']
    assets=[(ROOT/r['path'],r['sha256']) for r in read(ROOT/'log/fvc-large-study/protected.csv')]
    for p,h in assets:assert sha(p)==h,p
    save(OUT/'protected.csv',[dict(path=str(p.relative_to(ROOT)),sha256=h) for p,h in assets])
    lib=build('off')
    jobs=[(db,m,s) for db in DB for m,s in [('clean',0),('g40',10501)]]
    def inspect(job):
        db,m,s=job
        scores=[]
        banks=[]
        for arm,dll in [('release',LIBS['release']),('off',lib)]:
            p=collect_bank(arm,dll,db,m,s,ALL,force=True)
            scores.append({ij:v[0] for ij,v in native(p,p,dll,db).items()})
            banks.append(sha(p))
        with ZipFile(PRIOR/'native-pairs.zip') as z:old=archive_values(z,'release',db,m,s)
        assert scores[0]==scores[1]==old and len(old)==3160,(db,m)
        assert banks[0]==banks[1]
        return dict(db=db,mode=m,seed=s,pairs=len(old),score_mismatches=0,bank_sha256=banks[0],
                    release_dll=CFG['reference_sha256'],off_dll=sha(lib))
    with ThreadPoolExecutor(max_workers=3) as pool:
        save(OUT/'off-parity.csv',list(pool.map(inspect,jobs)))
    historical=[]
    metric=historical_metric()
    ref={(r['db'],r['mode'],int(r['seed'])):r for r in read(PRIOR/'final-cells.csv')
         if (r['arm'],r['orientation'],r['split'])==('release','nn','all-10')}
    with ZipFile(PRIOR/'native-pairs.zip') as z:
        for (db,m,s),r in ref.items():
            scores=archive_values(z,'release',db,m,s)
            assert set(scores)==set(combinations(range(80),2))
            st=metric(scores,'full',round(1000*float(r['fixed_cutoff'])))
            assert all(abs(v-float(r[k]))<1e-9 for k,v in st.items())
            historical.append(dict(db=db,mode=m,seed=s,source='archived dist KISA, reaggregated',**st))
    assert len(historical)==93
    save(OUT/'dist-historical.csv',historical)
    print('matched 18,960 paired scores and reaggregated 93 cells',flush=True)

def jobs_for(arm,lib,db,modes=MODES,mask=EVEN):
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda c:collect_bank(arm,lib,db,*c,mask),modes))

if __name__=='__main__':
    if sys.argv[1:]!=['parity']:raise SystemExit('use parity')
    parity()
