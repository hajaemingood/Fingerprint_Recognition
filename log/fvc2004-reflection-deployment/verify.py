"""Re-enroll the FVC2004 originals, then score the frozen protocol using the installed DLL."""
import csv
import ctypes as ct
import gzip
import hashlib
import json
import sys
from collections import defaultdict
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
STUDY = HERE.parent/'fvc2004-reflection-typicality'
sys.path.insert(0, str(STUDY))
from acquire import DB, Frames, compare_raw, counts, decoded, extractor, finger, input_rows, matcher, read, save, scenarios, sha, wire
from build import DLL, WORK
from final import DBS, TEST, protected, summarize
from native_check import api_extract

LIVE = ROOT/'dist/IndustryAlgorithm.dll'


def module_path(handle):
    get_path = ct.windll.kernel32.GetModuleFileNameW
    get_path.argtypes = (ct.c_void_p, ct.c_wchar_p, ct.c_uint)
    name = ct.create_unicode_buffer(32768)
    assert get_path(handle, name, len(name))
    return Path(name.value)


def main():
    lock = protected()
    previous = json.loads((HERE.parent/'fvc2004-repair-crosscheck-validation/frozen.json').read_text())
    packages = [('installed', LIVE, lock['dll']), ('approved', DLL, lock['dll']),
                ('rollback', ROOT/previous['path'], lock['baseline'])]
    assets = []
    for role, dll, digest in packages:
        for path, expected in [(dll, digest), (dll.with_name('onnxruntime.dll'), lock['runtime'])]:
            assert sha(path) == expected
            assets.append(dict(role=role, path=str(path.relative_to(ROOT)), sha256=expected))
    api = extractor(LIVE)
    assert module_path(api._handle).samefile(LIVE)
    native = matcher(LIVE)
    assert native._handle == api._handle
    historic = Frames('final')
    archive_receipts = {r['path']:r for r in read(STUDY/'final-archives.csv')}
    templates = {r['input_sha256']:r for r in read(STUDY/'final-templates.csv')}
    expected_cells = {(r['db'],r['mode'],int(r['seed']),r['split'],r['arm']):r for r in read(STUDY/'final-cells.csv')}
    cells, fresh, enrollments, verified = [], [], [], []
    for db in (DB, *[d for d in DBS if d != DB]):
        archive = STUDY/(db+'-final-pairs.csv.gz')
        assert sha(archive) == archive_receipts[archive.name]['sha256']
        if db != DB:
            regression = {r['input_sha256']:r['candidate_template']
                          for r in read(STUDY/(db+'-template-regression.csv'))}
        with gzip.open(archive, 'rt', newline='') as stream:
            scores = csv.DictReader(stream)
            for mode, seed in scenarios(TEST):
                records = input_rows(db, mode, seed)[1]
                if db == DB:
                    frames = {}
                else:
                    frames, _ = historic.load(db, mode, seed)
                for r in records:
                    ident, shot = int(r['finger']), int(r['shot'])
                    idx = (ident-101)*8 + shot-1
                    key = r['tiff_sha256']
                    if db == DB:
                        cache = WORK/'templates'/lock['dll']/(key+'.bin')
                        receipt = templates[key]
                        assert receipt['dll']==lock['dll'] and receipt['runtime']==lock['runtime']
                        assert sha(cache)==receipt['template_sha256']
                        frames[idx] = wire(cache.read_bytes())
                    else:
                        assert hashlib.sha256(bytes(frames[idx])).hexdigest()==regression[key]
                    all_originals = db == DB and mode == 'clean'
                    representative = (ident in (101,103) and shot==1 and
                                      (mode,seed) in [('clean',0),('g40',TEST[0]),('impulse',TEST[0])])
                    if all_originals or representative:
                        path = ROOT/r['path']
                        assert sha(path) == key
                        image = decoded(path)
                        expected = bytes(frames[idx])
                        data, _ = api_extract(api, image, False)
                        assert data == expected
                        frames[idx] = wire(data)
                        if representative:
                            assert api_extract(api, image, True)[0] == expected
                        fresh.append(dict(db=db,mode=mode,seed=seed,finger=ident,shot=shot,
                            input_sha256=key,enroll=1,attempt=int(representative),template_differences=0))
                        if all_originals:
                            enrollments.append(dict(finger=ident,shot=shot,source=r['path'],
                                template=str(cache.relative_to(ROOT)),template_sha256=receipt['template_sha256'],bytes=len(data)))
                assert set(frames) == set(range(80))
                observations = defaultdict(list)
                changes = 0
                cut = lock['thresholds'][db]
                for i,j in combinations(range(80),2):
                    rec = next(scores)
                    assert (rec['mode'],int(rec['seed']),int(rec['finger_a']),int(rec['shot_a']),int(rec['finger_b']),int(rec['shot_b'])) == (
                        mode,seed,finger(i),i%8+1,finger(j),j%8+1)
                    value = compare_raw(native.KISA_Compare,frames[i],frames[j])
                    assert value == int(rec['candidate']) and cut == int(rec['cutoff'])
                    old = int(rec['dist'])
                    changes += int(old!=value)
                    held = finger(i)%2==1 and finger(j)%2==1
                    assert int(held)==int(rec['held'])
                    for arm,score in [('dist',old),('candidate',value)]:
                        observation = (i,j,score,cut)
                        observations['all-10',arm].append(observation)
                        if held:observations['held-5',arm].append(observation)
                if db != DB:assert changes==0
                for (split,arm),obs in observations.items():
                    metrics = counts(obs)
                    before = expected_cells.pop((db,mode,seed,split,arm))
                    assert len(obs)==(780 if split=='held-5' else 3160)
                    assert all(abs(v-float(before[k]))<1e-10 for k,v in metrics.items())
                    cells.append(dict(db=db,mode=mode,seed=seed,split=split,arm=arm,
                                      fixed_threshold=cut/1000,**metrics))
                verified.append(dict(db=db,mode=mode,seed=seed,all_pairs=3160,held_pairs=780,
                                     mismatches_from_approved=0,changes_from_previous=changes))
            assert next(scores,None) is None
        print(db,'97,960 installed-DLL comparisons verified',flush=True)
    get_handle = ct.windll.kernel32.GetModuleHandleW
    get_handle.argtypes = [ct.c_wchar_p]
    get_handle.restype = ct.c_void_p
    runtime = get_handle('onnxruntime.dll')
    assert runtime and module_path(runtime).samefile(LIVE.with_name('onnxruntime.dll'))
    assert not expected_cells and len(verified)==93 and len(enrollments)==80
    summary = summarize(cells)
    for row in summary:
        row['version']='installed' if row.pop('arm')=='candidate' else 'previous'
    save(HERE/'summary.csv',summary)
    save(HERE/'cells.csv',[{k:v for k,v in r.items() if k!='arm'} for r in cells if r['arm']=='candidate'])
    save(HERE/'pair-verification.csv',verified)
    save(HERE/'fresh-api.csv',fresh)
    save(HERE/'fvc2004-enrollments.csv',enrollments)
    save(HERE/'package.csv',assets)
    print('Verified 93 cells and 293,880 pairs, including 72,540 held pairs.',flush=True)


if __name__=='__main__':
    main()
