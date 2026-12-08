"""Acquire FVC2004 development scores from both orientations with the deployed DLL."""
import csv
import ctypes as ct
import gzip
import hashlib
import io
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path
from time import perf_counter

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
sys.path.insert(0, str(ROOT / 'tools/noisy_kisa'))
from dist_screen import audit_gz, counts, eer
from goal_banks import HEADER, MODEL, read, save, sha
from goal_score import calibrated_path
from noise_gate_screen import compare_raw, matcher
from repair_crosscheck_inputs import decoded, extract, extractor, input_rows, scenarios
from repair_crosscheck_validate import Frames, wire

CFG = json.loads((OUT/'protocol.json').read_text())
assert sha(OUT/'protocol.json') == 'c3c9a0b9ed57d537712e1327d47065bb8c2c8ebe75aad7a29f9a9a1204dca4b4'
DB = CFG['db']
HISTORY = ROOT/'log/fvc2004-repair-crosscheck-validation'
# The comparison arm stays on the pre-reflection release after deployment.
DIST = ROOT/json.loads((HISTORY/'frozen.json').read_text())['path']
CELLS = scenarios(CFG['seeds'])
MATRIX = calibrated_path(DB,'package')

def finger(i):
    return 101+i//8

def archive(name, rows):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
    path = OUT/name
    path.write_bytes(gzip.compress(stream.getvalue().encode('ascii'),mtime=0))
    return audit_gz(path,len(rows))

def original_units(frame, residual, matrix):
    data = bytes(frame)
    assert data[:6] == b'DPRC\x01\x03' and len(data) == 8 + 2056*data[6]
    arr = (ct.c_float*512).from_buffer_copy(data[16:2064])
    residual(arr,matrix)
    units = []
    for first in (0,256):
        branch = arr[first:first+256]
        scale = math.sqrt(sum(x*x for x in branch))
        assert scale>0
        units.extend(x/scale for x in branch)
    return units

def main():
    frozen = json.loads((HISTORY/'frozen.json').read_text())
    assert sha(DIST) == frozen['dll'] == CFG['baseline']
    assets = {'runtime':DIST.with_name('onnxruntime.dll'),'model':MODEL,'coefficients':HEADER}
    assert all(sha(p)==frozen[k] for k,p in assets.items())
    helper = ROOT/'build/fvc2004-restore-ridges/restore-math.dll'
    receipts = read(ROOT/'log/fvc2004-restore-ridges/reproduction.csv')
    assert any(r['path']==str(helper.relative_to(ROOT)) and r['sha256']==sha(helper) for r in receipts)
    matrix_receipts = read(ROOT/'log/fvc2004-point-repeatability/reproduction.csv')
    assert any(r['path']==str(MATRIX.relative_to(ROOT)) and r['sha256']==sha(MATRIX) for r in matrix_receipts)
    matrix = (ct.c_float*16384).from_buffer_copy(MATRIX.read_bytes())
    residual = ct.CDLL(str(helper)).residual
    residual.argtypes = [ct.c_void_p,ct.c_void_p]
    residual.restype = None
    save(OUT/'assets.csv',[dict(role=k,path=str(p.relative_to(ROOT)),sha256=sha(p))
        for k,p in {'dll':DIST,**assets,'matrix':MATRIX,'math':helper,'protocol':OUT/'protocol.json'}.items()])
    deployment = extractor(DIST)
    comparator = matcher(DIST).KISA_Compare
    bank = Frames('dev')
    old_pairs = HISTORY/'development-pairs.csv.gz'
    assert sha(old_pairs) == frozen['development_archive']['sha256']
    with gzip.open(old_pairs,'rt') as stream:
        expected = {(r['mode'],int(r['seed']),int(r['finger_a']),int(r['shot_a']),int(r['finger_b']),int(r['shot_b'])):
                    int(r['dll']) for r in csv.DictReader(stream)}
    unique = {}
    images = {}
    for mode,seed in CELLS:
        images[mode,seed] = {}
        for row in input_rows(DB,mode,seed)[1]:
            ident,shot = int(row['finger']),int(row['shot'])
            if ident not in CFG['ids']:
                continue
            path,key = ROOT/row['path'],row['tiff_sha256']
            assert sha(path)==key
            unique.setdefault(key,(path,shot))
            images[mode,seed][(ident-101)*8+shot-1] = key

    def reflect(item):
        key,(path,shot) = item
        typ,pixels = decoded(path)
        assert typ==3
        raw = pixels.raw
        mirrored = b''.join(raw[start:start+640][::-1] for start in range(0,len(raw),640))
        assert len(mirrored)==480*640
        data,ms = extract(deployment,(typ,ct.create_string_buffer(mirrored)),shot%2==0)
        return key,wire(data),dict(tiff_sha256=key,mirror_pixels_sha256=hashlib.sha256(mirrored).hexdigest(),
            template_sha256=hashlib.sha256(data).hexdigest(),size=len(data),extract_ms=ms)

    start = perf_counter()
    reflected = {}
    measured = []
    with ThreadPoolExecutor(max_workers=4) as workers:
        for key,frame,record in workers.map(reflect,unique.items()):
            reflected[key] = frame
            measured.append(record)
            if len(measured)%100==0:
                print('Reflected TIFFs:',len(measured),'/',len(unique),flush=True)
    save(OUT/'extraction.csv',measured)
    pair_rows = []
    features = {}
    for mode,seed in CELLS:
        frames,_ = bank.load(DB,mode,seed)
        assert frames.keys()==images[mode,seed].keys() and len(frames)==40
        for i,key in images[mode,seed].items():
            if key not in features:
                features[key] = original_units(frames[i],residual,matrix)
        for i,j in combinations(sorted(frames),2):
            a,b = images[mode,seed][i],images[mode,seed][j]
            base = compare_raw(comparator,frames[i],frames[j])
            assert base==expected[mode,seed,finger(i),i%8+1,finger(j),j%8+1]
            mirror = compare_raw(comparator,reflected[a],reflected[b])
            if len(frames[i])==len(frames[j])==2064:
                dot = [sum(x*y for x,y in zip(features[a][k:k+256],features[b][k:k+256])) for k in (0,256)]
                assert int(500*(1+.22*dot[0]+.78*dot[1])+.5)==base
            pair_rows.append(dict(mode=mode,seed=seed,i=i,j=j,release=base,reflected=mirror))
    rec = archive('native-pairs.csv.gz',pair_rows)
    cache = ROOT/'build/fvc2004-reflection-typicality'
    cache.mkdir(exist_ok=True)
    store = cache/'dev-features.json.gz'
    store.write_bytes(gzip.compress(json.dumps(dict(features=features,images=[
        dict(mode=m,seed=s,hashes=v) for (m,s),v in images.items()]),separators=(',',':')).encode(),mtime=0))
    info = dict(native=rec,feature_file=str(store.relative_to(ROOT)),feature_sha256=sha(store),
                images=len(features),elapsed_seconds=perf_counter()-start,baseline_pair_differences=0)
    (OUT/'acquisition.json').write_text(json.dumps(info,indent=2))
    print('Verified fresh native scores',len(pair_rows),'development pairs;',len(features),'distinct inputs',flush=True)

if __name__=='__main__':
    main()
