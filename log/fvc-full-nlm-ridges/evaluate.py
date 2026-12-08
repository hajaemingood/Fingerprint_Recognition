import ctypes as ct
import gzip
import hashlib
import json
import shutil
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from statistics import mean
from common import *
from measure import Bank, checked_active, digest, score
from dist_screen import audit_gz

def make_mask():
    for name,source,namespace in [('release',ORIGINAL,'releaseAudit'),('candidate',SOURCE,'candidateAudit')]:
        text=(source/'src/feature/directional_denoising.h').read_text()
        markers=[('namespace fingerprint {','namespace '+namespace+' {'),
                 ('double residualCutoff)','double residualCutoff, unsigned char* mask, int* blocks)'),
                 ('// The dominant gradient','++(*blocks);\n            // The dominant gradient'),
                 ('const int index = y * width + x;\n                    ',
                  'const int index = y * width + x;\n                    mask[index]=1;\n                    ')]
        for before,after in markers:
            if before.startswith('const int'):
                pos=text.index('// The dominant gradient')
                assert text[pos:].count(before)==1
                text=text[:pos]+text[pos:].replace(before,after)
            else:
                assert text.count(before)==1
                text=text.replace(before,after)
        (WORK/(name+'-mask.h')).write_text(text)
    path=WORK/'mask.dll'
    run('g++','-O3','-std=c++17','-shared','-static','-Wl,--no-insert-timestamp',
        '-I'+str(WORK),'-I'+str(SOURCE/'src/feature'),OUT/'mask.cpp','-o',path)
    return path

class MaskAudit:
    def __init__(self):
        self.lib=ct.CDLL(str(make_mask()))
        self.lib.checkMask.argtypes=[ct.c_void_p,ct.c_int,ct.c_int,ct.c_void_p]
        self.lib.checkMask.restype=None
        self.cache={}
        self.rows=[]

    def cell(self,mode,seed):
        _,rows=input_rows(DB[1],mode,seed)
        flags=[]
        for r in rows:
            key=r['tiff_sha256']
            if key not in self.cache:
                p=ROOT/r['path']
                assert sha(p)==key
                typ,pixels=decoded(p)
                assert typ==2
                out=(ct.c_int*7)()
                self.lib.checkMask(pixels,300,300,out)
                assert out[1]==out[2] and out[3]==out[4]==0
                self.cache[key]=tuple(out)
            gate,old,new,maskdiff,outside,changed,writable=self.cache[key]
            self.rows.append(dict(mode=mode,seed=seed,finger=r['finger'],shot=r['shot'],input_sha256=key,
                image_gate=gate,release_blocks=old,candidate_blocks=new,mask_pixel_differences=maskdiff,
                inactive_pixel_differences=outside,changed_pixels=changed,writable_pixels=writable))
            flags.append(changed>0)
        return flags

class Results:
    def __init__(self,stage):
        self.stage=stage
        self.cells=[]
        self.changed=[]
        self.score_changes=[]

    def add(self,db,mode,seed,direction,base,trial):
        cut=CUT[db]
        assert base.keys()==trial.keys() and len(trial)==3160
        shifts=Counter()
        for i,j in base:
            old,new=base[i,j],trial[i,j]
            if old!=new:
                self.score_changes.append(dict(db=db,mode=mode,seed=seed,direction=direction,
                    finger_a=finger(i),shot_a=i%8+1,finger_b=finger(j),shot_b=j%8+1,
                    before=old,after=new,cutoff=cut,before_accept=int(old>=cut),after_accept=int(new>=cut)))
            if (old>=cut)==(new>=cut):continue
            genuine=finger(i)==finger(j)
            kind=('recovered_' if (new>=cut)==genuine else 'new_')+('fr' if genuine else 'fa')
            shifts[kind]+=1
            self.changed.append(dict(db=db,mode=mode,seed=seed,direction=direction,finger_a=finger(i),
                shot_a=i%8+1,finger_b=finger(j),shot_b=j%8+1,before=old,after=new,cutoff=cut,change=kind))
        for arm,values in [('dist',base),('trial',trial)]:
            metrics=counts([(i,j,v,cut) for (i,j),v in values.items()])
            assert metrics['genuine']==280 and metrics['impostor']==2880
            self.cells.append(dict(db=db,mode=mode,seed=seed,direction=direction,arm=arm,
                split='all-10',fixed_threshold=cut/1000,**metrics,**{k:(shifts[k] if arm=='trial' else 0)
                for k in ('new_fa','recovered_fa','new_fr','recovered_fr')}))

    def save(self):
        save_rows(self.stage+'-cells.csv',self.cells)
        path=OUT/(self.stage+'-changes.csv.gz')
        fields='db mode seed direction finger_a shot_a finger_b shot_b before after cutoff change'.split()
        with gzip.open(path,'wt',newline='',encoding='ascii') as f:
            writer=csv.DictWriter(f,fields);writer.writeheader();writer.writerows(self.changed)
        archives=[audit_gz(path,len(self.changed))]
        path=OUT/(self.stage+'-score-changes.csv.gz')
        fields='db mode seed direction finger_a shot_a finger_b shot_b before after cutoff before_accept after_accept'.split()
        with gzip.open(path,'wt',newline='',encoding='ascii') as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(self.score_changes)
        archives.append(audit_gz(path,len(self.score_changes)))
        save_rows(self.stage+'-archive.csv',archives)

def summary(cells,arm):
    groups=defaultdict(list)
    fa=fr=0
    for r in cells:
        if r['arm']!=arm or r['direction'] not in ('both','clean'):continue
        groups[r['mode']].append(float(r['eer_pct']))
        fa+=int(r['fa']);fr+=int(r['fr'])
    return dict(clean=mean(groups['clean']),noise=mean(mean(groups[m]) for m in NOISE),
                g40=mean(groups['g40']),mixed=mean(groups['mixed']),fa=fa,fr=fr)

def decide(arm,results):
    base,trial=[summary(results.cells,a) for a in ('dist','trial')]
    strict=('noise','g40') if arm=='A' else ('clean',)
    keys=('clean','noise','g40','fa','fr') if arm=='A' else ('clean','noise','fa','fr')
    gates=[]
    for k in keys:
        delta=trial[k]-base[k]
        passed=delta < -1e-10 if k in strict else delta<=1e-10
        gates.append(dict(metric=k,dist=base[k],trial=trial[k],delta=delta,
                          requirement='decrease' if k in strict else 'nonincrease',passed=int(passed)))
    save_rows(arm+'-gates.csv',gates)
    decision=dict(arm=arm,passed=all(r['passed'] for r in gates),dll=sha(BINARY),
                  protocol=sha(OUT/'protocol.json'),base=base,trial=trial)
    (OUT/(arm+'-decision.json')).write_text(json.dumps(decision,indent=2))
    print(decision,flush=True)

def experiment_a(scores_only=False):
    checked_active('A')
    assert len(read(OUT/'off-parity.csv'))==6
    base,trial=Bank(LIVE,True),Bank(BINARY)
    audit=None if scores_only else MaskAudit()
    results=Results('A-dev')
    for mode,seed in scenarios(DEV):
        flags=audit.cell(mode,seed) if audit else []
        left=base.cell(DB[1],mode,seed)
        right=trial.cell(DB[1],mode,seed)
        assert all(x==y for x,y,flag in zip(left,right,flags) if not flag)
        results.add(DB[1],mode,seed,'clean' if mode=='clean' else 'both',score(base,left),score(trial,right))
        if mode=='clean':base_clean,trial_clean=left,right
        if mode=='g40':
            results.add(DB[1],mode,seed,'enroll_only',score(base,left,base_clean),score(trial,right,trial_clean))
            results.add(DB[1],mode,seed,'probe_only',score(base,base_clean,left),score(trial,trial_clean,right))
        print('A dev',mode,seed,'changed inputs',sum(flags) if audit else 'see A-masks.csv',flush=True)
    results.save()
    if audit:
        save_rows('A-masks.csv',audit.rows)
        for name,bank in [('dist',base),('A',trial)]:
            bank.save_receipts('A-dev-templates-'+name+'.csv')
    decide('A',results)

if __name__=='__main__':
    experiment_a('--scores-only' in sys.argv)
