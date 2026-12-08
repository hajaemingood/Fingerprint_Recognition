"""Matched operating-score diagnostic on all 80 FVC2004 originals."""
import ctypes as ct
import time
from concurrent.futures import ThreadPoolExecutor
from statistics import mean, quantiles
from evaluate import audit_gz
from measure import Bank, score
from common import *

def compile_probe():
    path=WORK/'ridges.dll'
    feature=ORIGINAL/'src/feature'
    run('g++','-std=c++17','-O3','-shared','-static','-Wl,--no-insert-timestamp',
        '-I'+str(ORIGINAL/'include'),'-I'+str(feature),OUT/'ridges.cpp',
        feature/'deepprint_preprocessing.cpp',feature/'deepprint_alignment.cpp','-o',path)
    return path

def diagnose():
    assert (OUT/'A-decision.json').is_file()
    path=compile_probe()
    probe=ct.CDLL(str(path))
    probe.ridgeDescriptor.argtypes=[ct.c_void_p,ct.c_void_p]
    probe.ridgeDescriptor.restype=None
    probe.ridgeEvidence.argtypes=[ct.c_void_p,ct.c_void_p,ct.c_void_p]
    probe.ridgeEvidence.restype=ct.c_int
    db=DB[2]
    base=Bank(LIVE,True)
    scores=score(base,base.cell(db,'clean',0))
    assert scores==original_scores(db)['clean',0]
    _,rows=input_rows(db,'clean',0)
    descriptors=[]
    d_times=[]
    for r in rows:
        src=ROOT/r['path']
        assert sha(src)==r['tiff_sha256']
        sensor,pixels=decoded(src)
        assert sensor==3
        buf=ct.create_string_buffer(96*96)
        t=time.perf_counter()
        probe.ridgeDescriptor(pixels,buf)
        d_times.append(1000*(time.perf_counter()-t))
        descriptors.append(buf.raw)
    def compare(ij):
        i,j=ij
        data=(ct.c_double*8)()
        t=time.perf_counter()
        valid=probe.ridgeEvidence(descriptors[i],descriptors[j],data)
        ms=1000*(time.perf_counter()-t)
        return dict(finger_a=finger(i),shot_a=i%8+1,finger_b=finger(j),shot_b=j%8+1,
                    genuine=int(finger(i)==finger(j)),kisa=scores[ij],valid=valid,
                    blocks_ab=int(data[0]),blocks_ba=int(data[1]),edges_ab=int(data[2]),edges_ba=int(data[3]),
                    fixed_ncc=data[4],local_ncc=data[5],gain=data[5]-data[4],coherence=data[6],evidence=data[7],ms=ms)
    with ThreadPoolExecutor(max_workers=4) as pool:
        pairs=list(pool.map(compare,PAIRS))
    archive=OUT/'B-clean-pairs.csv.gz'
    with gzip.open(archive,'wt',newline='') as f:
        w=csv.DictWriter(f,pairs[0].keys());w.writeheader();w.writerows(pairs)
    save_rows('B-clean-archive.csv',[audit_gz(archive,len(pairs))])
    matched=[]
    lows=[r for r in pairs if r['genuine'] and r['kisa']<=880 and r['valid']]
    others=[r for r in pairs if not r['genuine'] and r['valid']]
    for r in lows:
        imp=[a for a in others if abs(r['kisa']-a['kisa'])<=5]
        if imp:
            matched.append(dict(finger=r['finger_a'],shot_a=r['shot_a'],shot_b=r['shot_b'],kisa=r['kisa'],
                    impostors=len(imp),genuine_gain=r['gain'],impostor_gain=mean(x['gain'] for x in imp),
                    genuine_evidence=r['evidence'],impostor_evidence=mean(x['evidence'] for x in imp),
                    superiority=mean((r['evidence']>x['evidence'])+0.5*(r['evidence']==x['evidence']) for x in imp)))
    save_rows('B-matched.csv',matched)
    assert matched
    probability=mean(r['superiority'] for r in matched)
    g,i=(mean(r[k+'_gain'] for r in matched) for k in ('genuine','impostor'))
    false_a=[r for r in pairs if not r['genuine'] and r['kisa']>=855]
    false_r=[r for r in pairs if r['genuine'] and r['kisa']<855]
    checks=[len(false_a),sum((r['finger_a'],r['finger_b'])==(102,106) for r in false_a),
            len(false_r),sum(r['finger_a']==107 for r in false_r)]
    assert checks==[27,18,12,7]
    c_times=[r['ms'] for r in pairs]
    decision=dict(db=db,original_pairs=len(pairs),supported=sum(r['valid'] for r in pairs),
            eligible_genuine=len(lows),matched_genuine=len(matched),genuine_gain=g,impostor_gain=i,
            gain_difference=g-i,superiority=probability,
            center=mean((r['genuine_evidence']+r['impostor_evidence'])/2 for r in matched),
            evidence_pass=len(matched)>=10 and g>i and probability>=0.60,
            clean_fa=checks[0],clean_fa_102_106=checks[1],clean_fr=checks[2],clean_fr_107=checks[3],
            helper_sha256=sha(path),protocol=sha(OUT/'protocol.json'),
            descriptor_ms_median=median(d_times),descriptor_ms_p95=quantiles(d_times,n=100,method='inclusive')[94],
            compare_ms_median=median(c_times),compare_ms_p95=quantiles(c_times,n=100,method='inclusive')[94])
    (OUT/'B-diagnostic.json').write_text(json.dumps(decision,indent=2))
    print(decision,flush=True)

if __name__=='__main__':
    if '--compile-only' in sys.argv:print(compile_probe())
    else:diagnose()
