"""Sequential, interleaved latency measurement on the same development captures."""
from collections import defaultdict
from itertools import combinations
from math import ceil
from statistics import median
from time import perf_counter_ns
from acquire import CFG,DB,DIST,OUT,ROOT,compare_raw,decoded,extractor,input_rows,matcher,save,sha,wire
from build import DLL
from native_check import api_extract,dev_inputs
from goal_banks import DB as DATABASES

def cross_sensor(apis,compare):
    rows=[]
    for m,s in [('clean',0),('impulse',13217)]:
        frames={}
        for db in DATABASES:
            records=[r for r in input_rows(db,m,s)[1] if int(r['finger']) in CFG['ids'] and int(r['shot'])==1]
            for arm,api in apis.items():
                frames[arm,db]=[]
                for row in records:
                    path=ROOT/row['path'];assert sha(path)==row['tiff_sha256']
                    frame,_=api_extract(api,decoded(path),False)
                    frames[arm,db].append(wire(frame))
        for db in DATABASES:
            if db==DB:continue
            matches=0
            for i in range(5):
                for j in range(5):
                    for left,right in ((db,DB),(DB,db)):
                        old=compare_raw(compare['dist'],frames['dist',left][i],frames['dist',right][j])
                        new=compare_raw(compare['candidate'],frames['candidate',left][i],frames['candidate',right][j])
                        assert old==new
                        matches+=1
            rows.append(dict(mode=m,seed=s,sensor_a=db,sensor_b=DB,directed_pairs=matches,score_differences=0))
    save(OUT/'cross-sensor.csv',rows)

def main():
    apis={name:extractor(path) for name,path in [('dist',DIST),('candidate',DLL)]}
    compare={name:matcher(path).KISA_Compare for name,path in [('dist',DIST),('candidate',DLL)]}
    rows=[]
    def stats(mode,name,op,unit,values):
        rows.append(dict(mode=mode,arm=name,operation=op,unit=unit,n=len(values),
                         median=median(values),p95=sorted(values)[ceil(.95*len(values))-1]))
    for m,s in [('clean',0),('impulse',13217),('g40',13217)]:
        frames=defaultdict(list);latency=defaultdict(list);sizes=defaultdict(list)
        # Two shots of each of the five development fingers per condition.
        records=[r for r in dev_inputs(m,s) if int(r['shot']) in (1,2)]
        for name,api in apis.items():api_extract(api,decoded(ROOT/records[0]['path']),True)
        for k,r in enumerate(records):
            path=ROOT/r['path'];assert sha(path)==r['tiff_sha256']
            im=decoded(path)
            for name in (('dist','candidate') if k%2==0 else ('candidate','dist')):
                frame,ms=api_extract(apis[name],im,k%2==1)
                frames[name].append(wire(frame));latency[name].append(ms);sizes[name].append(len(frame))
        for name in apis:
            comparisons=list(combinations(frames[name],2))
            for a,b in comparisons:compare_raw(compare[name],a,b)
            samples=[]
            for _ in range(5):
                for a,b in comparisons:
                    start=perf_counter_ns();compare_raw(compare[name],a,b)
                    samples.append((perf_counter_ns()-start)/1000)
            stats(m,name,'extraction','ms',latency[name]);stats(m,name,'comparison','us',samples)
            stats(m,name,'template','bytes',sizes[name])
    save(OUT/'benchmark.csv',rows)
    cross_sensor(apis,compare)

if __name__=='__main__':main()
