"""Extract the prespecified ridge evidence once per image condition, using only even IDs."""
from restore_ridges import *


def main():
    WORK.mkdir(parents=True,exist_ok=True)
    with ZipFile(HISTORY/'build-sources.zip') as z:
        text=z.read(LOCK['source_blobs'][r'src\feature\skeleton_minutiae.h']).decode().replace('\r\n','\n')
    old='int w, int h) {'
    assert text.count(old)==1 and text.count('    const int offsets[]')==1
    text=text.replace(old,'int w, int h, std::vector<unsigned char>* binary, std::vector<unsigned char>* confidence) {')
    text=text.replace('    const int offsets[]','    *binary=ridge; *confidence=contrast;\n    const int offsets[]')
    (WORK/'study_skeleton.h').write_text(text)
    exe=WORK/'ridge-probe.exe'
    run('g++','-O3','-std=c++17','-Wl,--no-insert-timestamp','-I'+str(WORK),'-I'+str(SOURCE/'src'),
        '-I'+str(SOURCE/'src/feature'),'-Iinclude','-Itools/fvc',CODE/'restore_ridge_probe.cpp','tools/fvc/tiff_image.cpp',
        '-lwindowscodecs','-luuid','-lole32','-o',exe)
    folder=OUT/'ridge-evidence';folder.mkdir(exist_ok=True)
    def extract(job):
        m,s,d=job
        directories=[];inputs=[]
        for mode,seed in [(('clean',0) if d=='probe' else (m,s)),(('clean',0) if d=='enroll' else (m,s))]:
            manifest,rows=input_rows(SENSOR,mode,seed)
            rows=[r for r in rows if int(r['finger']) in CFG['development']]
            assert len(rows)==40 and all(banks.digest(ROOT/r['path'])==r['tiff_sha256'] for r in rows)
            directories.append((ROOT/rows[0]['path']).parent)
            inputs.append([banks.digest(manifest),[r['tiff_sha256'] for r in rows]])
        p=folder/f'{m}-{s}-{d}.csv'
        run(exe,*directories,EVEN,p)
        assert len(read(p))==780
        return dict(mode=m,seed=s,direction=d,inputs=json.dumps(inputs),probe=sha(exe),path=p.name,sha256=sha(p))
    jobs=[(m,s,'both') for m,s in PRIMARY+TRAIN]+[('g40',s,d) for s in DEV for d in ('enroll','probe')]
    with ThreadPoolExecutor(3) as pool:save(OUT/'ridge-inputs.csv',pool.map(extract,jobs))


if __name__=='__main__':main()
