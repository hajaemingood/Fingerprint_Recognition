"""Check reported transitions, baseline identity, historical targets and per-finger totals."""
import csv
import gzip
import json
from collections import Counter, defaultdict
from statistics import mean

from conditional_median_inputs import CFG, CODE, DB, DIST, OUT, PRIMARY, PRIOR, ROOT, read, save, sha
from dist_screen import audit_gz


def main():
    arms=CFG['arms']
    result={r['arm']:r for r in read(OUT/'selection.csv')}
    assert list(result)==arms
    pooled=read(OUT/'pooled-cells.csv')
    folds=read(OUT/'fold-cells.csv')
    assert len(folds)==520 and len(pooled)==52
    for r in folds+pooled:
        factor=1 if 'hold_a' in r else 10
        assert (int(r['genuine']),int(r['impostor']))==(56*factor,64*factor)
        assert int(r['extract_failures'])==int(r['compare_failures'])==0
    change_file=OUT/'changed-pairs.csv.gz'
    receipt=read(OUT/'archives.csv')[0]
    audited=audit_gz(change_file,int(receipt['rows']))
    assert all(str(v)==receipt[k] for k,v in audited.items())
    per_finger=defaultdict(Counter)
    mixed=defaultdict(Counter)
    with gzip.open(change_file,'rt',newline='') as stream:
        for r in csv.DictReader(stream):
            cut=int(r['operating_threshold'])
            old=int(r['dist'])>=cut; new=int(r['score'])>=cut
            gen=r['finger_a']==r['finger_b']
            assert old!=new and (int(old),int(new))==(int(r['dist_accept']),int(r['accept']))
            key=('new_' if old==gen else 'recovered_')+('fr' if gen else 'fa')
            per_finger[r['arm'],r['finger_a'],r['finger_b']][key]+=1
            if r['mode']=='mixed':
                mixed[r['arm'],r['on_a'],r['on_b']][key]+=1
    keys=('new_fa','recovered_fa','new_fr','recovered_fr')
    rows=[]
    for (arm,a,b),d in sorted(per_finger.items()):
        rows.append(dict(arm=arm,finger_a=a,finger_b=b,**{k:d[k] for k in keys},
                         delta_fa=d['new_fa']-d['recovered_fa'],delta_fr=d['new_fr']-d['recovered_fr']))
    save(OUT/'finger-changes.csv',rows)
    mix=read(OUT/'mixed-summary.csv')
    for r in mix:
        assert all(mixed[r['arm'],r['registration_on'],r['authentication_on']][k]==int(r[k]) for k in keys)
    for arm in arms:
        assert sum(int(r['pairs']) for r in mix if r['arm']==arm)==2400
        group=[r for r in pooled if r['arm']==arm]
        assert len(group)==len(PRIMARY)
        assert abs(mean(float(r['eer_pct']) for r in group if r['mode']!='clean')-float(result[arm]['noise']))<1e-10
        for k in ('fa','fr'):
            v=sum(int(r[k]) for r in group)
            assert v==int(result[arm][k])
            assert sum(r['delta_'+k] for r in rows if r['arm']==arm)==v-int(result['dist'][k])
    decision=json.loads((OUT/'decision.json').read_text())
    assert decision['protocol_sha256']==sha(OUT/'protocol.json') and sha(DIST)==decision['dist_sha256']==CFG['baseline']
    assert (decision['selected'] is None)==all(not int(result[a]['passed']) for a in ('A','B'))
    for r in read(OUT/'assets.csv'):
        assert sha(ROOT/r['path'])==r['sha256']
    historical=[dict(source='archived deployment; no final candidate scored',**r) for r in read(PRIOR/'final-summary.csv')
                if r['arm']=='dist' and r['coefficients']=='package' and r['split'] in ('held-5','all-10')]
    assert len(historical)==8
    save(OUT/'deployed-reference.csv',historical)
    sources=[CODE/n for n in ('conditional_median.h','conditional_median_probe.cpp','conditional_median_inputs.py',
                               'conditional_median_dev.py','conditional_median_audit.py','dist_screen.py',
                               'development_pair_coverage.py','restore_ridges_screen.py','noise_gate_screen.py','goal_banks.py')]
    save(OUT/'reproduction.csv',[dict(path=str(p.relative_to(ROOT)),sha256=sha(p)) for p in sources+[OUT/'protocol.json',
                                  PRIOR/'final-summary.csv',OUT/'decision.json',OUT/'selection.csv']])
    print('Verified',len(folds),'fold cells,',len(pooled),'pooled cells and',audited['rows'],'changed decisions.')


if __name__=='__main__':
    main()
