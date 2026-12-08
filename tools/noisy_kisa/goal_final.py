"""Score the frozen DLL, commercial baselines, and same-partition reference matchers."""
from goal_development import *
from collections import defaultdict
from zipfile import ZipFile,ZIP_DEFLATED

def coefficients(db,label,p):
    txt=p.read_text()
    if 'namespace fingerprint::fvc2000' in txt:
        key='namespace '+{DB[0]:'fingerprint::fvc2000',DB[1]:'fingerprint',DB[2]:'fingerprint::fvc2004'}[db]+' {'
        txt=txt.split(key,1)[1].split('namespace fingerprint',1)[0]
    vals=[]
    for name in ('down','up'):
        part=re.search(r'sensorAdapter_'+name+r'\[2\]\[4096\]\s*=\s*(.*?);',txt,re.S)[1]
        branch=[float(v) for v in re.findall(r'([-+\d.eE]+)f',part)]
        assert len(branch)==8192;vals.extend(branch)
    out=calibrated_path(db,label);out.parent.mkdir(exist_ok=True,parents=True)
    data=struct.pack('<16384f',*vals)
    if not out.exists() or out.read_bytes()!=data:
        with tempfile.NamedTemporaryFile(dir=out.parent,delete=False) as f:
            f.write(data)
            tmp=Path(f.name)
        tmp.replace(out)

def historical_cells():
    # Reconstruct the earlier estimate from the published release and measured interventions.
    base={(r['database'],r['condition'],int(r['seed'])):(float(r['candidate_pct']),'log/fvc-benchmark-adapters/native-cells.csv')
          for r in read(ROOT/'log/fvc-benchmark-adapters/native-cells.csv')}
    expected=dict(base)
    for kind in ('fvc-pair-preprocessing-trial','fvc-pair-preprocessing-regression'):
        p=K/kind/'cells.csv'
        for r in read(p):
            if r['db']==DB[0] or r['arm']!='candidate' or r['fold']!='full' or r['orientation']!='nn' or r['candidate']!='sensor-specific':continue
            key=(r['db'],r['mode'],int(r['seed']))
            if key in expected:expected[key]=(float(r['eer_pct']),str(p.relative_to(ROOT)))
    return base,expected

def check_native(arm,db,m,s,mask,orient,adapter,settings,native):
    data=pairs(arm,db,m,s,mask,orient,adapter,native)
    offline=scored(data,settings)
    actual=scored(data,settings,True)
    if any(x[2]!=y[2] for x,y in zip(offline,actual)):
        raise ValueError(f'Branch/KISA mismatch {native} {db} {m} {orient}')
    return actual

def validate_dev(lock):
    # This independent check exercises the actual frozen extractor as well as the matcher.
    batch([('final',db,m,s,EVEN) for db in DB for m,s in cells(DEV)])
    out=[]
    for db in DB:
        old=lock['preprocessing'][db]
        for m,s in cells(DEV):
            assert bankpath('final',db,m,s,EVEN).read_bytes()==bankpath(old,db,m,s,EVEN).read_bytes(),(db,m,'extractor parity')
            for orient in orientations(m):
                pts=check_native('final',db,m,s,EVEN,orient,lock['adapter'][db],lock['fusion'][db],'final')
                out.append(row('final',db,m,s,orient,'dev-native',metrics(pts,EVEN,lock['cutoffs'][db])))
    save('frozen-development-parity.csv',out)

def final_banks():
    lock=json.loads((OUT/'frozen.json').read_text())
    assert sha(LIBS['final'])==lock['sha256']
    for db in DB:
        if lock['adapter'][db]!='none':
            coefficients(db,lock['adapter'][db],OUT/'settings/adapters.h')
    validate_dev(lock)
    full_banks('final',rotations=True)

def summarize(rows):
    summary=[]
    for arm,split in sorted({(r['arm'],r['split']) for r in rows}):
        dbrows=[]
        for db in DB:
            subset=[r for r in rows if (r['db'],r['arm'],r['split'],r['orientation'])==(db,arm,split,'nn')]
            original=[r for r in subset if r['mode']=='clean']
            assert len(original)==1
            cond={}
            for mode in NOISE:
                rs=[r for r in subset if r['mode']==mode]
                assert {r['seed'] for r in rs}==set(TEST) and len(rs)==5
                cond[mode]=mean(r['eer_pct'] for r in rs)
            dbrows.append(dict(arm=arm,split=split,db=db,clean=original[0]['eer_pct'],noise=mean(cond.values()),**cond))
        summary.extend(dbrows)
        summary.append(dict(arm=arm,split=split,db='macro',**{k:mean(r[k] for r in dbrows) for k in ('clean','noise',*NOISE)}))
    return summary

def archive_cell(z,path,data):
    text=io.StringIO(newline='');w=csv.writer(text,lineterminator='\n')
    w.writerow(['finger_a','shot_a','finger_b','shot_b','kisa_milliscore','texture','minutiae'])
    w.writerows((101+i//8,1+i%8,101+j//8,1+j%8,s,t,m) for i,j,s,t,m in data)
    z.writestr(path,text.getvalue().encode())

def precompute_baselines():
    # Fill the ordinary measured-score cache while the independent frozen extractor runs.
    for db in DB:
        held='adapter-holdout-0-60' if db==DB[1] else 'fvc-benchmark-adapters-held-0'
        LIBS[held]=K/'dll'/held/'IndustryAlgorithm.dll'
        header=K/('fvc2002-adapter-60/adapter-holdout-0-60/continued.h' if db==DB[1] else 'all-sensor-60/held-0.h')
        coefficients(db,'package',HEADER)
        coefficients(db,'held-reference',header)
        for m,s in cells(TEST):
            for arm in ('release','current'):
                if not bankpath(arm,db,m,s,ALL).is_file():
                    continue
                for orient in orientations(m):
                    for label,native in (('package',arm),('held-reference',held)):
                        check_native(arm,db,m,s,ALL,orient,label,rule(db),native)
        print('Cached independent reference comparisons',db,flush=True)

def precompute_frozen():
    """Overlap KISA scoring of finished image banks with independent extraction."""
    import time
    lock=json.loads((OUT/'frozen.json').read_text())
    assert sha(LIBS['final'])==lock['sha256']
    waiting={(db,m,s) for db in DB for m,s in cells(TEST)}
    while waiting:
        ready=[job for job in sorted(waiting) if bankpath('final',*job,ALL).with_suffix('.json').is_file()
               and bankpath('final',job[0],'clean',0,ALL).with_suffix('.json').is_file()]
        if not ready:
            time.sleep(8)
        for db,m,s in ready:
            for orient in orientations(m):
                check_native('final',db,m,s,ALL,orient,lock['adapter'][db],lock['fusion'][db],'final')
            waiting.remove((db,m,s))
    print('All frozen original/noise scores cached',flush=True)

def evaluate():
    lock=json.loads((OUT/'frozen.json').read_text())
    assert sha(LIBS['final'])==lock['sha256'] and sha(FINAL/'onnxruntime.dll')==lock['runtime_sha256']
    original,historical=historical_cells()
    rows=[];audit=[];targets=[];rot=[];rotchanges=[];provenance=[]
    archive=OUT/'native-pairs.zip'
    with ZipFile(archive.with_suffix('.tmp'),'w',ZIP_DEFLATED,compresslevel=2) as z:
        for db in DB:
            held='adapter-holdout-0-60' if db==DB[1] else 'fvc-benchmark-adapters-held-0'
            LIBS[held]=K/'dll'/held/'IndustryAlgorithm.dll'
            header=(K/'fvc2002-adapter-60/adapter-holdout-0-60/continued.h' if db==DB[1] else K/'all-sensor-60/held-0.h')
            coefficients(db,'held-reference',header);coefficients(db,'package',HEADER)
            fixed=lock['cutoffs'][db]
            for m,s in cells(TEST):
                outputs={}
                for orient in orientations(m):
                    for arm in ('release','current','final'):
                        cfg=lock['fusion'][db] if arm=='final' else rule(db)
                        label=lock['adapter'][db] if arm=='final' else 'package'
                        pts=check_native(arm,db,m,s,ALL,orient,label,cfg,arm)
                        receipt=json.loads(bankpath(arm,db,m,s,ALL).with_suffix('.json').read_text())
                        provenance.append(dict(arm=arm,db=db,mode=m,seed=s,orientation=orient,extraction=receipt['source'],
                            matcher='direct KISA_Compare',dll_sha256=hash_asset(LIBS[arm]),template_sha256=receipt['sha256']))
                        stats=metrics(pts,ALL,fixed)
                        rows.append(row(arm,db,m,s,orient,'all-10',stats))
                        archive_cell(z,f'{arm}/{db}/{m}-{s}-{orient}.csv',pts)
                        outputs[arm]=pts
                        if arm=='final':
                            rows.append(row(arm,db,m,s,orient,'held-5',metrics(pts,ODD,fixed)))
                        else:
                            rows.append(row(arm,db,m,s,orient,'held-5-package-descriptive',metrics(pts,ODD,fixed)))
                            if orient=='nn':
                                val,src=(original if arm=='release' else historical)[db,m,s]
                                audit.append(dict(arm=arm,db=db,mode=m,seed=s,previous_cell_pct=val,evidence=src,
                                    directly_scored_pct=stats['eer_pct'],difference_pp=stats['eer_pct']-val))
                            fair=check_native(arm,db,m,s,ALL,orient,'held-reference',cfg,held)
                            rows.append(row(arm+'-held-adapter',db,m,s,orient,'held-5',metrics(fair,ODD,fixed)))
                            archive_cell(z,f'{arm}-held-adapter/{db}/{m}-{s}-{orient}.csv',
                                         (p for p in fair if not (p[0]//8%2 or p[1]//8%2)))
                            outputs[arm+'-held-adapter']=fair
                    for prior in ('current','current-held-adapter'):
                        for (i,j,v,t,k),(_,_,old,ot,om) in zip(outputs['final'],outputs[prior]):
                            fa,fb=101+i//8,101+j//8
                            specific=(db==DB[0] and ((fa,fb)==(103,104) or (fa==fb==105 and m=='mixed'))) or (
                                db==DB[1] and ((fa,fb)==(101,110) or fa==fb and fa in (106,110)))
                            if specific:
                                targets.append(dict(reference=prior,db=db,mode=m,seed=s,angle=0,orientation=orient,
                                    partition='cross' if fa%2!=fb%2 else ('held' if fa%2 else 'dev'),
                                    finger_a=fa,shot_a=1+i%8,finger_b=fb,shot_b=1+j%8,old_score=old,new_score=v,
                                    old_texture=ot,new_texture=t,old_minutiae=om,new_minutiae=k,fixed_cutoff=fixed/1000,
                                    old_accept=int(old>=fixed),new_accept=int(v>=fixed)))
            for d in (-15,-10,-5,0,5,10,15):
                for orient in (orientations('rotation') if d==10 else ('clean_noisy',)):
                    m=f'rot{d}'
                    pts=check_native('final',db,m,0,ODD,orient,lock['adapter'][db],lock['fusion'][db],'final')
                    base=check_native('final',db,'clean',0,ODD,'nn',lock['adapter'][db],lock['fusion'][db],'final')
                    if d==0:assert pts==base
                    rot.append(row('final',db,m,0,orient,'held-5',metrics(pts,ODD,fixed)))
                    archive_cell(z,f'rotation/{db}/{m}-{orient}.csv',pts)
                    for (i,j,v,t,k),(_,_,old,ot,om) in zip(pts,base):
                        if (v>=fixed)!=(old>=fixed):
                            rotchanges.append(dict(db=db,degree=d,orientation=orient,finger_a=101+i//8,shot_a=1+i%8,
                                finger_b=101+j//8,shot_b=1+j%8,old_score=old,new_score=v,old_accept=int(old>=fixed),
                                new_accept=int(v>=fixed),cutoff=fixed/1000,texture=t,minutiae=k))
            print('Scored',db,flush=True)
    archive.with_suffix('.tmp').replace(archive)
    with ZipFile(archive) as z:assert z.testzip() is None
    save('final-cells.csv',rows);save('summary.csv',summarize(rows));save('historical-reproduction.csv',audit)
    save('score-provenance.csv',provenance);save('target-pairs.csv',targets);save('rotation-held.csv',rot)
    if rotchanges:save('rotation-held-changes.csv',rotchanges)
    for r in read(OUT/'baseline-assets.csv'):assert sha(ROOT/r['path'])==r['sha256']
    print('Final and original baselines verified',flush=True)

if __name__=='__main__':
    if sys.argv[1]=='banks':final_banks()
    elif sys.argv[1]=='score':evaluate()
    elif sys.argv[1]=='warm':precompute_baselines()
    elif sys.argv[1]=='warm-final':precompute_frozen()
