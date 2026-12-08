"""Score the hash-locked candidate and release on the same held and full DB pairs."""
import csv
import gzip
import hashlib
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from statistics import mean
from acquire import CFG, DB, DIST, HISTORY, OUT, ROOT, Frames, audit_gz, compare_raw, counts, decoded, extractor, finger, input_rows, matcher, read, save, scenarios, sha
from build import DLL
from native_check import Inputs,api_extract,built
from goal_banks import DB as DBS, TEST

def protected():
    build=built()
    lock=json.loads((OUT/'frozen.json').read_text())
    assert all(lock[k]==v for k,v in build.items()) and lock['parity_hash']==sha(OUT/'native-fold-parity.csv')
    assert lock['development_pairs']==15600 and lock['fold_differences']==lock['fixed_development_differences']==0
    return lock

def regression_images(db,table,bank,api):
    unique={}
    for (m,s),rows in table.items():
        old,_=bank.load(db,m,s)
        for r in rows:
            i=(int(r['finger'])-101)*8+int(r['shot'])-1
            path,key=ROOT/r['path'],r['tiff_sha256']
            expected=hashlib.sha256(bytes(old[i])).hexdigest()
            previous=unique.setdefault(key,(path,expected,int(r['shot'])))
            assert expected==previous[1] and sha(path)==key
    def verify(item):
        key,(path,expected,shot)=item
        data,ms=api_extract(api,decoded(path),shot%2==0)
        assert len(data)==2056 and hashlib.sha256(data).hexdigest()==expected
        return dict(db=db,input_sha256=key,release_template=expected,candidate_template=expected,bytes=len(data),ms=ms)
    records=[]
    with ThreadPoolExecutor(max_workers=4) as workers:
        for r in workers.map(verify,unique.items()):
            records.append(r)
            if len(records)%400==0:print(db,'unchanged extracted templates',len(records),'/',len(unique),flush=True)
    save(OUT/(db+'-template-regression.csv'),records)
    return len(records)

def summarize(cells, splits=('held-5', 'all-10')):
    result=[]
    for split in splits:
        for arm in ('dist','candidate'):
            macro=[]
            for db in DBS:
                records=[r for r in cells if (r['db'],r['arm'],r['split'])==(db,arm,split)]
                assert len(records)==31
                clean=next(r for r in records if r['mode']=='clean')
                by_mode=defaultdict(list)
                for r in records:
                    if r['mode']!='clean':by_mode[r['mode']].append(r['eer_pct'])
                assert len(by_mode)==6 and all(len(v)==5 for v in by_mode.values())
                row=dict(split=split,arm=arm,db=db,clean=clean['eer_pct'],noise=mean(mean(v) for v in by_mode.values()),
                    fa=sum(r['fa'] for r in records),fr=sum(r['fr'] for r in records))
                macro.append(row);result.append(row)
            result.append(dict(split=split,arm=arm,db='macro',clean=mean(r['clean'] for r in macro),
                noise=mean(r['noise'] for r in macro),fa=sum(r['fa'] for r in macro),fr=sum(r['fr'] for r in macro)))
    return result

def main():
    lock=protected()
    baseline=Frames('final')
    candidate=Inputs(lock)
    new_cmp=matcher(DLL).KISA_Compare;old_cmp=matcher(DIST).KISA_Compare
    protocol=scenarios(TEST)
    history={(r['db'],r['mode'],int(r['seed']),r['split']):r for r in read(ROOT/'log/fvc2004-repair-crosscheck-deployment/deployed-cells.csv')}
    cells=[];archives=[];checks=[];compat=[]
    for db in (DB, *[name for name in DBS if name != DB]):
        table={(m,s):input_rows(db,m,s)[1] for m,s in protocol}
        if db==DB:
            receipts=candidate.capture((r for rows in table.values() for r in rows),'final')
        else:
            regression_images(db,table,baseline,candidate.api)
        p=OUT/(db+'-final-pairs.csv.gz')
        with gzip.open(p,'wt',newline='',compresslevel=5) as stream:
            writer=csv.writer(stream)
            writer.writerow('mode seed finger_a shot_a finger_b shot_b held dist candidate cutoff'.split())
            for m,s in protocol:
                base,_=baseline.load(db,m,s);rows=table[m,s]
                # For sensors 1 and 2 the full candidate bytes were verified above for every image.
                frames=candidate.load(rows,receipts) if db==DB else base
                if db==DB:
                    for r in rows:
                        i=(int(r['finger'])-101)*8+int(r['shot'])-1
                        assert receipts[r['tiff_sha256']]['original_sha256']==hashlib.sha256(bytes(base[i])).hexdigest()
                cut=lock['thresholds'][db]
                observations=defaultdict(list);diff=0;changes_held=0;cross=0
                for i,j in combinations(range(80),2):
                    old=compare_raw(old_cmp,base[i],base[j]);new=compare_raw(new_cmp,frames[i],frames[j])
                    held=finger(i)%2==finger(j)%2==1
                    diff+=int(old!=new);changes_held+=int(held and old!=new)
                    writer.writerow([m,s,finger(i),i%8+1,finger(j),j%8+1,int(held),old,new,cut])
                    for arm,value in (('dist',old),('candidate',new)):
                        obs=(i,j,value,cut)
                        observations['all-10',arm].append(obs)
                        if held:observations['held-5',arm].append(obs)
                    if db==DB and held and (m,s) in [('clean',0),('impulse',TEST[0])]:
                        assert compare_raw(new_cmp,base[i],frames[j])==compare_raw(new_cmp,frames[i],base[j])==old
                        cross+=1
                if cross:compat.append(dict(db=db,mode=m,seed=s,held_pairs=cross,old_new_differences=0,new_old_differences=0))
                if db!=DB:assert diff==0
                checks.append(dict(db=db,mode=m,seed=s,all_pairs=3160,held_pairs=780,
                    all_score_changes=diff,held_score_changes=changes_held))
                for (split,arm),obs in observations.items():
                    assert len(obs)==(3160 if split=='all-10' else 780)
                    cell=counts(obs)
                    if arm=='dist':
                        expected=history[db,m,s,split]
                        assert all(abs(value-float(expected[k]))<1e-10 for k,value in cell.items())
                    cells.append(dict(db=db,mode=m,seed=s,split=split,arm=arm,direction='both',fixed_threshold=cut/1000,**cell))
        archives.append(audit_gz(p,len(protocol)*3160))
        print('Direct comparison completed',db,flush=True)
    assert len(checks)==93 and sum(x['held_pairs'] for x in checks)==72540
    assert len(cells)==372 and len(compat)==2
    save(OUT/'final-cells.csv',cells);save(OUT/'final-archives.csv',archives);save(OUT/'score-changes.csv',checks)
    save(OUT/'final-compatibility.csv',compat)
    summaries=summarize(cells);save(OUT/'final-summary.csv',summaries)
    for row in summaries:
        if row['db'] in (DB,'macro'):print(row,flush=True)

if __name__=='__main__':
    main()
