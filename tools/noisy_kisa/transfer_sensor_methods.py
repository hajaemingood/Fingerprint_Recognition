"""Apply the deployment's sensor-1 weights and sensor-2 denoising separately to sensor 3."""
import csv
import gzip
import io
import math
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from statistics import mean, median

from dist_screen import counts
from goal_banks import DB as SENSORS, input_rows, read, run, save, sha
from mcc_inputs import CFG, DB, DIST, IDS, OUT as SOURCE, PRIMARY, ROOT

OUT=ROOT/'log/fvc2004-eer-analysis'
WORK=ROOT/'build/fvc2004-sensor-transfer'
EXE=WORK/'transfer-filter.exe'


def probe(db,mode,seed,method):
    _,images=input_rows(db,mode,seed)
    lines=[]
    for r in sorted(images,key=lambda r:(int(r['finger']),int(r['shot']))):
        finger,shot=int(r['finger']),int(r['shot'])
        if finger not in IDS:
            continue
        path=ROOT/r['path']
        assert sha(path)==r['tiff_sha256']
        lines.append(f'{(finger-101)*8+shot-1} {path}\n')
    assert len(lines)==40
    return run(EXE,DIST,method,input=''.join(lines),text=True,capture_output=True)


def extract_and_score(job):
    mode,seed,method=job
    proc=probe(DB,mode,seed,method)
    scores={(int(r['i']),int(r['j'])):int(r['score']) for r in csv.DictReader(io.StringIO(proc.stdout))}
    assert len(scores)==780
    gated,changed=map(int,proc.stderr.strip().splitlines()[-1].split(','))
    return scores,dict(mode=mode,seed=seed,method=method,images=40,directional_gate_on=gated,
                       direction_changed_image=changed)


def image_stats():
    originals=[]; noisy=[]
    for db in SENSORS:
        measurements=list(csv.DictReader(io.StringIO(probe(db,'clean',0,'stats').stdout)))
        assert len(measurements)==40
        originals.append(dict(db=db,development_originals=40,
            mean_pct_exact_black=mean(float(r['black_pct']) for r in measurements),
            mean_pct_exact_white=mean(float(r['white_pct']) for r in measurements)))
    for db in SENSORS[1:]:
        for seed in CFG['development_noise_seeds']:
            values=[float(r['residual']) for r in csv.DictReader(io.StringIO(probe(db,'g40',seed,'stats').stdout))]
            assert len(values)==40
            noisy.append(dict(db=db,seed=seed,mode='g40',captures=40,min=min(values),median=median(values),
                              max=max(values),cutoff=21.09145,gate_on=sum(v>=21.09145 for v in values)))
    save(OUT/'development-intensity.csv',originals)
    save(OUT/'g40-filter-residual.csv',noisy)


def main():
    assert sha(DIST)==CFG['baseline']
    path=SOURCE/'development-pairs.csv.gz'
    assert sha(path)==read(SOURCE/'archives.csv')[0]['sha256']
    WORK.mkdir(parents=True,exist_ok=True)
    run('g++','-std=c++17','-O3','-Wl,--no-insert-timestamp','-Iinclude','-Isrc','-Itools/fvc','-Itools/evaluation',
        'tools/noisy_kisa/transfer_sensor_filter.cpp','tools/fvc/tiff_image.cpp','-lwindowscodecs','-lole32','-luuid','-o',EXE)
    image_stats()
    if sys.argv[1:]==['--stats-only']:
        return
    jobs=[('clean',0,'plain'),('g40',13217,'plain'),*((m,s,'filter') for m,s in PRIMARY)]
    direct={}; activation=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for job,(pairs,receipt) in zip(jobs,pool.map(extract_and_score,jobs)):
            direct[job]=pairs
            activation.append(receipt)
            print(*job,'done',flush=True)

    groups=defaultdict(list)
    with gzip.open(path,'rt',newline='') as stream:
        for r in csv.DictReader(stream):
            i,j=[(int(r['finger_'+x])-101)*8+int(r['shot_'+x])-1 for x in ('a','b')]
            assert 101+i//8 in IDS and 101+j//8 in IDS
            cell=r['mode'],int(r['seed'])
            base=int(r['dist'])
            t,m=float(r['dist_texture']),float(r['dist_minutiae'])
            assert math.floor(1000*(.22*t+.78*m)+.5)==base
            if (*cell,'plain') in direct:
                assert direct[*cell,'plain'][i,j]==base
            for arm,score in (('dist',base),('50-50',math.floor(500*(t+m)+.5)),
                              ('median-direction',direct[*cell,'filter'][i,j])):
                groups[arm,*cell].append((i,j,score,int(r['fixed_threshold'])))
    rows=[]
    for (a,m,s),pairs in groups.items():
        assert len(pairs)==1200
        method='direct KISA on externally filtered input' if a=='median-direction' else 'offline from deployed branch scores'
        rows.append(dict(db=DB,split='development 10 held-two folds pooled',arm=a,mode=m,seed=s,direction='both',
                         measure=method,**counts(pairs)))
    save(OUT/'development-weight-transfer.csv',[r for r in rows if r['arm']!='median-direction'])
    save(OUT/'development-filter-transfer.csv',[r for r in rows if r['arm']!='50-50'])
    save(OUT/'filter-activation.csv',activation)
    for a in ('dist','50-50','median-direction'):
        g=[r for r in rows if r['arm']==a]
        print(a,'clean',next(r['eer_pct'] for r in g if r['mode']=='clean'),
              'noise',mean(r['eer_pct'] for r in g if r['mode']!='clean'),
              'FA',sum(r['fa'] for r in g),'FR',sum(r['fr'] for r in g))
    assert sha(DIST)==CFG['baseline']


if __name__=='__main__':
    main()
