"""Package scores from the frozen KISA DLL and a separate ID-excluded calibration analysis."""
import csv
import gzip
import hashlib
import struct
from collections import Counter,defaultdict
from statistics import mean

from capture_residual_build import CFG,DB,DIST,FINAL,GATE,OUT,ROOT,SENSOR,banks,data,read,save,sha
from capture_residual_freeze import MATRIX,frozen
from capture_residual_math import expected,frames,held_pairs,keys
from dist_final_run import held_matcher
from dist_screen import audit_gz,counts
from goal_banks import ALL,ODD,TEST,input_rows
from goal_score import calibrated_path,cells
from noise_gate_final_score import archived,summarise
from noise_gate_screen import compare_raw,matcher,payload,setup


def sources(lock):
    result={};records=[]
    for r in read(GATE/'final-inputs.csv'):
        db,m,s,mask=r['db'],r['mode'],int(r['seed']),int(r['mask'])
        tagged,old=ROOT/r['bank'],ROOT/r['original']
        assert sha(tagged)==r['sha256'] and sha(old)==r['original_sha256']
        manifest,imgs=input_rows(db,m,s)
        selected=[x for x in imgs if mask&(1<<(int(x['finger'])-101))]
        assert all(banks.digest(ROOT/x['path'])==x['tiff_sha256'] for x in selected)
        wire=tagged if lock['arm']=='half' else old
        result[db,m,s]=wire,old
        records.append(dict(db=db,mode=m,seed=s,mask=mask,images=len(selected),bank=str(wire.relative_to(ROOT)),
            bank_sha256=sha(wire),original=str(old.relative_to(ROOT)),original_sha256=sha(old),manifest_sha256=banks.digest(manifest)))
    save(OUT/'final-inputs.csv',records)
    return result


def evaluate():
    lock=frozen();setup()
    source=sources(lock);dll=matcher(FINAL);dist=matcher(DIST)
    primary=[(m,s,'both') for m,s in cells(TEST)]
    scenarios=primary+[('g40',s,d) for s in TEST for d in ('enroll','probe')]+[(f'rot{a}',0,'probe') for a in (-15,-10,-5,0,5,10,15)]
    held=CFG['held_ids'];full=list(range(101,111))
    rows=[];audits=[];shifts=[];compat=[];calibrators=[];totals=Counter()
    for db in DB:
        history=archived(db);clean={}
        fairpath,fairmat=held_matcher(db)
        fair=matcher(fairpath)
        calibrators.append(dict(db=db,dll=str(fairpath.relative_to(ROOT)),dll_sha256=sha(fairpath),
            coefficients=str(fairmat.relative_to(ROOT)),coefficients_sha256=sha(fairmat),training_excludes='101|103|105|107|109'))
        archive=OUT/(db+'-pairs.csv.gz');changed=OUT/(db+'-changed.csv.gz');n=c=0
        with gzip.open(archive,'wt',newline='') as f,gzip.open(changed,'wt',newline='') as q:
            w,v=csv.writer(f),csv.writer(q)
            fields='db,split,coefficients,mode,seed,direction,angle,finger_a,shot_a,finger_b,shot_b,cutoff,dist,final,dist_accept,final_accept,dist_texture,dist_minutiae,texture,minutiae,effective_minutiae'.split(',')
            w.writerow(fields);v.writerow(fields)
            for m,s,d in scenarios:
                left,right=keys(m,s,d)
                lp,lo=source[db,*left];rp,ro=source[db,*right]
                l,r=payload(lp),payload(rp);oldl,oldr=payload(lo),payload(ro)
                for name,pkg,reader in [('package',calibrated_path(db,'package'),dist),('fair',fairmat,fair)]:
                    sets=[('held-5',held)]
                    if name=='package' and d=='both':sets.append(('all-10',full))
                    arm=lock['arm'] if db==SENSOR else 'dist'
                    x=frames(lo,lp,pkg,MATRIX,arm,lock['cut'])
                    y=frames(ro,rp,pkg,MATRIX,arm,lock['cut'])
                    cut=lock['operating'][db][name]
                    results={}
                    for i,j in held_pairs(sets[-1][1]):
                        k,t0,m0,t1,m1,eff=expected(x,y,i,j,arm,db)
                        base=compare_raw(reader.KISA_Compare,oldl[i],oldr[j])
                        weight=.5 if db==DB[0] else .22
                        assert base==int(1000*(weight*t0+(1-weight)*m0)+.5)
                        final=compare_raw(dll.KISA_Compare,l[i],r[j]) if name=='package' else k
                        assert final==k and (db==SENSOR or base==final),(db,m,s,i,j)
                        results[i,j]=(base,final,t0,m0,t1,m1,eff)
                    if name=='package' and db==SENSOR and d=='both' and m in ('clean','g40'):
                        for a,b,role in [(lo,rp,'old-new'),(lp,ro,'new-old')]:
                            p1,p2=payload(a),payload(b)
                            e1=frames(lo,a,pkg,MATRIX,arm,lock['cut']);e2=frames(ro,b,pkg,MATRIX,arm,lock['cut'])
                            obs=[]
                            for i,j in held_pairs(held):
                                score=compare_raw(dll.KISA_Compare,p1[i],p2[j])
                                assert score==expected(e1,e2,i,j,arm,db)[0]
                                obs.append((i,j,score,cut))
                            compat.append(dict(db=db,mode=m,seed=s,direction=role,pairs=len(obs),differences=0,fixed_threshold=cut/1000,**counts(obs)))
                    for split,ids in sets:
                        selected={ij:results[ij] for ij in held_pairs(ids)}
                        assert {ij:v[0] for ij,v in selected.items()}==history.pop((split,name,m,s,d))
                        if split=='held-5':
                            final_scores={ij:v[1] for ij,v in selected.items()}
                            if m=='clean':clean[name]=final_scores
                            if m=='rot0':assert final_scores==clean[name]
                        meta=dict(db=db,split=split,coefficients=name,mode=m,seed=s,direction=d,angle=int(m[3:]) if m.startswith('rot') else 0)
                        for k,label in enumerate(('dist','final')):
                            obs=[(i,j,z[k],cut) for (i,j),z in selected.items()]
                            rows.append(dict(**meta,arm=label,fixed_threshold=cut/1000,
                                threshold_source='dist original even IDs, same sensor calibration',**counts(obs)))
                        if name=='package' and d=='both':totals[split]+=len(selected)
                        counter=Counter()
                        for (i,j),(base,final,t0,m0,t1,m1,eff) in selected.items():
                            oa,na=base>=cut,final>=cut
                            rec=[*meta.values(),101+i//8,i%8+1,101+j//8,j%8+1,cut,base,final,int(oa),int(na),t0,m0,t1,m1,eff]
                            w.writerow(rec);n+=1
                            if base!=final:counter['changed_score']+=1
                            if oa!=na:
                                counter[('recovered_' if na==(i//8==j//8) else 'new_')+('fr' if i//8==j//8 else 'fa')]+=1
                                v.writerow(rec);c+=1
                        shifts.append(dict(**meta,**{k:counter[k] for k in ('changed_score','new_fa','recovered_fa','new_fr','recovered_fr')}))
        assert not history
        audits.extend([audit_gz(archive,n),audit_gz(changed,c)])
        print('final',db,n,'changes',c,flush=True)
    assert totals=={'held-5':72540,'all-10':293880}
    for name,table in [('final-cells',rows),('final-summary',summarise(rows)),('final-archives',audits),('final-compatibility',compat),
                       ('final-error-shifts',shifts),('held-calibrators',calibrators)]:save(OUT/(name+'.csv'),table)
    groups=defaultdict(list)
    for r in rows:
        if r['split']=='held-5':groups[r['db'],r['coefficients'],r['arm'],r['mode'],r['direction']].append(r)
    save(OUT/'final-conditions.csv',[dict(db=db,coefficients=lab,arm=a,mode=m,direction=d,eer_pct=mean(r['eer_pct'] for r in group),
            fa=sum(r['fa'] for r in group),fr=sum(r['fr'] for r in group)) for (db,lab,a,m,d),group in groups.items()])


def audit_final():
    frozen()
    fresh={(r['db'],r['mode'],r['seed']):r for r in read(OUT/'direct-held.csv')}
    cells_table={tuple(r[k] for k in ('db','split','coefficients','mode','seed','direction','arm')):r for r in read(OUT/'final-cells.csv')}
    verified=[]
    for receipt in read(OUT/'final-archives.csv'):
        p=OUT/receipt['path']
        assert {k:str(v) for k,v in audit_gz(p,int(receipt['rows'])).items()}==receipt
        if p.name.endswith('-changed.csv.gz'):continue
        groups=defaultdict(list)
        with gzip.open(p,'rt',newline='') as f:
            for r in csv.DictReader(f):
                i=(int(r['finger_a'])-101)*8+int(r['shot_a'])-1
                j=(int(r['finger_b'])-101)*8+int(r['shot_b'])-1
                a,b,cut=(int(r[k]) for k in ('dist','final','cutoff'))
                assert i<j and (a>=cut)==int(r['dist_accept']) and (b>=cut)==int(r['final_accept'])
                key=tuple(r[k] for k in ('db','split','coefficients','mode','seed','direction'))
                groups[key].append((i,j,a,b,cut))
        for key,obs in groups.items():
            db,split,lab,m,s,d=key
            assert len(obs)==len({(i,j) for i,j,*_ in obs})==(780 if split=='held-5' else 3160)
            for arm in ('dist','final'):
                row=cells_table.pop((*key,arm))
                metrics=counts([(i,j,a if arm=='dist' else b,cut) for i,j,a,b,cut in obs])
                assert all(abs(v-float(row[k]))<1e-10 for k,v in metrics.items())
            if (split,lab,d)==('held-5','package','both'):
                digest=hashlib.sha256()
                for i,j,_,b,_ in sorted(obs):digest.update(struct.pack('<BBH',i,j,b))
                row=fresh.pop((db,m,s))
                assert row['score_sha256']==digest.hexdigest() and sha(ROOT/row['path'])==row['template_sha256']
                verified.append(dict(db=db,mode=m,seed=s,pairs=len(obs),differences=0,sha256=digest.hexdigest()))
    assert not cells_table and not fresh and len(verified)==93 and sum(r['pairs'] for r in verified)==72540
    save(OUT/'held-score-audit.csv',verified)


if __name__=='__main__':evaluate()
