"""Choose preprocessing, fusion and a sensor adapter using only even-numbered fingers."""
from goal_score import *
from statistics import median
import shutil
import re
import random

def chosen_banks(selected):
    jobs=[]
    arm=selected[DB[2]]
    if arm in ('no-repair','combo'):
        from goal_build import build
        build(db4=arm,coef=HEADER)
        LIBS[arm]=TRIAL/'IndustryAlgorithm.dll'
    for db,a in selected.items():
        modes=cells(DEV)+[('g40',13513),('mixed',13513)]+[(f'rot{d}',0) for d in (-15,-10,-5,0,5,10,15)]
        jobs.extend((a,db,m,s,EVEN) for m,s in modes)
    batch(jobs)

def screen_weights(db,a,output):
    data={(m,s):pairs(a,db,m,s,EVEN,'nn') for m,s in cells(DEV)}
    cutoff=median(v[4] for group in data.values() for v in group)
    opts=[]
    for w in sorted({0.,.1,.22,.35,.5,.65,.8,1.,rule(db)['center']}):
        for shift in (0.,-.15,.15):
            opts.append(dict(center=w,shift=shift,cutoff=cutoff))
    fixed=basecut_cached(db);summary=[]
    for settings in opts:
        rows=[]
        for (m,s),points in data.items():
            r=row(a,db,m,s,'nn','dev',metrics(scored(points,settings),EVEN,fixed))
            rows.append(r);output.append(dict(**r,**settings))
        c,n=means(rows);summary.append((settings,c,n))
    orig=next(x for x in summary if x[0]['center']==rule(db)['center'] and x[0]['shift']==0)
    feasible=[x for x in summary if x[1]<=orig[1] and x[2]<=orig[2]]
    return min(feasible,key=lambda x:(x[1]+x[2],abs(x[0]['shift']),abs(x[0]['center']-rule(db)['center'])))[0]

def compile_trainer(source=None,output=None):
    old=K/'research'
    includes=(old/'CMakeFiles/noisy_id_train.dir/includes_CXX.rsp').read_text().split()
    args=['g++','-std=c++17','-O3','-DNOMINMAX','-static',*includes,'-I'+str(ROOT/'tools/noisy_kisa'),
          str(source or ROOT/'tools/noisy_kisa/id_train.cpp'),str(ROOT/'tools/deepprint/training.cpp'),
          '-o',str(output or WORK/'trainer.exe'),'@CMakeFiles/noisy_id_train.dir/linkLibs.rsp']
    subprocess.run(args,cwd=old,check=True)

def train(db,a,mask,rotation,label,trainer=None):
    folder=WORK/'training'/db/label
    folder.mkdir(parents=True,exist_ok=True)
    allowed={i for i in range(80) if 1<<(i//8)&mask}
    assert all(101+i//8 in CFG['development_finger_ids'] for i in allowed)
    def data(m,s):return bankpath(a,db,m,s,EVEN).read_bytes()
    def features(b,i):
        if i not in allowed:return bytes(2048)
        frame=b[i*2056:(i+1)*2056]
        assert frame[:5]==b'DPTM\x03'
        return frame[8:]
    for name,m,s in [('0-clean','clean',0),('13513-g40','g40',13513),('13513-mixed','mixed',13513)]:
        b=data(m,s)
        (folder/(name+'.f32')).write_bytes(b''.join(features(b,i) for i in range(80)))
    if rotation:
        angles=(-10,-5,5,10);bank={d:data(f'rot{d}',0) for d in angles}
        rng=random.Random(13513)
        (folder/'rotation.f32').write_bytes(b''.join(features(bank[rng.choice(angles)],i) for i in range(80)))
    env=os.environ.copy();env['PATH']=str(K/'research')+os.pathsep+env['PATH']
    steps=60 if db==DB[1] else 20
    run(trainer or WORK/'trainer.exe','development-templates',MODEL,folder,folder,mask,steps,'rotation' if rotation else 'ordinary',env=env,stdout=subprocess.DEVNULL)
    header=folder/'continued.h'; parts=[]
    for name in ('down','up'):
        block=re.search(r'sensorAdapter_'+name+r'\[2\]\[4096\]\s*=\s*(.*?);',header.read_text(),re.S)[1]
        vals=[float(v) for v in re.findall(r'([-+\d.eE]+)f',block)]
        assert len(vals)==8192;parts.extend(vals)
    mat=calibrated_path(db,label);mat.parent.mkdir(exist_ok=True,parents=True)
    mat.write_bytes(struct.pack('<16384f',*parts))
    return dict(db=db,arm=label,training_ids='|'.join(str(101+i) for i in range(10) if mask&(1<<i)),steps=steps,
                rotation=int(rotation),header_sha256=sha(header),matrix_sha256=sha(mat))

def development():
    selected=variants();chosen_banks(selected)
    # If change regresses all-six or clean relative to reference, return to reference.
    controls=[]
    for db,a in list(selected.items()):
        stats={}
        for arm in {a,'current'}:
            rows=[]
            for m,s in cells(DEV):
                r=row(arm,db,m,s,'nn','dev',metrics(scored(pairs(arm,db,m,s,EVEN,'nn'),rule(db)),EVEN,basecut_cached(db)))
                rows.append(r);controls.append(r)
            stats[arm]=means(rows)
        if any(x>y for x,y in zip(stats[a],stats['current'])):selected[db]='current'
    save('preprocessing-all-six.csv',controls)
    rotations=[];rotchanges=[];rotneeded={}
    for db in DB:
        for arm in dict.fromkeys(['release','current',selected[db]]):
            native=arm if arm in ('release','current') else ''
            clean=pairs(arm,db,'clean',0,EVEN,'nn','none',native)
            base=scored(clean,rule(db),bool(native))
            cutoff=round(metrics(base,EVEN)['eer_cutoff']*1000) if native else basecut_cached(db)
            degradations=[]
            for d in (-15,-10,-5,0,5,10,15):
                mode=f'rot{d}'
                for orient in (orientations(mode) if d==10 else ('clean_noisy',)):
                    rs=pairs(arm,db,mode,0,EVEN,orient,'none',native)
                    pts=scored(rs,rule(db),bool(native))
                    if d==0:assert [x[2] for x in pts]==[x[2] for x in base]
                    st=metrics(pts,EVEN,cutoff)
                    rotations.append(row(arm,db,mode,0,orient,'dev native package' if native else 'dev uncalibrated',st))
                    if orient=='clean_noisy':
                        degradations.append((d,st['eer_pct']))
                    for (i,j,s,t,m),(_,_,olds,_,_) in zip(pts,base):
                        if (s>=cutoff)!=(olds>=cutoff):
                            rotchanges.append(dict(arm=arm,db=db,angle=d,orientation=orient,finger_a=101+i//8,shot_a=1+i%8,
                                finger_b=101+j//8,shot_b=1+j%8,clean_score=olds,rotation_score=s,cutoff=cutoff/1000,
                                clean_accept=int(olds>=cutoff),rotation_accept=int(s>=cutoff)))
            if arm==selected[db]:
                # Make this decision only with uncalibrated even-finger scores.
                clean_eer=metrics(scored(pairs(arm,db,'clean',0,EVEN,'nn'),rule(db)),EVEN)['eer_pct']
                rotneeded[db]=sum(metrics(scored(pairs(arm,db,f'rot{d}',0,EVEN,'clean_noisy'),rule(db)),EVEN)['eer_pct']>clean_eer for d in (-15,-10,-5,5,10,15))>=2
    save('rotation-development.csv',rotations);save('rotation-development-changes.csv',rotchanges)
    fusion=[];rules={db:screen_weights(db,a,fusion) for db,a in selected.items()}
    save('fusion-development.csv',fusion)
    compile_trainer()
    trained=[];cross=[];decision=[];coeff={}
    # Complementary validation folds contain two and three fingers, each with impostor pairs.
    val1=(1<<1)|(1<<7)
    for db,a in selected.items():
        cfg=rules[db];fixed=basecut_cached(db)
        def measure(label,validation,mask_name):
            rows=[]
            for m,s in cells(DEV)+[(f'rot{d}',0) for d in (-10,10)]:
                orient='clean_noisy' if m.startswith('rot') else 'nn'
                st=metrics(scored(pairs(a,db,m,s,EVEN,orient,label),cfg),validation,fixed)
                rows.append(row(label,db,m,s,orient,mask_name,st))
            cross.extend(rows)
            clean,noise=means([r for r in rows if not r['mode'].startswith('rot')])
            rot=mean(r['eer_pct'] for r in rows if r['mode'].startswith('rot'))
            return clean,noise,rot
        full=measure('none',EVEN,'dev');recipes=['none']
        if full[0]>=.5 or full[1]>=1.5:
            recipes.append('ordinary')
            if rotneeded[db]:recipes.append('rotation')
        folds={}
        for idx,val in enumerate((val1,EVEN^val1)):
            for recipe in recipes:
                label='none' if recipe=='none' else f'{recipe}-cv{idx}'
                if label!='none':trained.append(train(db,a,EVEN^val,recipe=='rotation',label))
                folds[recipe,idx]=measure(label,val,'validation-'+str(val))
        eligible=[]
        for recipe in recipes:
            wins=all(sum(folds[recipe,i][:2])<=sum(folds['none',i][:2]) for i in range(2))
            av=[mean(folds[recipe,i][j] for i in range(2)) for j in range(3)]
            base=[mean(folds['none',i][j] for i in range(2)) for j in range(3)]
            ok=wins and av[0]<=base[0] and av[1]<=base[1] and (recipe!='rotation' or av[2]<=base[2])
            decision.append(dict(db=db,recipe=recipe,clean=av[0],noise=av[1],rotation=av[2],both_folds_nonworse=wins,eligible=ok))
            if ok:eligible.append((av[0]+av[1],recipe))
        recipe=min(eligible)[1];coeff[db]='none' if recipe=='none' else recipe+'-final'
        if recipe!='none':trained.append(train(db,a,EVEN,recipe=='rotation',coeff[db]))
    save('adapter-cross-validation.csv',cross);save('adapter-decisions.csv',decision)
    if trained:save('training-inputs.csv',trained)
    lock=dict(preprocessing=selected,fusion=rules,adapter=coeff,cutoffs={db:basecut_cached(db) for db in DB},protocol=CFG,
              operating_point='uncalibrated current extractor, original even fingers, integer score on 0..1000')
    (OUT/'development-choice.json').write_text(json.dumps(lock,indent=2))
    print(json.dumps(lock,indent=2),flush=True)

if __name__=='__main__':development()
