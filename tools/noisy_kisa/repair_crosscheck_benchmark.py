"""Time the frozen and deployed APIs sequentially on matching FVC2004 development inputs."""
from collections import defaultdict
from itertools import combinations
from math import ceil
from statistics import median
from time import perf_counter_ns
from goal_banks import DB, input_rows, read, save, sha
from noise_gate_screen import compare_raw, matcher
from repair_crosscheck_build import DLL, DIST, OUT, ROOT
from repair_crosscheck_inputs import EVEN_IDS, decoded, extract, extractor
from repair_crosscheck_validate import verify_final, wire

def statistics(ms):
    return dict(n=len(ms),median=median(ms),p95=sorted(ms)[ceil(len(ms)*.95)-1])

def main():
    verify_final()
    result=[];cost=[];frames=defaultdict(dict)
    db=DB[2]
    apis={arm:extractor(lib) for arm,lib in [('dist',DIST),('candidate',DLL)]}
    readers={arm:matcher(lib).KISA_Compare for arm,lib in [('dist',DIST),('candidate',DLL)]}
    hashes={r['tiff']:r['template'] for r in read(OUT/'dev-extraction.csv')}
    from hashlib import sha256
    for mode,seed in [('clean',0),('impulse',13217),('g40',13217)]:
        rows=[r for r in input_rows(db,mode,seed)[1] if int(r['finger']) in EVEN_IDS]
        warm=decoded(ROOT/rows[0]['path'])
        for lib in apis.values():extract(lib,warm,False)
        for i,row in enumerate(rows):
            path=ROOT/row['path'];assert sha(path)==row['tiff_sha256']
            image=decoded(path)
            for arm in (('dist','candidate') if i%2==0 else ('candidate','dist')):
                frame,ms=extract(apis[arm],image,i%2==1)
                if arm=='candidate':assert sha256(frame).hexdigest()==hashes[row['tiff_sha256']]
                frames[mode,arm][i]=wire(frame)
                result.append(dict(mode=mode,seed=seed,arm=arm,finger=row['finger'],shot=row['shot'],
                    bytes=len(frame),ms=ms))
        for arm in apis:
            z=frames[mode,arm]
            timing=[];func=readers[arm];pairs=list(combinations(range(len(z)),2))
            for i,j in pairs[:40]:compare_raw(func,z[i],z[j])
            for i,j in pairs:
                start=perf_counter_ns();compare_raw(func,z[i],z[j]);timing.append((perf_counter_ns()-start)/1000)
            cost.append(dict(mode=mode,arm=arm,operation='compare',unit='us',**statistics(timing)))
            cost.append(dict(mode=mode,arm=arm,operation='extract',unit='ms',
                **statistics([r['ms'] for r in result if (r['mode'],r['arm'])==(mode,arm)])))
    save(OUT/'benchmark-samples.csv',result);save(OUT/'benchmark.csv',cost)
    print('Matched sequential timings recorded',flush=True)

if __name__=='__main__':main()
