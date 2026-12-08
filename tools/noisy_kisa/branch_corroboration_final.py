"""Direct frozen KISA scoring and a separate held-ID-excluded calibration comparison."""
import csv
import gzip
import time
from collections import Counter

import projection_noise_evaluate as vectors
from branch_corroboration import CONFIG,DB,GATE,OUT,ROOT,fuse,minutiae,read,save,sha
from branch_corroboration_native import DATABASES,DIST,FINAL,MAT,data
from dist_final_run import held_matcher
from dist_screen import audit_gz,counts
from goal_banks import ALL,ODD,TEST,input_rows
from goal_score import calibrated_path,cells
from noise_gate_final_score import archived,summarise
from noise_gate_screen import choose_frames,compare_raw,matcher,score,setup
from noise_gate_build import banks


def validated_inputs(lock):
    prior=data(GATE/'frozen.json')
    assert lock['encode_threshold']==prior['noise_threshold'] and prior['restore']==sha(MAT)
    assert sha(ROOT/prior['path'])==prior['dll']
    assert len(read(OUT/'frozen-extraction.csv'))==6
    result={};log=[]
    for r in read(GATE/'final-inputs.csv'):
        db,m,s,mask=r['db'],r['mode'],int(r['seed']),int(r['mask'])
        new,old=ROOT/r['bank'],ROOT/r['original']
        assert sha(new)==r['sha256'] and sha(old)==r['original_sha256']
        manifest,images=input_rows(db,m,s)
        selected=[p for p in images if mask&(1<<(int(p['finger'])-101))]
        assert all(banks.digest(ROOT/p['path'])==p['tiff_sha256'] for p in selected)
        if m!='mixed':
            receipt=data(new.with_suffix('.json'))
            assert receipt['identity'][:5]==[[prior['dll'],prior['runtime'],banks.digest(manifest)],db,m,s,mask]
            assert receipt['identity'][-1]==[p['tiff_sha256'] for p in selected]
        result[db,m,s,mask]=(new,old)
        log.append(dict(**r,manifest_sha256=banks.digest(manifest),images=len(selected),
            use='verified equivalent frozen extractor; fresh comparison'))
    save(OUT/'final-inputs.csv',log)
    return result


def final():
    lock=data(OUT/'frozen.json');arm=lock['arm']
    assert lock['dll']==sha(FINAL) and lock['runtime']==sha(FINAL.with_name('onnxruntime.dll'))
    assert lock['selection']==sha(OUT/'selection.csv') and lock['protocol']==sha(OUT/'protocol.json')
    assert lock['build']==sha(OUT/'frozen-build.json') and lock['development_parity']==sha(OUT/'native-parity.csv')
    assert CONFIG['reference']==sha(DIST)
    setup();dll=matcher(FINAL);dist=matcher(DIST)
    inputs=validated_inputs(lock)
    primary=[(m,s,'both') for m,s in cells(TEST)]
    extra=[('g40',s,d) for s in TEST for d in ('enroll','probe')]+[(f'rot{x}',0,'probe') for x in (-15,-10,-5,0,5,10,15)]
    held=set(CONFIG['final_ids']);full=set(range(101,111))
    rows=[];audit=[];shifts=[];compat=[];focused=[];durations=[]
    for db in DATABASES:
        started=time.perf_counter();history=archived(db);clean={}
        held_dll,held_mat=held_matcher(db)
        fair=matcher(held_dll)
        archive=OUT/(db+'-final-pairs.csv.gz')
        n=0
        with gzip.open(archive,'wt',newline='') as f:
            w=csv.writer(f)
            w.writerow('db,split,coefficients,mode,seed,direction,angle,finger_a,shot_a,finger_b,shot_b,dist,final,cutoff,dist_accept,final_accept,t0,m0,t1,m1,effective_minutiae'.split(','))
            for m,s,d in primary+extra:
                angle=int(m[3:]) if m.startswith('rot') else 0
                source=(m,s,ODD if m.startswith('rot') else ALL)
                left_key=('clean',0,ALL) if d=='probe' else source
                right_key=('clean',0,ALL) if d=='enroll' else source
                left,right=inputs[db,*left_key],inputs[db,*right_key]
                for name,weights,reader in [('package',calibrated_path(db,'package'),dist),('fair',held_mat,fair)]:
                    cohorts=[('held-5',held)]
                    if d=='both' and name=='package':cohorts.append(('all-10',full))
                    ids=cohorts[-1][1];mat=MAT if db==DB else None
                    l,le,la=choose_frames(*left,weights,mat,lock['cut'])
                    r,re,ra=choose_frames(*right,weights,mat,lock['cut'])
                    lo=vectors.prepared(left[1],None,False,weights)
                    ro=vectors.prepared(right[1],None,False,weights)
                    before=score(reader,lo,ro,ids,db)
                    after=score(reader,le,re,ids,db) if any(la.values()) or any(ra.values()) else before
                    values={}
                    for (i,j),(base,t0,m0) in before.items():
                        v,t1,m1=after[i,j]
                        eff=minutiae(arm,t0,m0,t1,m1) if mat else m1
                        expected=fuse(t1,eff) if mat else v
                        k=compare_raw(dll.KISA_Compare,l[i][0],r[j][0]) if name=='package' else expected
                        assert k==expected,(db,m,s,i,j,k,expected)
                        if db!=DB:assert k==base
                        values[i,j]=(base,k,t0,m0,t1,m1,eff)
                    cut=lock['operating'][db][name]
                    if db==DB and name=='package' and d=='both' and m in ('clean','g40'):
                        # An old v3 side never activates the restoration for that side.
                        for role,x,y,ae,be in [('old-new',lo,r,lo,re),('new-old',l,ro,le,ro)]:
                            transformed=score(dist,ae,be,held,db);obs=[]
                            for (i,j),(_,t,mn) in transformed.items():
                                _,t0,m0=before[i,j]
                                expected=fuse(t,minutiae(arm,t0,m0,t,mn))
                                v=compare_raw(dll.KISA_Compare,x[i][0],y[j][0])
                                assert v==expected
                                obs.append((i,j,v,cut))
                            compat.append(dict(db=db,mode=m,seed=s,direction=role,pairs=len(obs),differences=0,**counts(obs)))
                    for split,cohort in cohorts:
                        selected={ij:v for ij,v in values.items() if all(101+i//8 in cohort for i in ij)}
                        assert len(selected)==(3160 if split=='all-10' else 780)
                        assert history.pop((split,name,m,s,d))=={k:v[0] for k,v in selected.items()}
                        if split=='held-5':
                            if m=='clean':clean[name]={k:v[1] for k,v in selected.items()}
                            if m=='rot0':assert clean[name]=={k:v[1] for k,v in selected.items()}
                        meta=dict(db=db,split=split,coefficients=name,mode=m,seed=s,direction=d,angle=angle)
                        for idx,label in enumerate(('dist','final')):
                            rows.append(dict(**meta,arm=label,fixed_threshold=cut/1000,threshold_source='dist original five even IDs, same sensor calibration',
                                **counts([(i,j,v[idx],cut) for (i,j),v in selected.items()])))
                        delta=Counter()
                        for (i,j),(base,k,t0,m0,t1,m1,eff) in selected.items():
                            a,b=101+i//8,101+j//8
                            old,new=base>=cut,k>=cut
                            if k!=base:delta['changed']+=1
                            if old!=new:delta[('recovered_' if new==(a==b) else 'new_')+('fr' if a==b else 'fa')]+=1
                            w.writerow([*meta.values(),a,i%8+1,b,j%8+1,base,k,cut,int(old),int(new),t0,m0,t1,m1,eff]);n+=1
                            if split=='all-10' and ((db==DATABASES[0] and ((a,b)==(103,104) or a==b==105 and m=='mixed'))
                                or (db==DATABASES[1] and (a,b)==(101,110))):
                                focused.append(dict(**meta,finger_a=a,shot_a=i%8+1,finger_b=b,shot_b=j%8+1,dist=base,final=k,cutoff=cut))
                        shifts.append(dict(**meta,**{v:delta[v] for v in ('changed','new_fa','recovered_fa','new_fr','recovered_fr')}))
        assert not history
        audit.append(audit_gz(archive,n));durations.append(dict(db=db,seconds=time.perf_counter()-started,archive_rows=n,archive_bytes=archive.stat().st_size))
        print('scored',db,n,flush=True)
    for split,n in [('held-5',72540),('all-10',293880)]:
        cells_for_split=[r for r in rows if (r['split'],r['coefficients'],r['arm'],r['direction'])==(split,'package','final','both')]
        assert len(cells_for_split)==93 and sum(r['genuine']+r['impostor'] for r in cells_for_split)==n
    for name,table in [('final-cells',rows),('final-summary',summarise(rows)),('final-error-shifts',shifts),
                       ('final-compatibility',compat),('final-archive-audit',audit),('final-focus',focused),('timing',durations)]:
        save(OUT/(name+'.csv'),table)


if __name__=='__main__':final()
