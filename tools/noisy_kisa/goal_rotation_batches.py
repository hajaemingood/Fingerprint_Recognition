"""Development-only check of applying the same number of rotations to alternating batches."""
from goal_development import (DB, DEV, EVEN, OUT, ROOT, WORK, cells, compile_trainer, json,
                              mean, means, metrics, pairs, read, row, save, scored, sha, train)


def compare():
    lock=json.loads((OUT/'frozen.json').read_text())
    original=ROOT/'tools/noisy_kisa/id_train.cpp'
    source=WORK/'alternate_rotation.cpp'
    before='rotatePositive && k == 1'
    after='rotatePositive && step % 2 == 0 && (k == 1 || k == 2)'
    raw=original.read_text()
    assert raw.count(before)==1
    source.write_text(raw.replace(before,after))
    trainer=WORK/'alternate-rotation.exe'
    compile_trainer(source,trainer)
    rows=[];summary=[];sources=[]
    prior=read(OUT/'adapter-cross-validation.csv')
    for db in DB:
        if not any(r['arm']=='rotation-cv0' and r['db']==db for r in prior):
            continue
        a=lock['preprocessing'][db]
        for i,val in enumerate((130,EVEN^130)):
            label=f'alternating-rotation-cv{i}'
            sources.append(train(db,a,EVEN^val,True,label,trainer))
            out=[]
            for m,s in cells(DEV)+[('rot-10',0),('rot10',0)]:
                direction='clean_noisy' if m.startswith('rot') else 'nn'
                values=scored(pairs(a,db,m,s,EVEN,direction,label),lock['fusion'][db])
                out.append(row(label,db,m,s,direction,'validation-'+str(val),
                               metrics(values,val,lock['cutoffs'][db])))
            rows.extend(out)
            for recipe,group in [('alternate-batches',out)]+[(k,[dict(r,eer_pct=float(r['eer_pct'])) for r in prior
                if r['arm']==k+f'-cv{i}' and r['db']==db and r['split']=='validation-'+str(val)]) for k in ('ordinary','rotation')]:
                clean,noise=means(group)
                rotation=mean(r['eer_pct'] for r in group if r['mode'].startswith('rot'))
                summary.append(dict(db=db,validation_mask=val,recipe=recipe,clean=clean,noise=noise,rotation=rotation))
    save('rotation-batch-cells.csv',rows)
    save('rotation-batch-comparison.csv',summary)
    save('rotation-batch-training.csv',[dict(**r,trainer_source_sha256=sha(source),
         training_schedule='two of four positives in even steps, zero in odd steps') for r in sources])


if __name__=='__main__':
    compare()
