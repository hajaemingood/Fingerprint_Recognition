"""Read the submitted pair archive with the historical metric and verify protected assets."""
import ast
import csv
import io
import json
from collections import Counter
from itertools import combinations
from zipfile import ZipFile

from goal_banks import DB, FINAL, K, LIBS, MODEL, OUT, ROOT, TEST, read, save, sha
from goal_score import NOISE, cells


def historical_metric():
    source = K/'fvc-pair-preprocessing-trial/evaluate.py'
    tree = ast.parse(source.read_text(encoding='utf-8-sig'))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name=='metric')
    env = {'Counter':Counter}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), 'exec'), env)
    return env['metric']


def assets():
    lock = json.loads((OUT/'frozen.json').read_text())
    checks = [(ROOT/r['path'], r['sha256_after'], 'previous protected snapshot')
              for r in read(ROOT/'reports/experiment-cleanup/protected-dll-comparison.csv')]
    checks += [(ROOT/r['path'],r['sha256'],'start of experiment') for r in read(OUT/'baseline-assets.csv')]
    checks += [(p,lock[k],'frozen before final scoring') for p,k in (
        (LIBS['final'],'sha256'),(FINAL/'onnxruntime.dll','runtime_sha256'),(MODEL,'model_sha256'),
        (OUT/'settings/adapters.h','coefficients_sha256'),(OUT/'settings/fusion.h','fusion_sha256'),
        (OUT/'settings/source.patch','patch_sha256'))]
    out = []
    for p,expected,source in checks:
        actual = sha(p)
        assert actual == expected, p
        out.append(dict(path=str(p.relative_to(ROOT)),source=source,expected_sha256=expected,actual_sha256=actual))
    save('verified-assets.csv',out)
    sources=[p for p in (ROOT/'tools/noisy_kisa').glob('goal*') if p.suffix in ('.cpp','.py')]
    sources.extend(ROOT/p for p in ('tools/noisy_kisa/verify_held_dll.cmd','tools/noisy_kisa/id_train.cpp',
                   'tools/noise/image_transform.cpp','tools/fvc/tiff_image.cpp',
                   'experiments/noisy-kisa/fvc-pair-preprocessing-trial/evaluate.py',
                   'experiments/noisy-kisa/fvc2002-adapter-60/adapter-holdout-0-60/continued.h',
                   'experiments/noisy-kisa/all-sensor-60/held-0.h'))
    save('evaluation-source-hashes.csv',[dict(path=str(p.relative_to(ROOT)),sha256=sha(p)) for p in sorted(sources)])


def archive():
    metric = historical_metric()
    rows = read(OUT/'final-cells.csv')
    rotation = read(OUT/'rotation-held.csv')
    expected = set(combinations(range(80),2))
    odd = {p for p in expected if not any(i//8%2 for i in p)}
    files = {}
    for r in rows:
        name = "{arm}/{db}/{mode}-{seed}-{orientation}.csv".format_map(r)
        files.setdefault(name, []).append(r)
    for r in rotation:
        name = "rotation/{db}/{mode}-{orientation}.csv".format_map(r)
        files[name] = [r]
    primary = [r for r in rows if r['arm']=='final' and r['split']=='held-5' and r['orientation']=='nn']
    assert len(primary)==len(DB)*(1+len(NOISE)*len(TEST))
    assert {(r['db'],r['mode'],int(r['seed'])) for r in primary}=={(db,m,s) for db in DB for m,s in cells(TEST)}
    output = []
    with ZipFile(OUT/'native-pairs.zip') as z:
        assert set(z.namelist())==set(files) and len(z.namelist())==len(files)
        for name,stats in files.items():
            raw = z.read(name)
            entries = list(csv.DictReader(io.StringIO(raw.decode())))
            pairs = {}
            for r in entries:
                a,b = tuple(8*(int(r['finger_'+side])-101)+int(r['shot_'+side])-1 for side in ('a','b'))
                pairs[a,b] = int(r['kisa_milliscore'])
            held_only = name.startswith('rotation/') or name.split('/',1)[0].endswith('-held-adapter')
            assert len(pairs)==len(entries) and set(pairs)==(odd if held_only else expected), name
            for row in stats:
                fold = 'full' if row['split']=='all-10' else 0
                actual = metric(pairs,fold,round(1000*float(row['fixed_cutoff'])))
                for key,v in actual.items():
                    assert abs(v-float(row[key]))<1e-9, (name,key,v,row[key])
                output.append(dict(entry=name,split=row['split'],genuine=row['genuine'],impostor=row['impostor'],
                                   archive_crc32=f'{z.getinfo(name).CRC:08x}',eer_pct=actual['eer_pct'],
                                   same_eer_cutoff_far_frr=True))
    save('archive-verification.csv',output)


if __name__ == '__main__':
    assets()
    archive()
    print('Historical EER, fixed operating point, pair membership and protected hashes verified.')
