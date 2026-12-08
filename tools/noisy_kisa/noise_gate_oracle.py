"""Independent screen using archived deployed features and noise measured directly from TIFFs."""
import sys
from collections import defaultdict
from dist_screen import counts
from goal_banks import ALL,TEST
from goal_score import calibrated_path,cells
from noise_gate_build import CFG,OUT,PRIMARY,PRIOR,ROOT,SENSOR,read,save,sha
from noise_gate_final import MATRIX,frozen,original
from noise_gate_screen import score,setup,threshold
import projection_noise_evaluate as vectors


def verify(final):
    _,dist=setup()
    levels=defaultdict(dict)
    name='final-quality-from-pixels.csv' if final else 'quality-from-pixels.csv'
    for row in read(OUT/name):levels[row['mode'],int(row['seed'])][int(row['i'])]=int(row['q'])
    recipes=[]
    if final:
        lock=frozen();cut=lock['operating'][SENSOR]['package']
        for label,ids in [('held-5',CFG['held_ids']),('all-10',range(101,111))]:
            recipes.append((label,ids,MATRIX,lock['noise_threshold'],cut))
        jobs=cells(TEST)
    else:
        jobs=PRIMARY
        refs={(r['mode'],int(r['seed'])):r for r in read(PRIOR/'template-and-zero-parity.csv') if r['db']==SENSOR}
        for row in read(PRIOR/'training.csv'):
            ids=[int(row['hold_a']),int(row['hold_b'])]
            mat=ROOT/row['weights'];assert sha(mat)==row['weight_sha256']
            t,_,_=threshold(levels,set(CFG['development'])-set(ids))
            recipes.append(('development',ids,mat,t,int(row['cutoff'])))
    rows=[]
    for m,s in jobs:
        p=original(SENSOR,m,s,ALL) if final else ROOT/refs[m,s]['reference_bank']
        if not final:assert sha(p)==refs[m,s]['bank_sha256']
        adapter=calibrated_path(SENSOR,'package')
        baseline=vectors.prepared(p,None,False,adapter)
        groups=defaultdict(list)
        for label,ids,mat,t,cut in recipes:
            restored=vectors.prepared(p,mat,False,adapter)
            inputs={i:(restored if levels[m,s][i]>=t else baseline)[i] for i in baseline}
            groups[label].extend((i,j,v[0],cut) for (i,j),v in score(dist,inputs,inputs,ids,SENSOR).items())
        for label,v in groups.items():rows.append(dict(mode=m,seed=s,split=label,**counts(v)))
    save(OUT/('final-pixel-oracle.csv' if final else 'pixel-oracle-primary.csv'),rows)


if __name__=='__main__':verify(sys.argv[1:]==['final'])
