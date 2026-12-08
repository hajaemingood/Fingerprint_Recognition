"""Score the full unaffected sensors with the actual trial comparator and extractor."""
from measure import *

def regression(arm):
    checked_active(arm)
    trial=Bank(BINARY)
    base=Bank(LIVE,True)
    table=[]
    target=DB[1] if arm=='A' else DB[2]
    for db in DB:
        if db==target:continue
        expected=original_scores(db)
        for mode,seed in scenarios(TEST):
            a=base.cell(db,mode,seed)
            b=trial.cell(db,mode,seed)
            differences=sum(x!=y for x,y in zip(a,b))
            x=score(base,a)
            y=score(trial,b)
            assert x==expected[mode,seed]
            table.append(dict(db=db,mode=mode,seed=seed,all_pairs=len(x),template_differences=differences,
                              score_differences=sum(x[k]!=y[k] for k in x)))
            print(arm,'regression',db,mode,seed,table[-1]['score_differences'],flush=True)
    save_rows(arm+'-regression.csv',table)
    trial.save_receipts(arm+'-regression-templates.csv')
    assert all(r['template_differences']==r['score_differences']==0 for r in table)

if __name__=='__main__':
    import sys
    regression(sys.argv[1])
