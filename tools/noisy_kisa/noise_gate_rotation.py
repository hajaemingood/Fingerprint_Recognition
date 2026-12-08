"""Separable development rotation check for original enrollment and rotated probe."""
import sys
from concurrent.futures import ThreadPoolExecutor
from noise_gate_build import DB, EVEN, LIB, OUT, ROOT, SENSOR, WORK, banks, read, save, sha
from noise_gate_screen import choose_frames, load_inputs, score, setup
from goal_score import calibrated_path
from dist_screen import counts
from restore_ridges import reference
from projection_noise_evaluate import load_matrix


def get_banks():
    banks.WORK=WORK
    def job(angle):
        mode=f'rot{angle}'
        p=banks.collect_bank('gate-study',LIB,SENSOR,mode,0,EVEN)
        old=reference(SENSOR,mode,0)
        v=bytearray(p.read_bytes())
        for i in range(80):
            off=2056*i
            if v[off+4]==4:v[off+4:off+6]=bytes((3,3))
        assert v==old.read_bytes()
        return dict(angle=angle,bank=str(p.relative_to(ROOT)),sha256=sha(p),original=str(old.relative_to(ROOT)),original_sha256=sha(old))
    with ThreadPoolExecutor(2) as pool:save(OUT/'rotation-banks.csv',pool.map(job,[-15,-10,-5,0,5,10,15]))


def evaluate():
    study,dist=setup();table,_=load_inputs();training=read(OUT/'thresholds.csv');rows=[];pooled=[]
    src=table[SENSOR,'clean',0]
    for r in read(OUT/'rotation-banks.csv'):
        angle=int(r['angle']);dst=(ROOT/r['bank'],ROOT/r['original'])
        assert sha(dst[0])==r['sha256'] and sha(dst[1])==r['original_sha256']
        if angle==0:assert sha(src[0])==sha(dst[0]) and sha(src[1])==sha(dst[1])
        groups={arm:[] for arm in ('dist','gate')}
        for row in training:
            fold=int(row['hold_a']),int(row['hold_b']);t=int(row['threshold']);cut=int(row['kisa_cutoff'])
            mat=ROOT/f'build/fvc2004-restore-ridges/training/{fold[0]}-{fold[1]}.bin'
            assert sha(mat)==row['restore_sha256']
            study.StudyNoiseGate(load_matrix(mat),t)
            package=calibrated_path(SENSOR,'package')
            a,ea,_=choose_frames(*src,package,mat,t);b,eb,_=choose_frames(*dst,package,mat,t)
            gate=score(study,a,b,fold,SENSOR)
            assert gate==score(dist,ea,eb,fold,SENSOR)
            _,oa,_=choose_frames(*src,package,None,256);_,ob,_=choose_frames(*dst,package,None,256)
            for arm,values in [('dist',score(dist,oa,ob,fold,SENSOR)),('gate',gate)]:
                v=[(i,j,x[0],cut) for (i,j),x in values.items()]
                groups[arm].extend(v)
                rows.append(dict(arm=arm,angle=angle,direction='probe',hold_a=fold[0],hold_b=fold[1],fixed_threshold=cut/1000,**counts(v)))
        for arm,items in groups.items():pooled.append(dict(arm=arm,angle=angle,direction='probe',**counts(items)))
    save(OUT/'rotation-folds.csv',rows);save(OUT/'rotation.csv',pooled)


if __name__=='__main__':
    if sys.argv[1:]==['banks']:get_banks()
    elif sys.argv[1:]==['score']:evaluate()
    else:get_banks();evaluate()
