"""Map native score tags to the historical DLL register and retain inherited DB cells."""
from inventory import *
from collections import defaultdict

def main():
    tags={r['candidate'] for r in read(out/'candidate-register.csv')}
    aliases={
        'refinement-refined-hard':'refined-hard','sensor-final-refined-hard':'refined-hard',
        'refinement-id-b':'id-b','sensor-final-sensor-hard-gate':'sensor-hard-gate',
        'sensor-development-sensor-hard-gate':'sensor-hard-gate','ft-check-sensor-hard-gate':'sensor-hard-gate',
        'ft-check-ft-ordinary-gate':'ft-ordinary-gate',
        'coherence-exposure-ft-ordinary-gate':'ft-ordinary-gate',
        'coherence-exposure-coherence-018-exposure-20-gate':'coherence-018-exposure-20-gate'}
    records=[];lookup={}
    for r in read(out/'native-metrics.csv'):
        name=r['arm_or_score_tag'];tag=aliases.get(name,name)
        if tag not in tags:continue
        records.append(dict(candidate=tag,**r))
        if '/scores/' in r['source']:
            lookup[name,r['db'],r['mode'],r['seed'],r['split'],r['orientation']]=r
    p=root/'log/noisy-kisa/native-eer.csv'
    for r in read(p):
        if r['arm'] not in tags or r['scorer']!='DLL':continue
        orient=r['enroll_condition']+'/'+r['attempt_condition']
        source=r['cache_source']
        candidates=[lookup.get((source,r['db'],r['condition'],r['seed'],r['split'],orient))]
        match=next((m for m in candidates if m and abs(float(m['eer_pct'])-100*float(r['eer']))<1e-8 and
                    abs(float(m['eer_cutoff'])-float(r['threshold']))<1e-8),{})
        records.append(dict(candidate=r['arm'],arm_or_score_tag=source,db=r['db'],mode=r['condition'],seed=r['seed'],orientation=orient,
                            split=r['split'],eer_pct=100*float(r['eer']),eer_cutoff=r['threshold'],fixed_cutoff=match.get('fixed_cutoff','unconfirmed'),
                            cutoff_basis='historical native report; cache source '+source+'; '+match.get('cutoff_basis','no matched raw cell'),
                            genuine=r['genuine'],impostor=r['impostor'],fa=match.get('fa','unconfirmed'),fr=match.get('fr','unconfirmed'),
                            far_pct=match.get('far_pct','unconfirmed'),frr_pct=match.get('frr_pct','unconfirmed'),source=p.relative_to(root).as_posix()))
    assert {r['candidate'] for r in records}==tags
    put(out/'candidate-metrics.csv',records)
    coverage=[]
    for tag in sorted(tags):
        subset=[r for r in records if r['candidate']==tag]
        coverage.append(dict(candidate=tag,recorded_rows=len(subset),databases=' | '.join(sorted({r['db'] for r in subset})),
                             conditions=' | '.join(sorted({r['mode'] for r in subset})),seeds=' | '.join(sorted({r['seed'] for r in subset})),
                             rows_with_fixed_rates=sum(r['far_pct']!='unconfirmed' for r in subset),
                             missing_cells='unconfirmed outside measured coverage'))
    put(out/'candidate-coverage.csv',coverage)
    print(len(records),len(tags))
if __name__=='__main__':main()
