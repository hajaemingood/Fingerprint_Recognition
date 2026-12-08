"""Use paired development errors to decide whether to run a joint diagnostic."""
from goal_final import (DB, DEV, EVEN, LIBS, OUT, bankpath, batch, check_native, json, metrics,
                        save, sha)


def experiment():
    db=DB[1]
    lock=json.loads((OUT/'frozen.json').read_text())
    assert sha(LIBS['final'])==lock['sha256']
    fixed=lock['cutoffs'][db]
    def points(m,s,orientation):
        return check_native('final',db,m,s,EVEN,orientation,lock['adapter'][db],lock['fusion'][db],'final')
    batch([('final',db,'rot10',0,EVEN)])
    clean=points('clean',0,'nn')
    rotated=points('rot10',0,'clean_noisy')
    def new_rejections(probe):
        return {(i,j) for (i,j,v,_,_),(_,_,old,_,_) in zip(probe,clean) if i//8==j//8 and v<fixed<=old}
    evidence=[]
    rotation_failures=new_rejections(rotated)
    for s in DEV:
        noise_failures=new_rejections(points('g40',s,'clean_noisy'))
        common=rotation_failures & noise_failures
        evidence.append(dict(db=db,seed=s,angle=10,new_rotation_fr=len(rotation_failures),
                             new_noise_fr=len(noise_failures),same_new_fr=len(common),
                             overlapping_pairs='|'.join(f'{101+i//8}_{i%8+1}-{101+j//8}_{j%8+1}' for i,j in sorted(common))))
    save('rotation-noise-evidence.csv',evidence)
    if not all(r['same_new_fr'] for r in evidence):
        return
    batch([('final',db,'g40rot10',s,EVEN) for s in DEV])
    inputs=[]
    for s in DEV:
        pixels=bankpath('final',db,'g40rot10',s,EVEN).with_suffix('.pixels')
        for line in pixels.read_text().splitlines():
            name,digest=line.split(',')
            inputs.append(dict(db=db,seed=s,angle=10,input_shot=name,transformed_pixels_fnv1a64=digest))
    save('rotation-noise-inputs.csv',inputs)
    out=[];errors=[]
    for s in DEV:
        for mode,seed,angle in [('clean',0,0),('g40',s,0),('rot10',0,10),('g40rot10',s,10)]:
            arr=points(mode,seed,'nn' if mode=='clean' else 'clean_noisy')
            out.append(dict(db=db,development_seed=s,mode=mode,angle=angle,orientation='clean_probe_variant',**metrics(arr,EVEN,fixed)))
            for (i,j,v,t,k),(_,_,old,ot,ok) in zip(arr,clean):
                if (old>=fixed)!=(v>=fixed):
                    errors.append(dict(db=db,seed=s,mode=mode,angle=angle,finger_a=101+i//8,shot_a=1+i%8,
                                       finger_b=101+j//8,shot_b=1+j%8,old_score=old,new_score=v,cutoff=fixed/1000,
                                       old_accept=int(old>=fixed),new_accept=int(v>=fixed),
                                       old_texture=ot,new_texture=t,old_minutiae=ok,new_minutiae=k))
    save('rotation-noise-development.csv',out)
    if errors:
        save('rotation-noise-development-changes.csv',errors)


if __name__=='__main__':
    experiment()
