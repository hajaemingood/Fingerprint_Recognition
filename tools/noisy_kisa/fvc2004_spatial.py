"""FVC2004 local minutia verification on the existing development partitions."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
import json
from math import floor
import os
import shutil
from statistics import mean, median
import subprocess
import sys

from development_pair_coverage import FINGERS, mask_for, rates
from goal_banks import (CFG, DB, DEV, EVEN, K, LIBS, NOISE, ROOT, WORK, batch, input_rows,
                        read, run, save, sha)
from goal_score import calibrated_path, cells, metrics, pairs, rule, scored


DATABASE = DB[2]
OUTPUT = ROOT/'log/fvc2004-spatial-verification'
SCRATCH = WORK/'fvc2004-spatial'
STRENGTHS = (0, 10, 25, 50)
FIT_CELLS = (('clean',0), ('g40',13513), ('mixed',13513))
EVAL_CELLS = (*cells(DEV), ('rot-10',0), ('rot10',0))


def collect(branch):
    SCRATCH.mkdir(parents=True,exist_ok=True)
    directory=SCRATCH/branch
    directory.mkdir(exist_ok=True)
    exe=directory/'spatial.exe'
    sources=['tools/noisy_kisa/skeleton_match.cpp','tools/fvc/tiff_image.cpp',
             'tools/noise/image_transform.cpp','tools/noise/gaussian_noise.cpp']
    headers=['src/feature/skeleton_minutiae.h','src/feature/median3.h','src/matching/minutiae_geometry.h',
             'tools/noise/image_transform.h','tools/noise/gaussian_noise.h','tools/fvc/tiff_image.h']
    source_hashes={p:sha(ROOT/p) for p in sources+headers}
    research=K/'research'
    target='CMakeFiles/noisy_map_study.dir'
    subprocess.run(['g++','-std=c++17','-O3','-DNOMINMAX','-static',f'@{target}/includes_CXX.rsp',
                    str(ROOT/sources[0]),'-o',exe,f'@{target}/linkLibs.rsp'],cwd=research,check=True)
    model=K/'map.onnx'
    env=os.environ.copy()
    env['PATH']=str(research)+os.pathsep+env['PATH']
    # Windows checks its system directory before PATH. Pin the API-20 runtime beside the tool.
    runtime=directory/'onnxruntime.dll'
    shutil.copyfile(research/'onnxruntime.dll',runtime)
    assert sha(runtime)==sha(research/'onnxruntime.dll')
    libs=['libdeepprint_studies.a','libfingerprint_augmentation.a','libfingerprint_tiff.a','onnxruntime.dll']
    source_hashes.update({name:sha(research/name) for name in libs})
    if branch=='map':
        source_hashes['map.onnx']=sha(model)
    def extract(cell):
        m,s=cell
        manifest,images=input_rows(DATABASE,m,s)
        images=[r for r in images if int(r['finger']) in FINGERS]
        assert len(images)==40
        for r in images:
            assert sha(ROOT/r['path'])==r['tiff_sha256']
        out=directory/f'{m}-{s}.csv'
        receipt=out.with_suffix('.json')
        identity=dict(sources=source_hashes,manifest=sha(manifest),db=DATABASE,mode=m,seed=s,app_local_runtime=True,
                      mask=EVEN,images=[r['tiff_sha256'] for r in images])
        if receipt.exists() and out.exists():
            saved=json.loads(receipt.read_text())
            if saved['inputs']==identity and saved['sha256']==sha(out):
                return
        tmp=out.with_suffix('.tmp')
        run(exe,(ROOT/images[0]['path']).parent,tmp,EVEN,int(m[3:]) if m.startswith('rot') else 0,
            *([model] if branch=='map' else []),env=env)
        assert len(read(tmp))==780
        tmp.replace(out)
        receipt.write_text(json.dumps(dict(inputs=identity,sha256=sha(out))))
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(extract,dict.fromkeys((*FIT_CELLS,*EVAL_CELLS))))


def geometry_scores(mode,seed,branch):
    rows=read(SCRATCH/branch/f'{mode}-{seed}.csv')
    values={(int(r['i']),int(r['j'])): (floor(1000*float(r['local'])+.5) if int(r['valid']) else None)
            for r in rows}
    expected=list(i for i in range(80) if 101+i//8 in FINGERS)
    assert set(values)==set(combinations(expected,2))
    return values


def fit_local(local, training_ids):
    # Equal weight for clean, strong Gaussian and mixed training captures.
    genuine,impostor=[],[]
    for cell in FIT_CELLS:
        groups=([],[])
        for (i,j),v in local[cell].items():
            if v is not None and {101+i//8,101+j//8}<=training_ids:
                groups[int(i//8!=j//8)].append(v)
        if not all(groups):
            return None
        genuine.append(mean(groups[0]))
        impostor.append(mean(groups[1]))
    return mean(genuine),mean(impostor)


def evidence(local, scale):
    if local is None or scale is None or scale[0]<=scale[1]:
        return 0.
    positive,negative=scale
    return max(-1.,min(1.,(local-(positive+negative)/2)/(positive-negative)))


class Counts:
    def __init__(self):
        self.genuine=Counter()
        self.impostor=Counter()
        self.fa=self.fr=self.target_fa=self.other_fr=self.valid=0

    def add(self,i,j,s,fixed,valid):
        a,b=101+i//8,101+j//8
        self.valid+=valid
        if a==b:
            self.genuine[s]+=1
            self.fr+=s<fixed
            self.other_fr+=s<fixed and a not in (102,106)
        else:
            self.impostor[s]+=1
            self.fa+=s>=fixed
            self.target_fa+=s>=fixed and (a,b)==(102,106)

    def metrics(self):
        eer,t=rates(self.genuine,self.impostor)
        g,n=self.genuine.total(),self.impostor.total()
        return dict(eer_pct=eer,eer_cutoff=t/1000,genuine=g,impostor=n,fa=self.fa,fr=self.fr,
                    far_pct=100*self.fa/n,frr_pct=100*self.fr/g,target_fa=self.target_fa,
                    other_fr=self.other_fr,valid_geometry=self.valid)


def evaluate(branch):
    folder=OUTPUT/branch
    folder.mkdir(parents=True,exist_ok=True)
    protocol=dict(database=DATABASE,development_ids=FINGERS,validation='each of 10 two-ID combinations',
                  deep_baseline='ordinary residual calibrator fit on complementary 3 IDs, texture 0.22',
                  local_fit_cells=FIT_CELLS,evaluation_cells=EVAL_CELLS,strengths=STRENGTHS,
                  gate='clean and both seed-average noise EER at most baseline, strict overall noise reduction; '
                       'target false accepts decrease, total false accepts and other-ID false rejects do not rise '
                       'on clean + both-sided noise at the unchanged baseline operating thresholds')
    protocol['local_branch']=branch
    (folder/'protocol.json').write_text(json.dumps(protocol,indent=2))
    batch([('current',DATABASE,m,s,EVEN) for m,s in EVAL_CELLS])
    methods=('skeleton','map') if branch=='agreement' else (branch,)
    local={method:{c:geometry_scores(*c,method) for c in set(FIT_CELLS)|set(EVAL_CELLS)} for method in methods}
    prior=ROOT/'log/fvc-development-pair-coverage'
    ref={(int(r['hold_a']),int(r['hold_b']),r['mode'],int(r['seed'])):r for r in read(prior/'fold-cells.csv')
         if r['db']==DATABASE and r['recipe']=='ordinary'}
    sources={r['arm']:r for r in read(prior/'training.csv') if r['db']==DATABASE}
    totals=defaultdict(Counts)
    fold_rows,training,changed=[],[],[]
    for a,b in combinations(FINGERS,2):
        held={a,b}
        train_ids=set(FINGERS)-held
        label=f'pair-coverage-ordinary-{a}-{b}'
        assert set(map(int,sources[label]['training_ids'].split('|')))==train_ids
        assert sha(calibrated_path(DATABASE,label))==sources[label]['matrix_sha256']
        scales={method:fit_local(local[method],train_ids) for method in methods}
        fixed=round(float(ref[a,b,'clean',0]['fixed_cutoff'])*1000)
        for method,scale in scales.items():
            training.append(dict(hold_a=a,hold_b=b,train_ids='|'.join(map(str,sorted(train_ids))),method=method,
                                 mean_genuine=scale[0] if scale else '',mean_impostor=scale[1] if scale else '',
                                 fixed_cutoff=fixed/1000,deep_matrix_sha256=sources[label]['matrix_sha256']))
        for mode,seed in EVAL_CELLS:
            orient='clean_noisy' if mode.startswith('rot') else 'nn'
            baseline=scored(pairs('current',DATABASE,mode,seed,EVEN,orient,label),rule(DATABASE))
            folds={k:Counts() for k in STRENGTHS}
            for i,j,base,_,_ in baseline:
                if not {101+i//8,101+j//8}<=held:
                    continue
                features=[local[method][mode,seed][i,j] for method in methods]
                signals=[evidence(v,scales[method]) for method,v in zip(methods,features)]
                # When combining extractors, require the same sign and cap at the weaker evidence.
                adjustment=min(signals) if min(signals)>0 else (max(signals) if max(signals)<0 else 0.)
                valid=all(v is not None for v in features)
                for k in STRENGTHS:
                    s=max(0,min(1000,floor(base+k*adjustment+.5)))
                    folds[k].add(i,j,s,fixed,valid)
                    totals[k,mode,seed].add(i,j,s,fixed,valid)
                    if (s>=fixed)!=(base>=fixed):
                        changed.append(dict(hold_a=a,hold_b=b,mode=mode,seed=seed,orientation=orient,strength=k,
                                            finger_a=101+i//8,shot_a=1+i%8,finger_b=101+j//8,shot_b=1+j%8,
                                            base=base,adjusted=s,local='|'.join(map(str,features)),threshold=fixed))
            for k,counts in folds.items():
                st=counts.metrics()
                assert (st['genuine'],st['impostor'])==(56,64)
                if not k:
                    previous=ref[a,b,mode,seed]
                    assert all(abs(st[key]-float(previous[key]))<1e-9 for key in ('eer_pct','eer_cutoff','fa','fr'))
                fold_rows.append(dict(hold_a=a,hold_b=b,mode=mode,seed=seed,orientation=orient,strength=k,
                                      fixed_cutoff=fixed/1000,**st))
    pooled=[dict(strength=k,mode=m,seed=s,**counts.metrics()) for (k,m,s),counts in totals.items()]
    assert all((r['genuine'],r['impostor'])==(560,640) for r in pooled)
    save(folder/'fold-cells.csv',fold_rows)
    save(folder/'pooled-cells.csv',pooled)
    save(folder/'local-fit.csv',training)
    if changed:
        save(folder/'decision-changes.csv',changed)
    summary=[]
    for k in STRENGTHS:
        rows=[r for r in pooled if r['strength']==k]
        primary=[r for r in rows if r['mode']=='clean' or r['mode'] in NOISE]
        value=dict(strength=k,clean=next(r['eer_pct'] for r in primary if r['mode']=='clean'),
                   noise=mean(r['eer_pct'] for r in primary if r['mode'] in NOISE),
                   rotation=mean(r['eer_pct'] for r in rows if r['mode'].startswith('rot')),
                   **{f'noise_{s}':mean(r['eer_pct'] for r in primary if r['seed']==s) for s in DEV},
                   **{key:sum(r[key] for r in primary) for key in ('fa','fr','target_fa','other_fr')})
        base=summary[0] if k else value
        value['passes']=bool(k and value['noise']<base['noise'] and value['target_fa']<base['target_fa'] and
                             all(value[key]<=base[key] for key in ('clean','fa','other_fr',*(f'noise_{s}' for s in DEV))))
        summary.append(value)
    save(folder/'summary.csv',summary)
    print(json.dumps(summary,indent=2),flush=True)


def report():
    comparisons=[]
    for branch in ('skeleton','map','agreement'):
        comparisons.extend(dict(method=branch,**r) for r in read(OUTPUT/branch/'summary.csv'))
    save(OUTPUT/'summary.csv',comparisons)
    blob=json.loads((ROOT/'log/fvc-held-tuning/frozen.json').read_text())
    hashes=[]
    for label,expected in [('release',CFG['deployment_sha256']),('current',CFG['previous_candidate_sha256']),
                           ('final',blob['sha256'])]:
        p=LIBS[label]
        assert sha(p)==expected
        hashes.append(dict(path=str(p.relative_to(ROOT)),sha256=expected))
    for p in (K/'map.onnx',K/'research/onnxruntime.dll',ROOT/'tools/noisy_kisa/skeleton_match.cpp',
              ROOT/'src/feature/skeleton_minutiae.h',ROOT/'src/matching/minutiae_geometry.h'):
        hashes.append(dict(path=str(p.relative_to(ROOT)),sha256=sha(p)))
    save(OUTPUT/'assets.csv',hashes)
    raw=[]
    for branch in ('skeleton','map'):
        for mode,seed in EVAL_CELLS:
            groups=defaultdict(list)
            for (i,j),score in geometry_scores(mode,seed,branch).items():
                a,b=101+i//8,101+j//8
                group='genuine' if a==b else ('102-106' if (a,b)==(102,106) else 'other-impostor')
                groups[group].append(score)
            for group,values in groups.items():
                usable=[v/1000 for v in values if v is not None]
                raw.append(dict(method=branch,mode=mode,seed=seed,group=group,pairs=len(values),valid=len(usable),
                                mean_local=mean(usable) if usable else '',median_local=median(usable) if usable else ''))
    save(OUTPUT/'feature-separation.csv',raw)
    shifts=defaultdict(Counter)
    shot_shifts=defaultdict(Counter)
    for r in read(OUTPUT/'skeleton/decision-changes.csv'):
        if r['strength']=='10' and r['finger_a']==r['finger_b'] and not r['mode'].startswith('rot'):
            reason='new_reject' if int(r['adjusted'])<int(r['threshold']) else 'recovered'
            shifts[int(r['finger_a'])][reason]+=1
            shot_shifts[int(r['finger_a']),int(r['shot_a']),int(r['shot_b'])][reason]+=1
    drifts=[dict(finger=i,new_reject=shifts[i]['new_reject'],recovered=shifts[i]['recovered'],
                 net_extra_reject=shifts[i]['new_reject']-shifts[i]['recovered']) for i in FINGERS]
    save(OUTPUT/'skeleton-10-genuine-changes.csv',drifts)
    shot_rows=[dict(finger=i,shot_a=a,shot_b=b,new_reject=c['new_reject'],recovered=c['recovered'],
                    net_extra_reject=c['new_reject']-c['recovered']) for (i,a,b),c in shot_shifts.items()]
    save(OUTPUT/'skeleton-10-genuine-shot-changes.csv',sorted(shot_rows,key=lambda r:-r['net_extra_reject']))
    lines=['# FVC2004 국소 특징점 정합 실험','',
           '기준 후보 추출기에서 얻은 512차원 템플릿에 국소 공간 점수를 추가했다. 개발 손가락 102·104·106·108·110의 모든 두 손가락 조합을 보류하고, 각 조합의 나머지 세 손가락에서만 일반 잔차 보정기와 국소 점수 보정을 학습했다. 각 폴드의 일반 보정기 원본 운영 임계값을 모든 비교에 고정했다. 기준 150개 폴드·조건의 EER, EER 임계값, 오수락·오거부 건수가 직전 연구와 일치했다.','',
           '골격 방식은 이진화·세선화로 끝점과 분기점을 찾았다. 맵 방식은 저장소 map.onnx에 20% 여백의 ROI를 입력해 각도 채널에서 봉우리를 찾았다. 두 방식 모두 최대 36개 점에서 회전·이동을 허용하고 양방향으로 위치와 방향이 일치하는 점의 비율을 구했다. 겹침이 부족하면 기존 점수를 사용했다.','',
           '학습용 원본·σ40·혼합(13513)의 조건별 본인·타인 국소 평균에 같은 가중치를 주었다. 두 평균의 중점을 0으로 잡고 차이로 나눈 값을 −1~1로 제한했다. 여기에 강도를 곱해 기존 KISA 스케일의 천분점에 더했다. 합의 방식에서는 두 특징점 추출기가 같은 방향을 가리킬 때만 더 약한 쪽의 보정을 적용했다. 손가락 번호와 노이즈 종류는 정합 입력에 쓰지 않았다.','',
           '| 특징점 | 최대 보정(천분점) | 원본 EER | 양측 노이즈 EER | 인증 ±10° EER | 102–106 오수락 | 전체 오수락 | 104·108·110 오거부 | 전체 오거부 |',
           '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for r in comparisons:
        if r['method']!='skeleton' and r['strength']=='0':
            continue
        method='기준' if r['strength']=='0' else {'skeleton':'골격','map':'학습 맵','agreement':'합의'}[r['method']]
        lines.append('| '+' | '.join([method,r['strength']]+[f"{float(r[k]):.3f}%" for k in ('clean','noise','rotation')]
                                     +[r[k] for k in ('target_fa','fa','other_fr','fr')])+' |')
    winners=[r for r in comparisons if r['passes']=='True']
    focus=[r for r in raw if r['method']=='map' and r['mode']=='clean']
    target_mean=next(r['mean_local'] for r in focus if r['group']=='102-106')
    genuine_mean=next(r['mean_local'] for r in focus if r['group']=='genuine')
    finger_106=next(r for r in drifts if r['finger']==106)
    lines+=['','판정 기준은 원본·두 개발 시드에서 각각 EER 비악화, 노이즈 평균 EER 감소, 목표 쌍 오수락 감소, 전체 오수락과 나머지 손가락 오거부 비증가였다. '+
            ('기준을 충족한 설정은 '+', '.join(r['method']+' '+r['strength'] for r in winners)+'이다.' if winners else '측정한 아홉 설정 모두 이 기준을 충족하지 못했다.'),
            '',f"학습 맵의 원본 국소 점수 평균은 102–106 타인 쌍 {target_mean:.3f}, 전체 본인 쌍 {genuine_mean:.3f}였다. 약한 골격 보정에서 106번은 기존에 통과하던 본인 비교 {finger_106['new_reject']}회가 새로 거부됐고 기존 오거부 {finger_106['recovered']}회가 회복됐다. [손가락별 본인 판정 변화](skeleton-10-genuine-changes.csv) · [촬영본 조합별 변화](skeleton-10-genuine-shot-changes.csv)",
            '', '각 평가 셀은 타인 640쌍을 한 번씩, 고유 본인 140쌍을 서로 다른 학습 집합에서 네 번씩 채점했다. 노이즈는 시드 13217·13219와 여섯 양측 조건의 동일 가중 평균이다. 오류 건수는 원본과 12개 양측 노이즈 셀을 합산했다. 102–106은 832회, 전체 타인은 8,320회, 나머지 세 손가락 본인은 4,368회, 전체 본인은 7,280회다. ±10°는 인증만 회전한 별도 평균이다. 공통 백본은 과거 240장을 사용했다. 여기의 EER은 개발 오프라인 교차검증 값이다.','',
            '[전체 요약](summary.csv) · [본인·102–106·기타 타인의 국소 점수](feature-separation.csv) · [골격 조건별 지표](skeleton/pooled-cells.csv) · [학습 맵 조건별 지표](map/pooled-cells.csv) · [합의 조건별 지표](agreement/pooled-cells.csv) · [골격 판정 변경](skeleton/decision-changes.csv) · [학습 맵 판정 변경](map/decision-changes.csv) · [바이너리·모델 해시](assets.csv)','',
            '## 재현','','저장소 루트의 Windows 명령 프롬프트에서 실행한다. 기존 개발 템플릿과 직전 연구의 일반 보정 계수를 사용한다.','',
            '~~~cmd',r'python -B tools\noisy_kisa\fvc2004_spatial.py collect skeleton',r'python -B tools\noisy_kisa\fvc2004_spatial.py evaluate skeleton',
            r'python -B tools\noisy_kisa\fvc2004_spatial.py collect map',r'python -B tools\noisy_kisa\fvc2004_spatial.py evaluate map',r'python -B tools\noisy_kisa\fvc2004_spatial.py evaluate agreement',r'python -B tools\noisy_kisa\fvc2004_spatial.py report','~~~']
    (OUTPUT/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


if __name__=='__main__':
    if sys.argv[1:]==['report']:
        report()
        sys.exit(0)
    if len(sys.argv)!=3 or sys.argv[2] not in ('skeleton','map','agreement') or sys.argv[1:] == ['collect','agreement']:
        raise SystemExit('Use collect/evaluate and skeleton/map')
    {'collect':collect,'evaluate':evaluate}[sys.argv[1]](sys.argv[2])
