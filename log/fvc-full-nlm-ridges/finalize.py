"""Freeze the selected development arm and measure all 93 cells, when eligible."""
import shutil
from evaluate import Results
from measure import Bank, checked_active, score
from common import *

def load(name):
    return json.loads((OUT/name).read_text())

def selected():
    a=load('A-decision.json')['passed']
    b=load('B-diagnostic.json')['evidence_pass'] and load('B-decision.json')['passed']
    return ('A' if a else '')+('B' if b else '')

def freeze_and_evaluate():
    baseline()
    arm=selected()
    if not arm:
        print('No candidate passed development gates.')
        return
    checked_active(arm)
    for letter in arm:
        reg=read(OUT/(letter+'-regression.csv'))
        assert len(reg)==62 and all(int(r['score_differences'])==0 for r in reg)
    dest=ROOT/'build/fvc-full-nlm-ridges-final'
    dest.mkdir(exist_ok=True)
    dll=dest/BINARY.name
    rt=dest/'onnxruntime.dll'
    for source,target in [(BINARY,dll),(BINARY.with_name(rt.name),rt)]:
        if target.exists():assert sha(source)==sha(target),str(target)
        else:shutil.copy2(source,target)
    lock=dict(arm=arm,dll=sha(dll),runtime=sha(rt),model=sha(MODEL),coefficients=sha(HEADER),
              protocol=sha(OUT/'protocol.json'),build=load('build-'+arm+'.json'),
              fixed_thresholds=CUT,source_commit=LOCK.get('source_commit'),dll_path=str(dll),
              runtime_path=str(rt))
    p=OUT/'frozen.json'
    if p.exists():assert json.loads(p.read_text())==lock
    else:p.write_text(json.dumps(lock,indent=2))
    bank=Bank(dll)
    results=Results('official')
    for db in DB:
        baseline_cells=original_scores(db)
        for mode,seed in scenarios(TEST):
            frames=bank.cell(db,mode,seed)
            values=score(bank,frames)
            before=baseline_cells[mode,seed]
            if (db==DB[0] or (db==DB[1] and 'A' not in arm) or (db==DB[2] and 'B' not in arm)):
                assert values==before
            results.add(db,mode,seed,'clean' if mode=='clean' else 'both',before,values)
            print('Frozen native',db,mode,seed,flush=True)
    assert len(results.cells)==186
    results.save()
    save_rows('official-templates.csv',bank.receipts.values())

if __name__=='__main__':freeze_and_evaluate()
