from inventory import *
import subprocess,tempfile
from concurrent.futures import ThreadPoolExecutor
db='FVC2002_DB2_B'
def run(cwd,*args):
    subprocess.run(list(map(str,args)),cwd=cwd,check=True,stdout=subprocess.DEVNULL)
def verify(stage):
    with tempfile.TemporaryDirectory(prefix='fvc-cleanup-') as td:
        temp=Path(td);work=temp/'experiments/noisy-kisa'
        shutil.copytree(root/'data/fvc',temp/'data/fvc')
        work.mkdir(parents=True)
        if stage=='regen':
            seed=13523
            run(temp,k/'research/noisy_capture.exe','id-images',seed,0)
            old=read(k/f'manifest-{seed}.csv');new=read(work/f'manifest-{seed}.csv')
            assert old==new and len(old)==1440
            records=[]
            for r in new:
                name=r['path']
                assert sha(temp/name)==sha(root/name)==r['tiff_sha256']
                records.append(dict(path=name,seed=seed,sha256=r['tiff_sha256']))
            put(out/'regenerated-images.csv',records)
            return
        for n in ('manifest.csv','manifest-10501.csv'):shutil.copyfile(k/n,work/n)
        shutil.copytree(k/'images/g40-10501'/db,work/'images/g40-10501'/db)
        split=Path('log/weight-tuning-20261124-164133/dll-verification/split.csv')
        (temp/split).parent.mkdir(parents=True);shutil.copyfile(root/split,temp/split)
        def arm_job(pair):
            arm,lib=pair
            data=[]
            for mode,seed in [('clean',0),('g40',10501)]:
                run(temp,k/'research/noisy_capture.exe','shared-extraction',lib,work/'cache'/arm,mode,seed,db)
                run(temp,k/'research/noisy_compare.exe',arm,lib,db,mode,seed)
                path=work/'scores'/arm/f'{db}_{mode}_{seed}.csv'
                rows=[r for r in read(path) if r['scorer']=='DLL' and r['split']=='all' and r['enroll_condition']==r['attempt_condition']==mode]
                assert len(rows)==1
                r=rows[0]; assert (r['genuine'],r['impostor'],r['fail'],r['asymmetry'])==('280','2880','0','0')
                pairs=path.with_suffix('.pairs')
                dest=out/f'{stage}-{arm}-{mode}.pairs'
                shutil.copyfile(pairs,dest)
                data.append(dict(arm=arm,db=db,mode=mode,seed=seed,eer=r['eer'],threshold=r['threshold'],genuine=r['genuine'],impostor=r['impostor'],fail=r['fail'],asymmetric=r['asymmetry'],pair_sha256=sha(dest)))
            return data
        with ThreadPoolExecutor(2) as pool:
            records=[r for batch in pool.map(arm_job,[('release',root/'dist/IndustryAlgorithm.dll'),('candidate',root/'build/fvc-noise-candidate/IndustryAlgorithm.dll')]) for r in batch]
        put(out/f'smoke-{stage}.csv',records)
if __name__=='__main__':verify(sys.argv[1])
