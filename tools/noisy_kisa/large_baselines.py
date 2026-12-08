"""Lock protected assets and verify existing measurements without overwriting prior reports."""
from concurrent.futures import ThreadPoolExecutor
import csv
import io
import json
from itertools import combinations
from functools import lru_cache
from statistics import mean
from time import perf_counter
from zipfile import ZipFile

from goal_banks import ALL, DB, K, LIBS, NOISE, OUT as PRIOR, ROOT, TEST, bankpath, input_rows, read, save, sha
from goal_baseline_spot import measure
from goal_verify import historical_metric

OUT = ROOT/'log/fvc-large-study'

def protected():
    hashes = {r['path']:r['actual_sha256'] for r in read(PRIOR/'verified-assets.csv')}
    for path,digest in hashes.items():
        assert sha(ROOT/path)==digest, path
    save(OUT/'protected.csv',[dict(path=p,sha256=h) for p,h in hashes.items()])

def historical():
    digest=lru_cache(None)(sha)
    provenance={(r['arm'],r['db'],r['mode'],int(r['seed'])):r for r in read(PRIOR/'score-provenance.csv') if r['orientation']=='nn'}
    metric = historical_metric()
    rows = [r for r in read(PRIOR/'final-cells.csv') if r['orientation']=='nn']
    results = []
    complete = set(combinations(range(80),2))
    with ZipFile(PRIOR/'native-pairs.zip') as z:
        for r in rows:
            arm,db,mode,seed = r['arm'],r['db'],r['mode'],int(r['seed'])
            entry=f'{arm}/{db}/{mode}-{seed}-nn.csv'
            raw=csv.DictReader(io.StringIO(z.read(entry).decode()))
            scores={(8*(int(s['finger_a'])-101)+int(s['shot_a'])-1,
                     8*(int(s['finger_b'])-101)+int(s['shot_b'])-1):int(s['kisa_milliscore']) for s in raw}
            held=r['split']!='all-10'
            expected={ij for ij in complete if all((k//8)%2==0 for k in ij)} if arm.endswith('held-adapter') else complete
            assert set(scores)==expected
            stats=metric(scores,0 if held else 'full',round(float(r['fixed_cutoff'])*1000))
            assert all(abs(v-float(r[k]))<1e-9 for k,v in stats.items()),(entry,r['split'],stats)
            extractor=arm.removesuffix('-held-adapter')
            p=bankpath(extractor,db,mode,seed,ALL)
            receipt=json.loads(p.with_suffix('.json').read_text())
            assert digest(p)==receipt['sha256']
            manifest,images=input_rows(db,mode,seed)
            key=[digest(LIBS[extractor]),digest(LIBS[extractor].with_name('onnxruntime.dll')),digest(manifest)]
            assert all(digest(ROOT/im['path'])==im['tiff_sha256'] for im in images)
            prov=provenance[extractor,db,mode,seed]
            assert (prov['dll_sha256'],prov['template_sha256'],prov['matcher'])==(key[0],receipt['sha256'],'direct KISA_Compare')
            if 'identity' in receipt:
                assert key==receipt['identity']['assets']
            else:
                assert key[0]==receipt['dll_sha256'] and key[2]==receipt['manifest_sha256']
            results.append(dict(**r,source='archived KISA pairs reaggregated',entry=entry))
    save(OUT/'historical-cells.csv',results)
    summary=[]
    for arm,split in sorted({(r['arm'],r['split']) for r in results}):
        subset=[r for r in results if (r['arm'],r['split'])==(arm,split)]
        agg=[]
        for db in DB:
            records=[r for r in subset if r['db']==db]
            assert len(records)==31
            clean=next(float(r['eer_pct']) for r in records if r['mode']=='clean')
            noise=mean(mean(float(r['eer_pct']) for r in records if r['mode']==m) for m in NOISE)
            agg.append(dict(arm=arm,split=split,db=db,clean=clean,noise=noise))
        summary.extend(agg+[dict(arm=arm,split=split,db='macro',clean=mean(r['clean'] for r in agg),
                                 noise=mean(r['noise'] for r in agg))])
    save(OUT/'historical-summary.csv',summary)
    b=next(r for r in summary if (r['arm'],r['split'],r['db'])==('current','all-10','macro'))
    assert round(b['clean'],3)==1.032 and round(b['noise'],3)==2.297

def main():
    protected()
    start=perf_counter()
    jobs=[(arm,db,m,s) for arm in ('release','current') for db in DB for m,s in [('clean',0),('g40',10501)]]
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows=list(pool.map(measure,jobs))
    save(OUT/'fresh-baselines.csv',rows)
    print('Fresh baseline verification',len(rows),'cells',perf_counter()-start,flush=True)
    historical()

if __name__=='__main__':
    import sys
    if sys.argv[1:]==['aggregate']: historical()
    else: main()
