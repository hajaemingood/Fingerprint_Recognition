"""Read-only deployment check against the frozen study's TIFF and score receipts."""
import csv
import ctypes as ct
import gzip
import json
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT/'tools/noisy_kisa'))
from dist_screen import counts
from goal_banks import DB, TEST, input_rows, read, save, sha
from noise_gate_screen import compare_raw, matcher
from repair_crosscheck_inputs import decoded, extract, extractor, scenarios
from repair_crosscheck_validate import Frames, OUT as STUDY, rejected, wire

LIVE = ROOT/'dist/IndustryAlgorithm.dll'


def main():
    lock = json.loads((STUDY/'frozen.json').read_text())
    prev = json.loads((ROOT/'log/fvc-dist-study/frozen.json').read_text())
    rollback = ROOT/prev['path']
    frozen = ROOT/lock['path']
    assets = [dict(role=role, path=str(p.relative_to(ROOT)), sha256=sha(p))
              for role,dll in [('live',LIVE),('approved',frozen),('rollback',rollback)]
              for p in (dll,dll.with_name('onnxruntime.dll'))]
    assert [r['sha256'] for r in assets] == [
        lock['dll'],lock['runtime'],lock['dll'],lock['runtime'],lock['baseline'],lock['runtime']]
    native = matcher(LIVE)
    getpath = ct.windll.kernel32.GetModuleFileNameW
    getpath.argtypes = [ct.c_void_p,ct.c_wchar_p,ct.c_uint]
    name = ct.create_unicode_buffer(32768)
    assert getpath(native._handle,name,len(name)) and Path(name.value).samefile(LIVE)
    compare = native.KISA_Compare
    images = Frames('final')
    rows = []
    legacy = matcher(rollback).KISA_Compare
    for db in DB:
        for mode,seed in [('clean',0),('impulse',TEST[0]),('g40',TEST[0])]:
            cached,parts = images.load(db,mode,seed)
            enroll = {}; probe = {}
            for r in input_rows(db,mode,seed)[1]:
                fid,shot = int(r['finger']),int(r['shot'])
                if fid not in (101,103) or shot > 4:continue
                i = (fid-101)*8+shot-1
                path = ROOT/r['path']
                assert sha(path)==r['tiff_sha256']
                image = decoded(path)
                for target,attempt in [(enroll,False),(probe,True)]:
                    data,_ = extract(extractor(LIVE),image,attempt)
                    assert data==bytes(cached[i])
                    target[i]=wire(data)
            pairs = list(combinations(sorted(enroll),2))
            assert len(pairs)==28
            for i,j in pairs:
                assert compare_raw(compare,enroll[i],probe[j])==compare_raw(compare,cached[i],cached[j])
                old = compare_raw(legacy,parts[i][0],parts[j][0])
                assert compare_raw(compare,parts[i][0],probe[j])==old
                assert compare_raw(compare,enroll[i],parts[j][0])==old
                if db==DB[-1]:
                    assert rejected(legacy,parts[i][0],probe[j])==(0,4,0.)
                    assert rejected(legacy,enroll[i],parts[j][0])==(0,4,0.)
            rows.append(dict(db=db,mode=mode,seed=seed,images=len(enroll),enrolls=len(enroll),
                attempts=len(probe),pairs=len(pairs),template_mismatches=0,
                mixed_template_comparisons=2*len(pairs),mixed_score_mismatches=0,
                rollback_reader_expected_rejections=2*len(pairs) if db==DB[-1] else 0))
    save(HERE/'fresh-api.csv',rows)
    expected = {(r['db'],r['mode'],r['seed'],r['split']):r for r in read(STUDY/'cells.csv')
                if r['arm']=='candidate' and r['direction']=='both'}
    checks=[]; remaining=Counter()
    archives = {r['path']:r for r in read(STUDY/'archives.csv')}
    for db in DB:
        archive = STUDY/(db+'-pairs.csv.gz')
        assert sha(archive)==archives[archive.name]['sha256']
        records=defaultdict(dict)
        with gzip.open(archive,'rt',newline='') as f:
            for r in csv.DictReader(f):
                if r['direction']!='both':continue
                i=(int(r['finger_a'])-101)*8+int(r['shot_a'])-1
                j=(int(r['finger_b'])-101)*8+int(r['shot_b'])-1
                records[r['mode'],int(r['seed'])][i,j]=int(r['candidate'])
        for mode,seed in scenarios(TEST):
            templates,_=images.load(db,mode,seed)
            truth=records.pop((mode,seed))
            held=[];full=[];cut=lock['thresholds'][db]
            for i,j in combinations(sorted(templates),2):
                score=compare_raw(compare,templates[i],templates[j])
                assert score==truth.pop((i,j)),(db,mode,seed,i,j)
                pair=(i,j,score,cut)
                full.append(pair)
                if i//8%2==0 and j//8%2==0:
                    held.append(pair)
                    genuine=i//8==j//8
                    if db==DB[-1] and (score>=cut)!=genuine:
                        remaining[mode,'fr' if genuine else 'fa',101+i//8,101+j//8]+=1
            assert not truth and (len(held),len(full))==(780,3160)
            for split,obs in [('held-5',held),('all-10',full)]:
                metrics=counts(obs)
                prior=expected.pop((db,mode,str(seed),split))
                assert all(abs(v-float(prior[k]))<1e-9 for k,v in metrics.items())
                checks.append(dict(db=db,mode=mode,seed=seed,split=split,pairs=len(obs),
                    mismatches=0,fixed_threshold=cut/1000,**metrics))
        assert not records
        print(db,'31 cells, 97960 archive-matched direct comparisons',flush=True)
    assert not expected and len(checks)==186
    save(HERE/'deployed-cells.csv',checks)
    save(HERE/'residual-finger-errors.csv',[dict(mode=m,error=e,finger_a=a,finger_b=b,count=n)
        for (m,e,a,b),n in sorted(remaining.items())])
    save(HERE/'package.csv',assets)


if __name__=='__main__':main()
