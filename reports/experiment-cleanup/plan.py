from inventory import *
from functools import lru_cache
import subprocess,re

old_seeds=(13523,13537,13553,13567)
mk='tools/noisy_kisa/'
def rel(p):return p.relative_to(root).as_posix()
@lru_cache(None)
def commit(path):
    return subprocess.check_output(['git','log','-1','--format=%H','--',path],text=True).strip() or 'unconfirmed'
def candidate(tag):
    """Return archived decision, evidence and recipe for this specific experiment."""
    classic={r['candidate']:r['decision'] for r in read(root/'log/noisy-kisa/candidate-status.csv')}
    if tag in classic:
        stage={'baseline':'baseline','fixed':'fixed','weight':'fixed','none':'ablations','center':'ablations','median':'ablations',
               'geometry':'geometry','trained':'deploy','trained-only':'deploy'}[tag]
        settings={'baseline':'original historical release; SHA pinned by workflow.baseline','median':'median','center':'bilateral + Center',
                  'none':'no filter','fixed':'median + Center, weight 0.22','weight':'bilateral, weight 0.50',
                  'geometry':'Geometry, map.onnx','trained':'fold 4 independent, median + Center, weight 0.22',
                  'trained-only':'fold 4 independent, bilateral, weight 0.22'}[tag]
        return 'workflow.py',stage,settings,'noisy-kisa/native-eer.csv','noisy-kisa/candidate-status.csv',classic[tag]
    if tag.startswith('held-'):
        _,feature,fold,arm=tag.split('-')
        return ('workflow.py','held',f'{feature}, capture fold {fold}, {arm}.onnx; fixed settings in log/noisy-kisa/fold-feature-choice.csv',
                f'../experiments/noisy-kisa/training/native/{fold}-{arm}-{feature}.csv','noisy-kisa/training-selection.csv','Held-capture control for selected fold or inner-fold hypothesis')
    if tag.startswith('id-'):
        source='id-specialization/native-final.csv' if tag=='id-b' else '../experiments/noisy-kisa/scores/id-a/FVC2002_DB2_B_g40_6121.csv'
        return 'id_study.py','all','median + Center, weight 0.22, '+tag,source,'id-specialization/decision.json','ID-B selected over ID-A; five positive noise seeds'
    if tag=='refined-hard':
        return 'refinement.py','final','locked 80-step hard model, median + Center, weight 0.22','id-b-refinement/refined-hard-native.csv','id-b-refinement/decision.json','Passed, +0.767 pp primary gain'
    if tag.startswith('sensor-hard'):
        gate=tag.endswith('-gate')
        return ('sensor_study.py','final' if gate else 'prepare',('coherence' if gate else 'median')+' + Center + Sensor, weight 0.22',
                'sensor-positive/sensor-hard-gate-native.csv' if gate else 'sensor-positive/development.csv','sensor-positive/selection.json',
                'Gated arm selected; ungated extractor serves as development control')
    if tag=='ft-ordinary-gate':
        return 'gate_finetune.py','final','coherence + Center + Sensor, ordinary gated projection','gate-finetune/ft-ordinary-gate-native.csv','gate-finetune/decision.json','Primary gate failed; separate presentation package review in log/gate-finetune/presentation-verification.csv'
    if tag.startswith('coherence-'):
        return 'coherence_exposure.py','final','coherence threshold 0.18 + Center + Sensor, 20-step exposure','coherence-exposure/'+tag+'-native.csv','coherence-exposure/decision.json','+0.028 pp but only 3 seed wins; failed adoption rule'
    if tag.startswith('clean-tuning-'):
        return 'clean_fvc2002_tuning.py','--native','coherence + Center + Sensor; '+tag+' gated model','fvc2002-clean-tuning/dll-cells.csv','fvc2002-clean-tuning/dll-summary.csv','Hard-fold clean gain, average g40 and mixed regression vs frozen'
    if tag.startswith('adapter60-'):
        return 'adapter_continuation.py','--train','coherence + Center + Sensor; fvc2002-adapter-60/'+tag.removeprefix('adapter60-')+'.h','fvc2002-adapter-60/'+('native-cells.csv' if tag.endswith('continued') else 'clean.csv'),'fvc2002-adapter-60/deployment-review/RESULTS.md','Continuation or extra-training control; from-step-one held review favored 20 steps'
    if tag.startswith('adapter-holdout-'):
        fold=tag.split('-')[2]
        return 'adapter_continuation.py','--train','coherence + Center + Sensor; fvc2002-adapter-60/'+tag+'/continued.h','fvc2002-adapter-60/deployment-review/holdout-'+fold+'.csv','fvc2002-adapter-60/deployment-review/RESULTS.md','20-step held control; compare to corresponding 60-step DLL'
    if tag.startswith('fvc2002-adapter-'):
        arm=tag.split('-')[-1]
        return 'fvc2002_sensor_adapter.py','','coherence + Center + Sensor; fvc2002-sensor-adapter/'+arm+'.h','fvc2002-sensor-adapter/'+('noise-cells.csv' if arm=='mixed' else 'clean-screen.csv'),'fvc2002-sensor-adapter/decision.csv','Mixed adapter won clean screen and passed noise check'
    if tag=='fvc-benchmark-adapters':
        return 'benchmark_adapters.py','build','coherence + Center + Sensor; all-sensor-60/benchmark-adapters.h','fvc-benchmark-adapters/native-cells.csv','fvc-benchmark-adapters/RESULTS.md','Historical all-sensor research DLL; release parity recorded separately'
    if tag.startswith('lowfar-'):
        return 'lowfar_study.py','','Fvc2002Alignment '+tag.removeprefix('lowfar-')+'; evaluate existing comparison bank','fvc2002-lowfar/operating-points.csv','fvc2002-lowfar/operating-points.csv','Both alignment arms lost development TAR at the low-FAR operating point'
    raise ValueError(tag)

def plan():
    replay={r['path']:r for r in read(out/'binary-replay.csv')}
    dlls=sorted(p for p in (k/'dll').iterdir() if p.is_dir() and p.name not in keep)
    assert len(dlls)==38 and len(read(out/'regenerated-images.csv'))==1440
    assert (out/'pair-archive-index.csv').is_file()
    protected={Path(r['path']) for r in read(out/'protected-before.csv')}
    runtime=root/'dist/onnxruntime.dll'
    runtime_hash=sha(runtime)
    actions=[]; registry=[]; training=[]
    def action(p,group,status,digest,reason,evidence):
        assert p.is_relative_to(exp) and p.resolve()==p and p.is_file()
        if status=='delete':
            assert p not in protected and p.stat().st_nlink==1
            assert all(not q.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT for q in [p,*p.parents] if q.is_relative_to(root))
        actions.append(dict(path=str(p),group=group,action=status,bytes=p.stat().st_size,sha256=digest,reason=reason,evidence=evidence))
    onnx={}
    for parent in (k,root/'models'):
        for p in walk(parent):
            if p.suffix=='.onnx':
                digest=replay[rel(p)]['sha256'] if rel(p) in replay else sha(p)
                onnx.setdefault(digest,[]).append(rel(p))
    put(out/'model-locations-before.csv',(dict(sha256=h,path=p) for h,paths in onnx.items() for p in paths))
    for folder in dlls:
        tag=folder.name
        p=folder/'IndustryAlgorithm.dll'
        rr=replay[rel(p)]
        driver,stage,settings,metric,decision,why=candidate(tag)
        result=(root/'log'/metric).resolve()
        assert result.is_file() and (root/'log'/decision).is_file()
        command=('python '+mk+driver+' '+stage).strip()
        if tag.startswith('adapter-holdout-'):
            command=f'powershell -File {mk}build-candidate.ps1 -Name {tag} -Filter coherence -Center -Sensor -Model models/release/deepprint_ft_ordinary_gate.onnx -SensorAdapter experiments/noisy-kisa/fvc2002-adapter-60/{tag}/continued.h'
        restore=f'python -B reports/experiment-cleanup/replay.py {rr["delta"]} OUT/IndustryAlgorithm.dll'
        legacybase='4ccb5b11039470b5b2c3997d2c9408d43c3a2f31' if driver=='workflow.py' else 'unconfirmed'
        runtime_now=sha(folder/'onnxruntime.dll')
        assert runtime_now==runtime_hash
        registry.append(dict(candidate=tag,folder=str(folder),bytes_before=sum(f.stat().st_size for f in walk(folder)),settings=settings,
                             driver=mk+driver,driver_commit=commit(mk+driver),historical_checkout=legacybase,
                             historical_dirty_source_patch='unconfirmed; byte-exact delta verified',recipe=command,score_evidence=rel(result),
                             decision_evidence='log/'+decision,decision=why,model_sha256=rr['embedded_or_model_sha256'],model_locations=' | '.join(onnx.get(rr['embedded_or_model_sha256'],[])) or 'embedded in replay',
                             dll_sha256=rr['sha256'],runtime_sha256=runtime_now,restore=restore,runtime_source=rel(runtime),delta=rr['delta']))
        action(p,'candidate-dll','delete',rr['sha256'],'Inactive in current EER program; score, decision and exact replay verified',rel(result)+' | '+rr['delta'])
        action(folder/'onnxruntime.dll','candidate-runtime','delete',runtime_now,'Byte-identical retained runtime',rel(runtime))
        for extra in walk(folder):
            if extra.name not in ('IndustryAlgorithm.dll','onnxruntime.dll'):
                action(extra,'candidate-companion','keep',sha(extra),'Scope retains non-DLL companion files','candidate-register.csv')
    for parent in [k/'training',k/'fvc2002-clean-tuning']:
        for p in sorted(walk(parent)):
            rr=replay.get(rel(p))
            reason='Historical intermediate with verified exact replay' if rr else 'Retained input, final model, native result, or export receipt'
            status='delete' if rr else 'keep'
            action(p,parent.name,status,rr['sha256'] if rr else sha(p),reason,rr['delta'] if rr else rel(p))
            training.append(actions[-1])
    originals=read(root/'log/noisy-kisa/originals.csv')
    assert len(originals)==240 and all(sha(root/r['path'])==r['tiff_sha256'] for r in originals)
    protocol=json.loads((k/'fvc-eer-goal/protocol.json').read_text(encoding='utf-8-sig'))
    assert not set(old_seeds)&({13513}|set(protocol['development_noise_seeds'])|set(protocol['final_noise_seeds']))
    for seed in old_seeds:
        manifest=k/f'manifest-{seed}.csv'
        rows=read(manifest)
        expected={root/r['path'] for r in rows}
        actual={p for folder in (k/'images').glob(f'*-{seed}') for p in walk(folder)}
        assert len(rows)==len(expected)==1440 and actual==expected
        for r in rows:
            p=root/r['path']; mode=r['condition']
            assert r['base_seed']==str(seed) and p.relative_to(k/'images').parts==(f'{mode}-{seed}',r['database'],f"{r['finger']}_{r['shot']}.tif")
            assert sha(p)==r['tiff_sha256']
            action(p,'old-seed','delete',r['tiff_sha256'],'Native generator and seed manifest verified; retired seed',rel(manifest))
    assert len({r['path'] for r in actions})==len(actions)
    put(out/'cleanup-manifest.csv',actions);put(out/'candidate-register.csv',registry);put(out/'training-review.csv',training)
    # Separate directory-level scope, including folders left in place for companion files.
    groups=[]
    for folder in dlls+[d for s in old_seeds for d in sorted((k/'images').glob(f'*-{s}'))]+[k/'training',k/'fvc2002-clean-tuning']:
        files=[a for a in actions if Path(a['path']).is_relative_to(folder)]
        groups.append(dict(path=str(folder),before_bytes=sum(r['bytes'] for r in files),delete_bytes=sum(r['bytes'] for r in files if r['action']=='delete'),
                           retained_files=sum(r['action']=='keep' for r in files),reason=files[0]['reason'],record='cleanup-manifest.csv'))
    put(out/'directory-plan.csv',groups)
    changes=['CMakeLists.txt','src','include','tools/noisy_kisa']
    for base,name in [('HEAD','current-source.patch'),('4ccb5b11039470b5b2c3997d2c9408d43c3a2f31','historical-base-to-review.patch')]:
        (out/name).write_bytes(subprocess.check_output(['git','diff','--binary',base,'--',*changes]))
    print(len(registry),len(actions),sum(a['bytes'] for a in actions if a['action']=='delete'))
if __name__=='__main__':plan()
