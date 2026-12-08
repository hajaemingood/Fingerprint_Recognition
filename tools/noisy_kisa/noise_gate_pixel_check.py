"""Verify image-level measurements without template extraction or reading held IDs."""
from concurrent.futures import ThreadPoolExecutor
import sys
from goal_banks import ALL,TEST
from goal_score import cells
from noise_gate_build import CODE, EVEN, OUT, PRIMARY, ROOT, SENSOR, TRAIN, WORK, input_rows, run, save


def verify_pixels(final=False):
    if final:
        from noise_gate_final import frozen
        frozen()
    mask=ALL if final else EVEN
    exe=WORK/'check-quality.exe'
    run('g++','-std=c++17','-O2','-Iinclude','-Itools/fvc',CODE/'noise_gate_check_quality.cpp',
        ROOT/'tools/fvc/tiff_image.cpp','-lwindowscodecs','-lole32','-luuid','-o',exe)
    def cell(job):
        mode,seed=job
        _,records=input_rows(SENSOR,mode,seed)
        directory=(ROOT/records[0]['path']).parent
        result=run(exe,directory,mask,capture_output=True,text=True)
        rows=[]
        for line in result.stdout.splitlines():
            i,q=map(int,line.split(','))
            rows.append(dict(mode=mode,seed=seed,i=i,q=q))
        assert len(rows)==8*mask.bit_count()
        return rows
    with ThreadPoolExecutor(2) as pool:
        name='final-quality-from-pixels.csv' if final else 'quality-from-pixels.csv'
        save(OUT/name,[r for rows in pool.map(cell,cells(TEST) if final else PRIMARY+TRAIN) for r in rows])


if __name__=='__main__':verify_pixels(sys.argv[1:]==['final'])
