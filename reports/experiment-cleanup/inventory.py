from pathlib import Path
import os,sys,stat,csv,json,hashlib,shutil
root=Path.cwd().resolve()
exp=root/'experiments'
k=exp/'noisy-kisa'
out=root/'reports/experiment-cleanup'
keep={'adapter-holdout-0-60','adapter-holdout-1-60','fvc-benchmark-adapters-held-0','fvc-benchmark-adapters-held-1'}
seeds={10501,10513,10529,10531,10559,13217,13219,13513}
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def put(p,rows):
    rows=list(rows)
    with p.open('w',newline='',encoding='utf-8-sig') as f:
        if rows:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def walk(p):
    for r,ds,fs in os.walk(p,onerror=lambda e:(_ for _ in ()).throw(e)):
        for d in ds[:]:
            if (Path(r)/d).lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT: ds.remove(d)
        for n in fs:
            f=Path(r)/n
            if not f.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:yield f
def snapshot(stage):
    folders={}
    for f in walk(exp):
        key=f.relative_to(exp).parts[0]
        folders[key]=folders.get(key,0)+f.stat().st_size
    (out/f'storage-{stage}.json').write_text(json.dumps(dict(experiments_bytes=sum(folders.values()),drive_free_bytes=shutil.disk_usage(exp).free,folders=folders),indent=2))
    protect=set()
    for d in [root/'dist',root/'build/fvc-noise-candidate',root/'build/fvc-goal-roi',k/'fvc-eer-goal',*[k/'dll'/n for n in keep]]:
        protect.update(p for p in walk(d) if p.suffix.lower() in ('.dll','.py','.json','.csv','.cpp','.h'))
    protect.update(walk(root/'data/fvc'));protect.update(walk(root/'models/release'))
    for s in sorted(seeds):
        protect.add(k/f'manifest-{s}.csv')
        for d in (k/'images').glob(f'*-{s}'):protect.update(walk(d))
    protect.update([k/'manifest.csv',k/'fvc-pair-preprocessing-trial/evaluate.py',k/'fvc2002-exposure-split-check/branch-inspect.exe',k/'research/noisy_compare.exe',k/'research/noisy_capture.exe'])
    for fold in (0,1):protect.update([k/f'all-sensor-60/held-{fold}.h',k/f'fvc2002-adapter-60/adapter-holdout-{fold}-60/continued.h'])
    put(out/f'protected-{stage}.csv',(dict(path=str(p),bytes=p.stat().st_size,sha256=sha(p)) for p in sorted(protect)))
if __name__=='__main__':snapshot(sys.argv[1])
