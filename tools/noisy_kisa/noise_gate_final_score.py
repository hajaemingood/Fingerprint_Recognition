"""Directly compare frozen package templates. Keep the held and full populations separate."""
import csv
import gzip
from collections import defaultdict
from itertools import combinations
from statistics import mean

import projection_noise_evaluate as vectors
from dist_final_run import held_matcher
from dist_screen import audit_gz,counts
from goal_banks import ALL,ODD,TEST
from goal_score import calibrated_path,cells
from noise_gate_build import CFG, DB, DIST, HISTORY, NOISE, OUT, ROOT, SENSOR, read, save, sha
from noise_gate_final import ANGLES, FINAL, MATRIX, frozen
from noise_gate_screen import choose_frames, matcher, payload, score, setup


def archived(db):
    path=HISTORY/'final'/(db+'-pairs.csv.gz')
    receipt=next(r for r in read(HISTORY/'final/archives.csv') if r['path']==path.name)
    assert sha(path)==receipt['sha256']
    by_cell=defaultdict(dict)
    with gzip.open(path,'rt',newline='') as f:
        for r in csv.DictReader(f):
            i=(int(r['finger_a'])-101)*8+int(r['shot_a'])-1
            j=(int(r['finger_b'])-101)*8+int(r['shot_b'])-1
            d='both' if r['direction']=='nn' else r['direction']
            by_cell[r['split'],r['coefficients'],r['mode'],int(r['seed']),d][i,j]=int(r['final'])
    return by_cell


def summarise(rows):
    summaries=[]
    for arm in ('dist','final'):
        for split,label in [('held-5','package'),('all-10','package'),('held-5','fair')]:
            group=[]
            for db in DB:
                r=[v for v in rows if (v['db'],v['arm'],v['split'],v['coefficients'],v['direction'])==(db,arm,split,label,'both')]
                assert len(r)==31
                clean=next(float(v['eer_pct']) for v in r if v['mode']=='clean')
                noise=mean(mean(float(v['eer_pct']) for v in r if v['mode']==m) for m in NOISE)
                group.append(dict(db=db,split=split,coefficients=label,arm=arm,clean=clean,noise=noise,
                                  fa=sum(v['fa'] for v in r),fr=sum(v['fr'] for v in r)))
            summaries.extend(group)
            summaries.append(dict(db='macro',split=split,coefficients=label,arm=arm,clean=mean(v['clean'] for v in group),
                noise=mean(v['noise'] for v in group),fa=sum(v['fa'] for v in group),fr=sum(v['fr'] for v in group)))
    return summaries


def final_scores():
    lock=frozen();setup();dll=matcher(FINAL);dist=matcher(DIST)
    inputs={}
    for r in read(OUT/'final-inputs.csv'):
        new,old=ROOT/r['bank'],ROOT/r['original']
        assert sha(new)==r['sha256'] and sha(old)==r['original_sha256']
        inputs[r['db'],r['mode'],int(r['seed']),int(r['mask'])]=(new,old)
    flags=defaultdict(lambda:[0,0,0,0])
    for row in read(OUT/'final-quality-from-pixels.csv'):
        m,s,i,q=row['mode'],int(row['seed']),int(row['i']),int(row['q'])
        frame=payload(inputs[SENSOR,m,s,ALL][0])[i]
        on=q>=lock['noise_threshold']
        assert (frame[4],frame[5])==((4,q) if on else (3,3))
        group=flags[m,s];group[0]+=1;group[1]+=on
        if 101+i//8 in CFG['held_ids']:group[2]+=1;group[3]+=on
    assert len(flags)==31 and sum(v[0] for v in flags.values())==2480
    save(OUT/'final-activation.csv',[dict(mode=m,seed=s,all_images=v[0],all_active=v[1],held_images=v[2],held_active=v[3],
                                          pixel_tag_disagreements=0) for (m,s),v in flags.items()])
    rows=[];audits=[];compat=[];focus=[];shifts=[]
    held=set(CFG['held_ids']);full=list(range(101,111))
    for db in DB:
        archive=OUT/(db+'-final-pairs.csv.gz')
        old_scores=archived(db);written=0;clean={}
        hold_path,held_weights=held_matcher(db);fair=matcher(hold_path)
        mat=MATRIX if db==SENSOR else None;t=lock['noise_threshold']
        primary=[(m,s,'both') for m,s in cells(TEST)]
        extra=[('g40',s,d) for s in TEST for d in ('enroll','probe')]+[(f'rot{a}',0,'probe') for a in ANGLES]
        with gzip.open(archive,'wt',newline='') as stream:
            writer=csv.writer(stream)
            writer.writerow('db,split,coefficients,mode,seed,direction,angle,finger_a,shot_a,finger_b,shot_b,dist,final,threshold,dist_accept,final_accept,dist_texture,final_texture,dist_minutiae,final_minutiae'.split(','))
            for m,s,d in primary+extra:
                angle=int(m[3:]) if m.startswith('rot') else 0
                noisy_mask=ODD if m.startswith('rot') else ALL
                modes=[('clean',0,ALL) if d=='probe' else (m,s,noisy_mask),
                       ('clean',0,ALL) if d=='enroll' else (m,s,noisy_mask)]
                left,right=[inputs[db,*key] for key in modes]
                for label,weights,baseline_reader in [('package',calibrated_path(db,'package'),dist),('fair',held_weights,fair)]:
                    cases=[('held-5',held)]
                    if (m,s,d) in primary and label=='package':cases.append(('all-10',full))
                    ids=full if len(cases)>1 else held
                    a,ea,_=choose_frames(*left,weights,mat,t);b,eb,_=choose_frames(*right,weights,mat,t)
                    oa=vectors.prepared(left[1],None,False,weights);ob=vectors.prepared(right[1],None,False,weights)
                    baseline=score(baseline_reader,oa,ob,ids,db)
                    expected=score(baseline_reader,ea,eb,ids,db)
                    if label=='package':
                        actual=score(dll,a,b,ids,db)
                        assert actual==expected
                        if db==SENSOR and (m=='clean' or m=='g40' and d=='both'):
                            for name,u,v,eu,ev in [('old-new',oa,b,oa,eb),('new-old',a,ob,ea,ob)]:
                                cross=score(dll,u,v,held,db)
                                assert cross==score(dist,eu,ev,held,db)
                                fixed=lock['operating'][db]['package']
                                compat.append(dict(db=db,mode=m,seed=s,direction=name,pairs=len(cross),oracle_differences=0))
                                compat[-1].update(fixed_threshold=fixed/1000,
                                    **counts([(i,j,x[0],fixed) for (i,j),x in cross.items()]))
                    else:
                        # ID-excluded sensor calibration uses the existing held matcher
                        # on the frozen extractor's raw template plus the identical restoration.
                        actual=expected
                    if db!=SENSOR:assert actual==baseline
                    cut=lock['operating'][db][label]
                    for split,cohort in cases:
                        data={ij:z for ij,z in actual.items() if all(101+i//8 in cohort for i in ij)}
                        assert len(data)==(3160 if split=='all-10' else 780)
                        before={ij:baseline[ij][0] for ij in data}
                        assert before==old_scores.pop((split,label,m,s,d))
                        after={ij:z[0] for ij,z in data.items()}
                        if m=='clean' and split=='held-5':clean[label]=after
                        if m=='rot0':assert after==clean[label]
                        meta=dict(db=db,split=split,coefficients=label,mode=m,seed=s,direction=d,angle=angle)
                        for arm,values in [('dist',before),('final',after)]:
                            rows.append(dict(**meta,arm=arm,fixed_threshold=cut/1000,threshold_source='dist original five even IDs; same coefficients',
                                **counts([(i,j,v,cut) for (i,j),v in values.items()])))
                        shift=dict(changed=0,new_fa=0,recovered_fa=0,new_fr=0,recovered_fr=0)
                        for (i,j),(k,x,y) in data.items():
                            base,tx,mi=baseline[i,j];old,new=base>=cut,k>=cut
                            a_id,b_id=101+i//8,101+j//8;g=a_id==b_id
                            if k!=base:shift['changed']+=1
                            if old!=new:shift[('recovered_' if new==g else 'new_')+('fr' if g else 'fa')]+=1
                            record=[*meta.values(),a_id,i%8+1,b_id,j%8+1,base,k,cut,int(old),int(new),tx,x,mi,y]
                            writer.writerow(record);written+=1
                            if split=='all-10' and ((db==DB[1] and (a_id,b_id)==(101,110)) or
                                (db==DB[0] and ((a_id,b_id)==(103,104) or a_id==b_id==105 and m=='mixed'))):
                                focus.append(dict(**meta,finger_a=a_id,shot_a=i%8+1,finger_b=b_id,shot_b=j%8+1,dist=base,final=k,cutoff=cut))
                        shifts.append(dict(**meta,**shift))
        assert not old_scores
        audits.append(audit_gz(archive,written))
        print('final scores verified',db,written,flush=True)
    for split,expected in [('held-5',72540),('all-10',293880)]:
        subset=[r for r in rows if (r['split'],r['arm'],r['coefficients'],r['direction'])==(split,'final','package','both')]
        assert len(subset)==93 and sum(r['genuine']+r['impostor'] for r in subset)==expected
    for name,items in [('final-cells',rows),('final-archive-audit',audits),('final-compatibility',compat),
                       ('final-focus-pairs',focus),('final-error-shifts',shifts),('final-summary',summarise(rows))]:
        save(OUT/(name+'.csv'),items)


if __name__=='__main__':final_scores()
