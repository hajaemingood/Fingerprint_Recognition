"""Evaluate a second frozen-backbone calibrator using the same two inner folds."""
from goal_development import *

def fit(db,a,mask,label):
    folder=WORK/'training'/db/label;folder.mkdir(parents=True,exist_ok=True)
    for m,s,name in [('clean',0,'0-clean'),('g40',13513,'13513-g40'),('mixed',13513,'13513-mixed')]:
        data=bankpath(a,db,m,s,EVEN).read_bytes()
        assert mask & ~EVEN==0
        (folder/(name+'.f32')).write_bytes(b''.join(data[2056*i+8:2056*(i+1)] if mask&(1<<(i//8)) else bytes(2048) for i in range(80)))
    mat=calibrated_path(db,label);mat.parent.mkdir(exist_ok=True,parents=True)
    run(WORK/'covariance.exe',folder,mask,mat)
    vals=struct.unpack('<16384f',mat.read_bytes())
    def vector(start):return '{'+','.join(f'{v:.9e}f' for v in vals[start:start+4096])+'}'
    p=folder/'continued.h'
    p.write_text('#pragma once\nnamespace fingerprint {\n'+''.join('inline constexpr float sensorAdapter_'+n+'[2][4096]={'+
                 vector(i)+','+vector(i+4096)+'};\n' for n,i in [('down',0),('up',8192)])+'}\n')
    return dict(db=db,arm=label,training_ids='|'.join(str(101+i) for i in range(10) if mask&(1<<i)),steps='rank16 shrink 0.65',
                rotation=0,header_sha256=sha(p),matrix_sha256=sha(mat))

def compare():
    run('g++','-std=c++17','-O3','tools/noisy_kisa/goal_covariance.cpp','-o',WORK/'covariance.exe')
    cfg=json.loads((OUT/'development-choice.json').read_text())
    decisions=read(OUT/'adapter-decisions.csv');training=read(OUT/'training-inputs.csv')
    cross=read(OUT/'adapter-cross-validation.csv');val1=(1<<1)|(1<<7)
    for db in DB:
        if not any(r['db']==db and r['recipe']=='ordinary' for r in decisions):continue
        a=cfg['preprocessing'][db];setting=cfg['fusion'][db];stats=[];baseline=[]
        for idx,val in enumerate((val1,EVEN^val1)):
            label=f'covariance-cv{idx}';training.append(fit(db,a,EVEN^val,label));rs=[]
            for m,s in cells(DEV)+[(f'rot{d}',0) for d in (-10,10)]:
                orient='clean_noisy' if m.startswith('rot') else 'nn'
                met=metrics(scored(pairs(a,db,m,s,EVEN,orient,label),setting),val,cfg['cutoffs'][db])
                rs.append(row(label,db,m,s,orient,'validation-'+str(val),met))
            cross.extend(rs);c,n=means([r for r in rs if not r['mode'].startswith('rot')])
            stats.append((c,n,mean(r['eer_pct'] for r in rs if r['mode'].startswith('rot'))))
            bs=[dict(r,eer_pct=float(r['eer_pct'])) for r in cross if r['db']==db and r['arm']=='none' and r['split']=='validation-'+str(val)]
            baseline.append(means(bs))
        c,n,rot=(mean(x[i] for x in stats) for i in range(3))
        wins=all(sum(x[:2])<=sum(y) for x,y in zip(stats,baseline))
        ok=wins and all(x<=mean(y[i] for y in baseline) for i,x in enumerate((c,n)))
        prev=cfg['adapter'][db].replace('-final','')
        old=next(r for r in decisions if r['db']==db and r['recipe']==prev)
        decisions.append(dict(db=db,recipe='covariance',clean=c,noise=n,rotation=rot,both_folds_nonworse=wins,eligible=ok))
        if ok and c+n<float(old['clean'])+float(old['noise']):
            cfg['adapter'][db]='covariance-final'
            training.append(fit(db,a,EVEN,'covariance-final'))
    save('calibration-cells.csv',cross);save('calibration-decisions.csv',decisions);save('calibration-sources.csv',training)
    (OUT/'selected.json').write_text(json.dumps(cfg,indent=2))
if __name__=='__main__':compare()
