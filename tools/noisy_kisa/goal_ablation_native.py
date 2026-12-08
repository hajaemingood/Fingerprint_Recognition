"""Verify uncalibrated development comparisons and measure the impostor score tail."""
from statistics import mean

from goal_build import build
from goal_final import (DB, DEV, EVEN, LIBS, OUT, TRIAL, check_native, json, metrics,
                        orientations, read, rule, save, sha)


def run_controls():
    lock=json.loads((OUT/'frozen.json').read_text())
    settings=OUT/'settings'
    assert sha(LIBS['final'])==lock['sha256']
    opts=build()
    matcher='uncalibrated-control'
    LIBS[matcher]=TRIAL/'IndustryAlgorithm.dll'
    digest=sha(LIBS[matcher])
    rows=[]
    controls=read(OUT/'preprocessing.csv')
    try:
        for r in controls:
            db,arm,mode,direction=r['db'],r['arm'],r['mode'],r['orientation']
            seed=int(r['seed'])
            cutoff=round(1000*float(r['fixed_cutoff']))
            scores=check_native(arm,db,mode,seed,EVEN,direction,'none',rule(db),matcher)
            st=metrics(scores,EVEN,cutoff)
            assert all(abs(float(r[k])-st[k])<1e-10 for k in st)
            imp=[v for v in scores if v[0]//8!=v[1]//8]
            own=[v for v in scores if v[0]//8==v[1]//8]
            tail=sorted(v[2]/1000 for v in imp)
            rows.append(dict(arm=arm,db=db,mode=mode,seed=seed,orientation=direction,split='dev',
                             genuine_score=mean(p[2]/1000 for p in own),impostor_score=mean(p[2]/1000 for p in imp),
                             impostor_p99=tail[(99*len(tail)+99)//100-1],impostor_max=tail[-1],
                             impostor_texture=mean(p[3] for p in imp),impostor_minutiae=mean(p[4] for p in imp),
                             matcher_sha256=digest,**st))
        save('preprocessing-native.csv',rows)
        save('uncalibrated-build.csv',[dict(dll_sha256=digest,runtime_sha256=sha(TRIAL/'onnxruntime.dll'),
                                           options=json.dumps(opts,sort_keys=True),cells=len(rows))])
    finally:
        build(lock['preprocessing'][DB[1]],lock['preprocessing'][DB[2]],settings/'adapters.h',settings/'fusion.h')


if __name__=='__main__':
    run_controls()
