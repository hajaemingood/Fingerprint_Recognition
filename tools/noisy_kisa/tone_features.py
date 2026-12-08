"""Measure the development partition for the Gaussian and speckle study."""
import json
from concurrent.futures import ThreadPoolExecutor
import sys
from goal_banks import EVEN, ROOT, input_rows, read, run, save, sha
from noise_gate_build import CODE,DIST,LOCK,PRIMARY,SENSOR,TRAIN

OUT=ROOT/'log/fvc2004-gaussian-speckle'
WORK=ROOT/'build/fvc2004-gaussian-speckle'
PREV=ROOT/'log/fvc2004-noise-gate'
PREV_DLL=ROOT/'build/fvc2004-noise-gate-final/IndustryAlgorithm.dll'
CFG=json.loads((OUT/'protocol.json').read_text())
ROT=[(f'rot{a}',0) for a in (-15,-10,-5,0,5,10,15)]


def measure():
    assert sha(DIST)==CFG['reference']==LOCK['dll'] and sha(PREV_DLL)==CFG['prior_gate_dll']
    WORK.mkdir(exist_ok=True,parents=True)
    probe=WORK/'tone-probe.exe'
    run('g++','-O3','-std=c++17','-Wl,--no-insert-timestamp','-Iinclude','-Itools/fvc','-Itools/noise',
        CODE/'tone_probe.cpp','tools/fvc/tiff_image.cpp','tools/noise/image_transform.cpp','tools/noise/gaussian_noise.cpp',
        '-lwindowscodecs','-lole32','-luuid','-o',probe)
    def job(cell):
        m,s=cell
        mask=EVEN
        angle=int(m[3:]) if cell in ROT else 0
        manifest,images=input_rows(SENSOR,m,s)
        selected=[r for r in images if mask&(1<<(int(r['finger'])-101))]
        assert all(sha(ROOT/r['path'])==r['tiff_sha256'] for r in selected)
        parent=(ROOT/selected[0]['path']).parent
        result=run(probe,parent,mask,angle,capture_output=True,text=True)
        values=[]
        for line in result.stdout.splitlines():
            i,q,ld,hd,lb,hb,d,ok=map(int,line.split(','))
            assert int(images[i]['finger'])==101+i//8 and int(images[i]['shot'])==i%8+1
            values.append(dict(mode=m,seed=s,angle=angle,i=i,finger=101+i//8,shot=i%8+1,q=q,
                dark_detail=ld,bright_detail=hd,dark_brightness=lb,bright_brightness=hb,slope=d,valid=ok,sha256=images[i]['tiff_sha256']))
        assert len(values)==8*mask.bit_count()
        return values
    jobs=PRIMARY+TRAIN+ROT
    with ThreadPoolExecutor(3) as pool:rows=[r for observations in pool.map(job,jobs) for r in observations]
    oracle={(r['mode'],int(r['seed']),int(r['i'])):int(r['q']) for r in read(PREV/'quality-from-pixels.csv')}
    for r in rows:
        if not r['mode'].startswith('rot'):
            assert r['q']==oracle.pop((r['mode'],r['seed'],r['i']))
    assert not oracle
    save(OUT/'development-features.csv',rows)


if __name__=='__main__':
    if sys.argv[1:]:raise SystemExit('usage: python tone_features.py')
    measure()
