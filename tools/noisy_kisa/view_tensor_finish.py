from itertools import combinations
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZIP_DEFLATED
from view_tensor_stages import *


def branch_value(item,branch):
    return item[0] if branch=='fused' else int(1000*item[1 if branch=='texture' else 2]+.5)

def c_diagnosis():
    db=DB[0];reference(db)
    clean=screen.raw('release',DEPLOYED,db,'clean',0,'nn')
    ids=sorted({101+i//8 for pair in clean for i in pair})
    branches=['texture','minutiae','fused']
    cutoffs={}
    for fold in [(),*combinations(ids,2)]:
        train={ij:v for ij,v in clean.items() if all(101+i//8 not in fold for i in ij)}
        cutoffs[fold]={k:eer((ij,branch_value(v,k)) for ij,v in train.items())[1] for k in branches}
    rows=[];focus=[];patterns=[]
    for m,s,d in orientations():
        pts=screen.raw('release',DEPLOYED,db,m,s,d)
        for fold,cut in cutoffs.items():
            test={ij:v for ij,v in pts.items() if not fold or all(101+i//8 in fold for i in ij)}
            groups=defaultdict(Counter)
            for k in branches:
                threshold=cut[k]
                rows.append(dict(db=db,split='dev-5 diagnostic' if not fold else 'leave-two',held='|'.join(map(str,fold)),
                                 mode=m,seed=s,direction=d,branch=k,fixed_threshold=threshold/1000,
                                 threshold_source='matched branch on current dist clean complementary IDs' if fold else 'matched branch on all development IDs',
                                 **counts([(i,j,branch_value(v,k),threshold) for (i,j),v in test.items()])))
            for (i,j),v in test.items():
                if i//8==j//8:continue
                score={k:branch_value(v,k) for k in branches}
                a,b=101+i//8,101+j//8
                which='both' if score['texture']>=cut['texture'] and score['minutiae']>=cut['minutiae'] else (
                    'texture' if score['texture']>=cut['texture'] else ('minutiae' if score['minutiae']>=cut['minutiae'] else 'neither'))
                if score['fused']>=cut['fused']:groups[a,b][which]+=1
                if (not fold and (a,b)==(104,106) and m=='clean' and d=='nn' and score['fused']>=cut['fused']):
                    entry=dict(finger_a=a,shot_a=i%8+1,finger_b=b,shot_b=j%8+1,pattern=which)
                    for k in branches:
                        entry[k]=score[k];entry[k+'_threshold']=cut[k]
                        for label,g in [('genuine',True),('impostor',False)]:
                            vv=[branch_value(x,k) for (l,h),x in clean.items() if (l//8==h//8)==g]
                            entry[k+'_'+label+'_percentile']=100*sum((v<score[k])+.5*(v==score[k]) for v in vv)/len(vv)
                    focus.append(entry)
            for (a,b),c in groups.items():
                patterns.append(dict(mode=m,seed=s,direction=d,held='|'.join(map(str,fold)),finger_a=a,finger_b=b,
                                     **{t:c[t] for t in ('both','texture','minutiae','neither')}))
    assert len(focus)==6 and cutoffs[()]['fused']==833
    save(OUT/'C-branch-cells.csv',rows);save(OUT/'C-six-captures.csv',focus);save(OUT/'C-error-patterns.csv',patterns)
    print('C: reproduced six clean 104-106 false accepts',flush=True)

def timing(db,lib,tag,mode='clean',seed=0):
    _,output=probe('timing',lib,db,mode,seed,tag)
    rows=read(output)
    assert len(rows)==80 and all(r['template_bytes']=='2056' for r in rows)
    save(OUT/(tag+'-timing.csv'),rows)
    values=sorted(float(r['ms']) for r in rows)
    return dict(db=db,arm=tag,mode=mode,seed=seed,observations=len(values),median_ms=median(values),
                p95_ms=values[ceil(.95*len(values))-1],bytes=2056)

def native_a():
    db=DB[2]
    passed=read(OUT/db/'A/summary.csv')[0]['pass_gate']=='1'
    build('A-native','-DFVC_NEXT_A=1')
    modes=banks.MODES if passed else [('clean',0)]
    banks.jobs_for('A-native',LIB,db,modes)
    rows=[]
    for m,s in modes:
        p=path('A-native',db,m,s);q=path('A',db,m,s);center=path('release',db,m,s)
        assert p.read_bytes()==q.read_bytes(),(db,m,s,'offline vs native frame bytes')
        for label,c1,c2,n1,n2 in [('old-new',center,q,center,p),('new-old',q,center,p,center),('new-new',q,q,p,p)]:
            actual=banks.native(n1,n2,LIB,db);pred=banks.native(c1,c2,DEPLOYED,db)
            assert actual==pred
            thresholds=screen.cuts(db)
            for (a,b),cut in thresholds.items():
                items=[(i,j,x[0],cut) for (i,j),x in actual.items() if {101+i//8,101+j//8}<={a,b}]
                rows.append(dict(db=db,mode=m,seed=s,direction='nn',template_combination=label,hold_a=a,hold_b=b,fixed_threshold=cut/1000,
                                 mismatches=0,**counts(items)))
    save(OUT/'A-template-compatibility.csv',rows)
    if passed:assert screen.evaluate('A-native',LIB,db)['pass_gate']==1
    save(OUT/'A-timing.csv',[timing(db,DEPLOYED,'A-control'),timing(db,LIB,'A-candidate')])

def experiment_b():
    db=DB[1];reference(db);build('B','-DFVC_NEXT_TENSOR=1')
    shots=[]
    for m,s in banks.MODES:
        _,p=probe('tensor',LIB,db,m,s,'B')
        for r in read(p):
            i=int(r['i'])
            assert r['base_blocks']==r['new_blocks'] and r['mask_differences']=='0'
            shots.append(dict(db=db,mode=m,seed=s,finger=101+i//8,shot=i%8+1,**r))
    save(OUT/'B-block-diagnostics.csv',shots)
    banks.jobs_for('B',LIB,db)
    for m,s in banks.MODES:
        before=path('release',db,m,s).read_bytes()
        after=path('B',db,m,s).read_bytes()
        for r in shots:
            if (r['mode'],r['seed'])!=(m,s) or int(r['changed_pixels']):continue
            i=int(r['i']);sl=slice(i*2056,(i+1)*2056)
            assert before[sl]==after[sl],(m,s,i,'unchanged filtered image')
    screen.evaluate('B',LIB,db)
    save(OUT/'B-timing.csv',[timing(db,DEPLOYED,'B-control'),timing(db,LIB,'B-candidate'),
         timing(db,DEPLOYED,'B-control-g40','g40',DEV[0]),timing(db,LIB,'B-candidate-g40','g40',DEV[0])])
    modes=defaultdict(dict)
    with gzip.open(OUT/db/'B/pairs.csv.gz','rt') as stream:
        for row in csv.DictReader(stream):
            if row['direction']=='nn' and row['mode'] in ('g40','mixed'):
                key=tuple(row[k] for k in ('hold_a','hold_b','seed','finger_a','shot_a','finger_b','shot_b'))
                modes[key][row['mode']]=row
    comparison=[]
    for key,pair in modes.items():
        entry=dict(zip(('hold_a','hold_b','seed','finger_a','shot_a','finger_b','shot_b'),key))
        for mode,row in pair.items():
            genuine=row['finger_a']==row['finger_b']
            old=bool(int(row['dist_accept']))==genuine;new=bool(int(row['accept']))==genuine
            entry[mode+'_result']='recovered' if new and not old else 'new error' if old and not new else 'same'
            for k in ('dist','score','threshold','dist_texture','texture','dist_minutiae','minutiae'):entry[mode+'_'+k]=row[k]
        comparison.append(entry)
    save(OUT/'B-g40-mixed.csv',comparison)

def regression():
    db=DB[0]
    build('AB-regression','-DFVC_NEXT_A=1 -DFVC_NEXT_TENSOR=1')
    banks.jobs_for('AB-regression',LIB,db)
    results=screen.evaluate('AB-regression',LIB,db)
    rows=[]
    for m,s,d in orientations():
        a=screen.raw('AB-regression',LIB,db,m,s,d);b=screen.raw('release',DEPLOYED,db,m,s,d)
        assert a==b and path('AB-regression',db,m,s).read_bytes()==path('release',db,m,s).read_bytes()
        rows.append(dict(db=db,mode=m,seed=s,direction=d,pairs=len(a),score_differences=0,frame_differences=0))
    save(OUT/'C-common-regression.csv',rows)

def freeze():
    decisions=[read(OUT/db/arm/'summary.csv')[0] for db,arm in [(DB[2],'A'),(DB[1],'B')]]
    save(OUT/'selection.csv',decisions)
    names={r['arm'] for r in decisions if r['pass_gate']=='1'}
    if not names:
        banks.dump(OUT/'frozen.json',dict(dll=None,baseline=LOCK['dll'],protocol=sha(PROTOCOL),selection_sha256=sha(OUT/'selection.csv')))
        return
    flags=' '.join(f for arm,f in [('A','-DFVC_NEXT_A=1'),('B','-DFVC_NEXT_TENSOR=1')] if arm in names)
    build('selected',flags);checks=[];thresholds={}
    from dist_final_run import held_matcher
    for db,chosen in zip(DB,['release','B','A']):
        arm=chosen if chosen in names else 'release'
        banks.jobs_for('selected',LIB,db)
        result=screen.evaluate('selected',LIB,db)
        if arm!='release':assert result['pass_gate']==1
        for m,s,d in orientations():
            actual=screen.raw('selected',LIB,db,m,s,d)
            # Each isolated native scorer previously recorded its scores and receipt.
            ref=path(arm,db,m,s)
            assert path('selected',db,m,s).read_bytes()==ref.read_bytes()
            a=path(arm,db,'clean',0) if d=='probe' else ref
            b=path(arm,db,'clean',0) if d=='enroll' else ref
            assert banks.native(a,b,DEPLOYED,db)==actual
            checks.append(dict(db=db,mode=m,seed=s,direction=d,expected=arm,pairs=len(actual),differences=0))
        thresholds[db]={}
        for coeff,options in [('package',{}),('fair',dict(zip(('matcher','matrix'),held_matcher(db))))]:
            x=screen.raw('release',DEPLOYED,db,'clean',0,'nn',**options)
            thresholds[db][coeff]=eer((ij,v[0]) for ij,v in x.items())[1]
    info=json.loads((OUT/'selected-build.json').read_text())
    folder=ROOT/'build/fvc-view-tensor-final'/info['dll'][:16];folder.mkdir(exist_ok=True,parents=True)
    for p in (LIB,LIB.with_name('onnxruntime.dll')):
        dest=folder/p.name
        if not dest.exists():shutil.copyfile(p,dest)
        assert sha(dest)==sha(p)
    save(OUT/'combined-parity.csv',checks)
    banks.dump(OUT/'frozen.json',dict(**info,selected=sorted(names),thresholds=thresholds,path=str((folder/LIB.name).relative_to(ROOT)),
                                     selection_sha256=sha(OUT/'selection.csv'),native_parity_sha256=sha(OUT/'combined-parity.csv')))

def final():
    from dist_final_run import final as run_final
    import dist_final_run as engine
    engine.OUT=OUT;engine.WORK=WORK;engine.PROTOCOL=PROTOCOL
    def collect(arm,lib,db,m,s,mask):
        if arm=='release':return reference_bank(db,m,s,mask)
        return banks.collect_bank(arm,lib,db,m,s,mask)
    engine.collect_bank=collect
    run_final()

def finish(cmd):
    stages=[('C',c_diagnosis),('native-A',native_a),('B',experiment_b),('regression',regression),('freeze',freeze),('final',final)]
    if cmd=='all':start=0
    elif cmd=='report':start=len(stages)
    else:start=[name for name,_ in stages].index(cmd)
    for name,fn in stages[start:]:
        print('stage',name,flush=True);t=perf_counter();fn()
        banks.dump(OUT/(name+'-duration.json'),dict(seconds=perf_counter()-t))
    from view_tensor_report import report
    report()
