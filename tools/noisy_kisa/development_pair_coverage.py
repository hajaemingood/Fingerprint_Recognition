"""Audit the two development folds and compare ordinary/rotation fits on all ten held pairs."""
from collections import Counter, defaultdict
from itertools import combinations
from statistics import mean

from goal_covariance import fit as fit_covariance
from goal_development import train
from goal_score import (DB, DEV, EVEN, LIBS, NOISE, ROOT, WORK, basecut_cached, batch, cells,
                        metrics, pairs, rule, run, save, scored, sha)


REPORT = ROOT / 'log/fvc-development-pair-coverage'
FINGERS = (102, 104, 106, 108, 110)
PREVIOUS_GROUPS = ({102, 108}, {104, 106, 110})


def verify_inputs():
    jobs=[('current',db,mode,seed,EVEN) for db in DB for mode,seed in cells(DEV)]
    for db in DB[1:]:
        jobs.extend(('current',db,mode,seed,EVEN) for mode,seed in
                    [('g40',13513),('mixed',13513),('rot-10',0),('rot10',0)])
    jobs.extend(('current',DB[1],mode,0,EVEN) for mode in ('rot-5','rot5'))
    batch(jobs)


def mask_for(fingers):
    return sum(1 << (finger - 101) for finger in fingers)


def rates(positive, negative):
    """Use the crossing of discrete FAR and FRR used by the repository evaluator."""
    ng, ni = sum(positive.values()), sum(negative.values())
    accepted_genuine = accepted_other = 0
    previous = (50., 1001)
    for threshold in sorted(positive.keys() | negative.keys(), reverse=True):
        accepted_genuine += positive[threshold]
        accepted_other += negative[threshold]
        far, frr = accepted_other / ni, (ng - accepted_genuine) / ng
        current = (50 * (far + frr), threshold)
        if far == frr:
            return current
        if far > frr:
            return min((previous, current), key=lambda x: x[0])
        previous = current
    raise ValueError('No crossing in the supplied score distributions')


def audit():
    rows = []
    for db in DB:
        cutoff = basecut_cached(db)
        for mode, seed in cells(DEV):
            values = scored(pairs('current', db, mode, seed, EVEN, 'nn'), rule(db))
            counts = defaultdict(list)
            for i, j, score, texture, minutiae in values:
                a, b = 101 + i//8, 101 + j//8
                if a != b:
                    counts[a,b].append((score,int(1000*texture+.5),int(1000*minutiae+.5)))
            assert set(counts) == set(combinations(FINGERS, 2))
            for (a,b), scores in counts.items():
                assert len(scores) == 64
                represented = any(a in group and b in group for group in PREVIOUS_GROUPS)
                rows.append(dict(db=db, mode=mode, seed=seed, finger_a=a, finger_b=b,
                                 covered_by_previous_validation=int(represented), impostor=len(scores),
                                 false_accepts=sum(s >= cutoff for s,_,_ in scores),
                                 both_branch_false_accepts=sum(min(t,m)>=cutoff for _,t,m in scores),
                                 cutoff=cutoff/1000))
    save(REPORT/'previous-fold-coverage.csv', rows)
    return rows


def experiment(db, challenger):
    recipes = ('ordinary',challenger)
    selected_cells = cells(DEV) + [('rot-10',0), ('rot10',0)]
    totals = defaultdict(lambda: [Counter(),Counter(),0,0])
    folds, sources = [], []
    for a,b in combinations(FINGERS,2):
        validation = mask_for((a,b))
        training = EVEN ^ validation
        for recipe in recipes:
            label = f'pair-coverage-{recipe}-{a}-{b}'
            if recipe=='covariance':
                sources.append(fit_covariance(db,'current',training,label))
            else:
                sources.append(train(db,'current',training,recipe=='rotation',label))
            if recipe == 'ordinary':
                base = scored(pairs('current',db,'clean',0,EVEN,'nn',label),rule(db))
                fixed = round(metrics(base,training)['eer_cutoff']*1000)
            for mode,seed in selected_cells:
                direction = 'clean_noisy' if mode.startswith('rot') else 'nn'
                values = scored(pairs('current',db,mode,seed,EVEN,direction,label),rule(db))
                stats = metrics(values,validation,fixed)
                positive,negative = Counter(),Counter()
                for i,j,score,_,_ in values:
                    fa,fb = 101+i//8,101+j//8
                    if fa in (a,b) and fb in (a,b):
                        (positive if fa==fb else negative)[score] += 1
                assert positive.total()==56 and negative.total()==64
                eer,threshold = rates(positive,negative)
                assert abs(eer-stats['eer_pct'])<1e-10 and threshold==round(stats['eer_cutoff']*1000)
                folds.append(dict(db=db,hold_a=a,hold_b=b,recipe=recipe,mode=mode,seed=seed,
                                  orientation=direction,**stats))
                combined = totals[recipe,mode,seed]
                combined[0].update(positive)
                combined[1].update(negative)
                combined[2] += stats['fa']
                combined[3] += stats['fr']
    pooled = []
    for (recipe,mode,seed),(positive,negative,fa,fr) in totals.items():
        assert positive.total()==560 and negative.total()==640
        eer,cutoff = rates(positive,negative)
        pooled.append(dict(db=db,recipe=recipe,mode=mode,seed=seed,eer_pct=eer,eer_cutoff=cutoff/1000,
                           genuine_observations=560,distinct_genuine_pairs=140,distinct_impostor_pairs=640,
                           false_accepts=fa,false_rejects=fr,far_pct=100*fa/640,frr_pct=100*fr/560))
    return folds,pooled,sources


def report(coverage, pooled):
    lines = ['# 개발 손가락 쌍을 모두 보류하는 교차검증','',
             '개발 손가락은 102·104·106·108·110, 개발 노이즈 시드는 13217·13219다. 이전 두 검증 그룹에서 같은 그룹으로 배정된 타인 ID 조합은 10개 중 4개였다. 아래는 기존 기준 후보의 추출기와 센서별 기본 가중치, 전용 보정 없는 개발 원본 EER 임계값에서 센 오수락이다. 노이즈 합계는 양측 6조건 × 2시드다.','',
             '| DB | 원본 미포함 / 전체 오수락 | 노이즈 미포함 / 전체 오수락 |',
             '|---|---:|---:|']
    for db in DB:
        cells_out=[]
        for clean in (True,False):
            subset=[r for r in coverage if r['db']==db and (r['mode']=='clean')==clean]
            missing=sum(r['false_accepts'] for r in subset if not r['covered_by_previous_validation'])
            cells_out.append(f"{missing} / {sum(r['false_accepts'] for r in subset)}")
        lines.append('| '+db+' | '+' | '.join(cells_out)+' |')
    lines+=['','이 집계의 분모는 오수락 건수다. 원본에서 각 DB의 전체 타인 비교 수는 640회이고, 노이즈에서는 같은 쌍을 12개 조건·시드 셀에 걸쳐 총 7,680회 비교했다. 아래는 노이즈 오수락이 가장 많이 발생한 개발 쌍이다.','',
            '| DB | 개발 손가락 | 양측 노이즈 오수락 / 전체 오수락 | 해당 쌍에서 양쪽 분기 모두 임계값 이상 | 이전 검증에 포함 |','|---|---|---:|---:|---|']
    for db in DB:
        counts=Counter()
        for r in coverage:
            if r['db']==db and r['mode'] in NOISE:
                counts[r['finger_a'],r['finger_b']]+=r['false_accepts']
        (a,b),errors=counts.most_common(1)[0]
        both=sum(r['both_branch_false_accepts'] for r in coverage if r['db']==db and r['mode'] in NOISE
                 and (r['finger_a'],r['finger_b'])==(a,b))
        assert both<=errors
        previous=any(a in group and b in group for group in PREVIOUS_GROUPS)
        lines.append(f"| {db} | {a}–{b} | {errors} / {counts.total()} | {both} / {errors} | {'예' if previous else '아니오'} |")
    lines += ['', '## 두 손가락씩 함께 보류한 보정기 비교','',
              '가능한 두 손가락 조합 10개를 각각 보류하고 나머지 3개로 보정기를 학습했다. 두 DB 모두 기존 추출기, 고정 질감 비중 0.22, 학습 노이즈 시드 13513을 사용했다. FVC2002는 초기값·삼중항 순서·60스텝을 맞췄고 회전 실험에서만 매 배치 본인 4개 중 1개에 −10°, −5°, +5°, +10° 중 하나를 적용했다. FVC2004는 기존 방식의 20스텝 잔차 보정과 손가락 내 변동의 주성분 16개를 65% 축소하는 공분산 보정을 비교했다. 운영 임계값은 각 폴드에서 일반 보정기의 학습 손가락 원본으로 정해 양쪽에 고정했다.','',
              '각 조건에서 타인 촬영본 쌍 640개는 한 번씩, 고유 본인 쌍 140개는 서로 다른 훈련 집합에서 네 번씩 채점했다. 한 조건의 모든 보류 점수를 모아 EER을 구한 뒤 시드와 조건을 동일 가중했다. 이 값은 개발 교차검증 추정치다.','',
              '| DB | 보정기 | 원본 EER | 6조건 노이즈 EER | 인증 ±10° EER | 노이즈 FAR | 노이즈 FRR |',
              '|---|---|---:|---:|---:|---:|---:|']
    for db,recipe in sorted({(r['db'],r['recipe']) for r in pooled}):
        group=[r for r in pooled if (r['db'],r['recipe'])==(db,recipe)]
        clean=[r for r in group if r['mode']=='clean']
        noise=[r for r in group if r['mode'] in NOISE]
        rotation=[r for r in group if r['mode'].startswith('rot')]
        vals=(clean[0]['eer_pct'],mean(r['eer_pct'] for r in noise),mean(r['eer_pct'] for r in rotation),
              mean(r['far_pct'] for r in noise),mean(r['frr_pct'] for r in noise))
        lines.append('| '+db+' | '+recipe+' | '+' | '.join(f'{v:.3f}%' for v in vals)+' |')
    lines+=['','시드별 수치는 해당 개발 시드의 6조건 동일 가중 평균이다. 일반 보정기 대비 양의 차이는 EER 악화를 뜻한다.','',
            '| DB | 비교한 변경 | 원본 변화(%p) | 13217 노이즈 변화(%p) | 13219 노이즈 변화(%p) |','|---|---|---:|---:|---:|']
    for db,challenger in ((DB[1],'rotation'),(DB[2],'covariance')):
        changes=[]
        for seed in (0,*DEV):
            subset=[r for r in pooled if r['db']==db and r['seed']==seed and r['mode'] in ('clean',*NOISE)]
            changes.append(mean(r['eer_pct'] for r in subset if r['recipe']==challenger)
                           -mean(r['eer_pct'] for r in subset if r['recipe']=='ordinary'))
        lines.append('| '+db+' | '+challenger+' | '+' | '.join(f'{d:+.3f}' for d in changes)+' |')
    lines+=['','[기존 검증에서 빠진 쌍](previous-fold-coverage.csv) · [보류 점수로 계산한 셀별 EER](pooled-cells.csv) · [폴드별 EER·고정 임계값·오류 건수](fold-cells.csv) · [학습 ID·보정 계수 해시](training.csv)']
    lines += ['', '공통 백본은 과거 원본 240장을 사용했다. 이번 실험은 짝수 ID에서 기존 기준 후보 특징으로 계산한 오프라인 분기 점수를 사용했다. 이전 최종 홀수 ID와 최종 시드는 이 실험에 쓰지 않았다.',
              '', f"기준 DLL SHA-256은 {sha(LIBS['current'])}이다.", '',
              '재현 명령은 저장소 루트에서 실행한다. 이전 실험의 개발 템플릿과 보정기 학습 도구를 사용한다.','',
              '~~~cmd',r'python -B tools\noisy_kisa\development_pair_coverage.py','~~~']
    (REPORT/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


if __name__=='__main__':
    assert mask_for(FINGERS)==EVEN and DEV==(13217,13219)
    verify_inputs()
    coverage=audit()
    run('g++','-std=c++17','-O3','tools/noisy_kisa/goal_covariance.cpp','-o',WORK/'covariance.exe')
    results=[experiment(DB[1],'rotation'),experiment(DB[2],'covariance')]
    for i,name in enumerate(('fold-cells.csv','pooled-cells.csv','training.csv')):
        save(REPORT/name,[row for group in results for row in group[i]])
    report(coverage,[row for group in results for row in group[1]])
