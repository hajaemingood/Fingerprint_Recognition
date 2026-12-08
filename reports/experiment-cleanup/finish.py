from inventory import *
from collections import Counter
from zipfile import ZipFile
from pairs import describe

def main():
    sys.path.insert(0,str(k/'fvc-eer-goal'))
    import fusion
    for db in fusion.dbs:
        for fold in (0,1):
            assert len(fusion.matrices(db,fold))==16384*4
            assert fusion.held[db,fold].is_file()
    for r in read(k/'fvc-eer-goal/direct-original-baselines.csv'):
        bank=fusion.pair_rows('eer-goal-'+r['arm']+'-full',r['db'],'clean',0)['nn']
        stats=fusion.metric(bank,'full',round(1000*float(r['fixed_cutoff'])))
        assert all(float(r[key])==stats[key] for key in stats)
    plan=read(out/'cleanup-manifest.csv')
    deleted=[r for r in plan if r['action']=='delete']
    retained=[r for r in plan if r['action']=='keep']
    logged=(out/'deleted-paths.txt').read_text(encoding='utf-8').splitlines()
    assert len(logged)==len(deleted)==len(set(logged))
    assert set(logged)=={r['path'] for r in deleted}
    assert all(not Path(p).exists() for p in logged)
    assert all(sha(Path(r['path']))==r['sha256'] for r in retained)
    before=read(out/'protected-before.csv')
    after=read(out/'protected-after.csv')
    assert before==after
    misc=read(out/'reproduction-inputs-before.csv')
    assert all(sha(root/r['path'])==r['sha256'] for r in misc)
    assert sum(Path(r['path']).is_relative_to(root/'data/fvc') and Path(r['path']).suffix.lower()=='.tif' for r in before)==240
    assert read(out/'smoke-before.csv')==read(out/'smoke-after.csv')
    for p in out.glob('before-*.pairs'):assert p.read_bytes()==(out/p.name.replace('before-','after-',1)).read_bytes()
    comparisons=[]
    for stage in ('before','after'):
        measures=read(out/f'smoke-{stage}.csv')
        cutoffs={r['arm']:float(r['threshold']) for r in measures if r['mode']=='clean'}
        for r in measures:
            arm,mode=r['arm'],r['mode']
            pairs=[t for t in read(out/f'{stage}-{arm}-{mode}.pairs') if t['enroll_role']==t['attempt_role']==mode]
            cutoff=cutoffs[arm]
            fa=fr=0
            for t in pairs:
                same=int(t['i'])//8==int(t['j'])//8
                accepted=int(t['forward'])>=round(1000*cutoff)
                fa+=accepted and not same
                fr+=same and not accepted
            comparisons.append(dict(stage=stage,arm=arm,db=r['db'],condition=mode,seed=r['seed'],eer_pct=100*float(r['eer']),
                                    eer_cutoff=r['threshold'],original_cutoff=cutoff,fa=fa,fr=fr,far_pct=100*fa/int(r['impostor']),
                                    frr_pct=100*fr/int(r['genuine']),genuine=r['genuine'],impostor=r['impostor'],pair_sha256=r['pair_sha256']))
    assert [dict(r,stage='') for r in comparisons[:4]]==[dict(r,stage='') for r in comparisons[4:]]
    put(out/'smoke-comparison.csv',comparisons)
    archive_rows=read(out/'pair-archive-index.csv')
    with ZipFile(out/'pair-scores.zip') as archive:
        assert set(archive.namelist())=={r['path'] for r in archive_rows}
        for r in archive_rows:
            source=describe((root/r['path']).read_bytes())
            archived=describe(archive.read(r['path']))
            assert source==archived and source[0]==r['archive_sha256']==r['source_sha256']
            r['source_data_rows']=r['archive_data_rows']=source[1]
    put(out/'pair-archive-index.csv',archive_rows)
    libs=[r for r in after if Path(r['path']).name.lower() in ('industryalgorithm.dll','onnxruntime.dll')]
    put(out/'protected-dll-comparison.csv',(dict(path=r['path'],sha256_before=r['sha256'],sha256_after=r['sha256'],bytes=r['bytes']) for r in libs))
    deleted_bytes=Counter();counts=Counter()
    for r in deleted:deleted_bytes[r['group']]+=int(r['bytes']);counts[r['group']]+=1
    directories=read(out/'directory-plan.csv')
    outcomes=[]
    for r in directories:
        folder=Path(r['path'])
        size=sum(f.stat().st_size for f in walk(folder)) if folder.exists() else 0
        assert size==int(r['before_bytes'])-int(r['delete_bytes'])
        outcomes.append(dict(**r,exists_after=folder.exists(),bytes_after=size))
    put(out/'directory-outcomes.csv',outcomes)
    storage_before=json.loads((out/'storage-before.json').read_text())
    storage_after=json.loads((out/'storage-after.json').read_text())
    diff=storage_before['experiments_bytes']-storage_after['experiments_bytes']
    assert diff==sum(deleted_bytes.values())
    assert {d.name for d in (k/'dll').iterdir() if (d/'IndustryAlgorithm.dll').is_file()}==keep
    retained_dirs=[]
    for d in sorted([x for x in exp.iterdir() if x.is_dir() and x!=k]+[x for x in k.iterdir() if x.is_dir() and x!=k/'dll']+list((k/'dll').iterdir())):
        if not d.is_dir():continue
        n=size=0
        for p in walk(d):n+=1;size+=p.stat().st_size
        if d.name in keep: reason='protected held-finger DLL and runtime'
        elif d.name in ('fvc-eer-goal','cache','scores','images','research','fvc2002-exposure-split-check','fvc-pair-preprocessing-trial','all-sensor-60','fvc2002-adapter-60'):
            reason='active evaluator, its inputs/helpers, or comparison records kept at existing paths'
        elif d.name in ('training','fvc2002-clean-tuning'):reason='retained subset detailed in training-review.csv'
        elif d==k/'dll/baseline':reason='historical comparator executable and original hash receipt'
        elif d.name in ('fvc-pair-median-control','fvc-pair-preprocessing-regression','fvc2002-preprocessing-ablation'):
            reason='paired regression/ablation evaluator, original program paths and results'
        elif d.name in ('build','dependencies','flx-source'):reason='shared build or dependency directory'
        else:reason='separate workflow or historical evidence outside reviewed deletion groups'
        retained_dirs.append(dict(path=str(d),files=n,bytes=size,reason=reason))
    put(out/'retained-directories.csv',retained_dirs)
    assert 'Built target IndustryAlgorithm' in (out/'build-after.log').read_text(encoding='utf-8',errors='replace')
    disk=shutil.disk_usage(exp).free
    storage_after['drive_free_bytes']=disk
    (out/'storage-after.json').write_text(json.dumps(storage_after,indent=2))
    summary=dict(experiments_before_bytes=storage_before['experiments_bytes'],experiments_after_bytes=storage_after['experiments_bytes'],
                 removed_bytes=diff,drive_free_before_bytes=storage_before['drive_free_bytes'],drive_free_after_bytes=disk,
                 drive_free_gain_bytes=disk-storage_before['drive_free_bytes'],deleted_files=len(deleted),removed_by_group_bytes=dict(deleted_bytes),
                 removed_by_group_count=dict(counts),protected_files_verified=len(after),protected_package_dll_and_runtime_files=len(libs),
                 restored_predelete_binary_files=len(read(out/'binary-replay.csv')),additional_inputs_verified=len(misc),
                 original_tiffs=240,retired_seed_tiffs_verified=5760,regenerated_tiffs=len(read(out/'regenerated-images.csv')),
                 score_archive_files=len(archive_rows),score_archive_data_rows=sum(int(r['source_data_rows']) for r in archive_rows),
                 metric_rows=len(read(out/'native-metrics.csv')),original_metric_tables=len(read(out/'metric-source-index.csv')),
                 pending_in_reviewed_deletions=0,unconfirmed_historical_dirty_source=True)
    (out/'outcome.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
