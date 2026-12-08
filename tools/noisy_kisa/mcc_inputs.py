"""Build the native cylinder probe and extract the preregistered even-ID inputs."""
import json
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

from goal_banks import HEADER, MODEL, ROOT, input_rows, read, run, save, sha

OUT = ROOT/'log/fvc2004-mcc'
WORK = ROOT/'build/fvc2004-mcc'
PROBE = WORK/'mcc-probe.exe'
CFG = json.loads((OUT/'protocol.json').read_text())
DB = CFG['sensor']
IDS = CFG['development']
NOISE = CFG['noise']
DEV = CFG['development_noise_seeds']
TRAIN = CFG['training_noise_seed']
PRIMARY = [('clean',0)] + [(m,s) for s in DEV for m in NOISE]
ALL = PRIMARY + [(m,TRAIN) for m in NOISE]
DIST = ROOT/'dist/IndustryAlgorithm.dll'
PRIOR = ROOT/'log/fvc2004-capture-residual'


def output_paths(mode, seed):
    return tuple(WORK/f'{mode}-{seed}-{suffix}.csv' for suffix in ('captures','pairs'))


def extract(cell):
    mode,seed = cell
    manifest,rows = input_rows(DB,mode,seed)
    inputs = sorted(((int(r['finger'])-101)*8+int(r['shot'])-1,r) for r in rows if int(r['finger']) in IDS)
    assert len(inputs)==40 and len({i for i,_ in inputs})==40
    for _,r in inputs:
        assert sha(ROOT/r['path'])==r['tiff_sha256'], r['path']
    started = perf_counter()
    captures,pairs = output_paths(mode,seed)
    run(PROBE,captures,pairs,input=''.join(f"{i} {r['path']}\n" for i,r in inputs),text=True)
    assert len(read(captures))==40 and len(read(pairs))==780
    return dict(mode=mode,seed=seed,images=40,manifest=str(manifest.relative_to(ROOT)),manifest_sha256=sha(manifest),
                capture_csv=captures.name,pair_csv=pairs.name,pair_sha256=sha(pairs),seconds=perf_counter()-started)


def main():
    WORK.mkdir(parents=True,exist_ok=True)
    assert sha(DIST)==CFG['baseline']
    source = ROOT/'tools/noisy_kisa/mcc_probe.cpp'
    run('g++','-std=c++17','-O3','-Wl,--no-insert-timestamp','-Iinclude','-Isrc','-Itools/fvc',
        source,'tools/fvc/tiff_image.cpp','-lwindowscodecs','-lole32','-luuid','-o',PROBE)
    assets = [DIST,DIST.with_name('onnxruntime.dll'),MODEL,HEADER,OUT/'protocol.json',source,
              ROOT/'src/feature/skeleton_minutiae.h',ROOT/'src/feature/median3.h',
              ROOT/'src/matching/minutiae_geometry.h',ROOT/'tools/fvc/tiff_image.cpp',
              ROOT/'tools/noisy_kisa/mcc_inputs.py',ROOT/'tools/noisy_kisa/mcc_evaluate.py',PROBE]
    save(OUT/'assets.csv',[dict(path=str(p.relative_to(ROOT)),sha256=sha(p),bytes=p.stat().st_size) for p in assets])
    first = extract(PRIMARY[0])
    print(f"Clean: 40 captures, 780 pairs, {first['seconds']:.2f} s",flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        receipts = [first,*pool.map(extract,ALL[1:])]
    save(OUT/'inputs.csv',receipts)


if __name__ == '__main__':
    main()
