"""Audit the final pair archives and attach held/full decisions to the development report."""
import csv
import gzip
from collections import Counter, defaultdict
from functools import lru_cache
from statistics import mean
from acquire import DB, DIST, OUT, ROOT, audit_gz, compare_raw, counts, input_rows, matcher, read, save, sha, wire
from build import DLL
from final import protected
from develop import calibrated, error_change
from native_check import Inputs, parts
from report import main as development_report

def main():
    lock=protected()
    reports=read(OUT/'final-cells.csv')
    cells={(r['db'],r['mode'],int(r['seed']),r['split'],r['arm']):r for r in reports}
    shifts=defaultdict(Counter)
    error_counts=defaultdict(Counter)
    all_errors=defaultdict(Counter)
    mirror_comparator=matcher(DIST).KISA_Compare
    stored=Inputs(lock)
    receipts={r['input_sha256']:r for r in read(OUT/'final-templates.csv')}
    @lru_cache(maxsize=1)
    def mirror_views(mode,seed):
        frames=stored.load(input_rows(DB,mode,seed)[1],receipts)
        return {i:wire(parts(bytes(frame))[1]) for i,frame in frames.items()}
    oracle=Counter()
    for receipt in read(OUT/'final-archives.csv'):
        path=OUT/receipt['path'];db=path.name.split('-')[0]
        assert receipt=={k:str(v) for k,v in audit_gz(path,97960).items()}
        groups=defaultdict(list)
        with gzip.open(path,'rt') as stream:
            for r in csv.DictReader(stream):
                a,b=int(r['finger_a']),int(r['finger_b'])
                i,j=(a-101)*8+int(r['shot_a'])-1,(b-101)*8+int(r['shot_b'])-1
                held=(a%2==b%2==1)
                assert i<j and bool(int(r['held']))==held
                old,new,cut=int(r['dist']),int(r['candidate']),int(r['cutoff'])
                if db!=DB:assert old==new
                else:
                    mode,seed=r['mode'],int(r['seed'])
                    views=mirror_views(mode,seed)
                    mirror=compare_raw(mirror_comparator,views[i],views[j])
                    assert calibrated(old,(mirror-old)*.25,lock['offset'])==new
                    oracle[mode,seed]+=1
                    for arm,v in (('dist',old),('candidate',new)):
                        if (v>=cut)!=(a==b):
                            all_errors[mode,a,b][arm]+=1
                for split in (('held-5','all-10') if held else ('all-10',)):
                    groups[r['mode'],int(r['seed']),split].append((i,j,old,new,cut))
                if db==DB and held:
                    shifts[r['mode'],a,b][error_change(i,j,old,new,cut)]+=1
                    for arm,v in (('dist',old),('candidate',new)):
                        if (v>=cut)!=(a==b):
                            error_counts[a,b][arm]+=1
        for (m,s,split),obs in groups.items():
            assert len(obs)==len({(i,j) for i,j,*_ in obs})==(780 if split=='held-5' else 3160)
            for arm,x in [('dist',2),('candidate',3)]:
                cell=cells.pop((db,m,s,split,arm))
                assert all(abs(float(cell[k])-v)<1e-10 for k,v in counts([(r[0],r[1],r[x],r[4]) for r in obs]).items())
    assert not cells
    assert len(oracle)==31 and sum(oracle.values())==97960
    save(OUT/'final-reflection-parity.csv',[dict(db=DB,mode=m,seed=s,pairs=n,differences=0)
         for (m,s),n in oracle.items()])
    save(OUT/'final-finger-errors.csv',[dict(mode=m,id_a=a,id_b=b,**{k:c[k] for k in
        ('new_fa','recovered_fa','new_fr','recovered_fr','same')}) for (m,a,b),c in shifts.items()])
    by_pair=[dict(finger_a=a,finger_b=b,kind='FR' if a==b else 'FA',dist=c['dist'],
                  candidate=c['candidate'],delta=c['candidate']-c['dist'])
             for (a,b),c in sorted(error_counts.items())]
    save(OUT/'held-by-finger.csv',by_pair)
    save(OUT/'full-errors.csv',[dict(mode=m,id_a=a,id_b=b,kind='FR' if a==b else 'FA',
         dist=c['dist'],candidate=c['candidate'],delta=c['candidate']-c['dist'])
         for (m,a,b),c in sorted(all_errors.items())])
    development_report()
    doc=(OUT/'development.md').read_text(encoding='utf-8')
    sums={(r['split'],r['arm'],r['db']):r for r in read(OUT/'final-summary.csv')}
    old=sums['held-5','dist',DB];new=sums['held-5','candidate',DB];macro=sums['held-5','candidate','macro']
    def pct(r,key):return f"{float(r[key]):.4f}%"
    def delta(a,b,key):return f"{float(a[key])-float(b[key]):+.4f}%p"
    lines=['## 보류 손가락과 전체 10-ID의 직접 검증','',
        f"FVC2004 보류 5-ID의 원본 EER은 {pct(old,'clean')} → {pct(new,'clean')} ({delta(new,old,'clean')}), "
        f"양측 노이즈는 {pct(old,'noise')} → {pct(new,'noise')} ({delta(new,old,'noise')})였다. "
        f"고정 운영점 855점에서 원본과 양측 노이즈의 오수락은 {old['fa']} → {new['fa']}건, "
        f"오거부는 {old['fr']} → {new['fr']}건이었다.",'',
        '| 모집단 | DB | 배포 원본 → 후보 | 배포 노이즈 → 후보 | 후보 오수락 / 오거부 |',
        '| --- | --- | --- | --- | --- |']
    for (split,arm,db),n in sums.items():
        if arm!='candidate':continue
        o=sums[split,'dist',db]
        lines.append(f"| {split} | {db} | {pct(o,'clean')} → {pct(n,'clean')} | {pct(o,'noise')} → {pct(n,'noise')} | {n['fa']} / {n['fr']} |")
    lines+=['','보류 5-ID · 세 DB 동일 가중 목표 판정','']
    for key,target,label in [('clean',.5,'원본'),('noise',1.5,'양측 노이즈')]:
        value=float(macro[key])
        lines.append(f"- {label} {value:.4f}%로 목표 {target}% 미만을 "+('달성했다.' if value<target else f'달성하지 못했다. 목표선까지 {value-target:.4f}%p가 남았다.'))
    others=[r for (split,arm,db),r in sums.items() if split=='held-5' and arm=='candidate' and db not in (DB,'macro')]
    clean_limit=1.5-sum(float(r['clean']) for r in others)
    noise_limit=4.5-sum(float(r['noise']) for r in others)
    lines+=['',f"FVC2000과 FVC2002를 현재 점수에 고정하면 세 DB 목표를 달성하려면 FVC2004 보류 EER이 원본 {clean_limit:.4f}% 미만, 양측 노이즈 {noise_limit:.4f}% 미만이어야 한다."]
    lines+=['','| FVC2004 보류 조건 | 배포 EER → 후보 | 배포 오수락 / 오거부 → 후보 |','| --- | --- | --- |']
    for mode in dict.fromkeys(r['mode'] for r in reports):
        values=[]
        for arm in ('dist','candidate'):
            subset=[r for r in reports if (r['db'],r['split'],r['arm'],r['mode'])==(DB,'held-5',arm,mode)]
            values.append((mean(float(r['eer_pct']) for r in subset),*[sum(int(r[k]) for r in subset) for k in ('fa','fr')]))
        o,n=values
        lines.append(f'| {mode} | {o[0]:.4f}% → {n[0]:.4f}% | {o[1]} / {o[2]} → {n[1]} / {n[2]} |')
    lines+=['','보류 운영점에서 배포본의 오차가 가장 많았던 손가락 조합을 전체 검증 뒤에 확인했다. 아래 건수는 원본과 30개 양측 노이즈 셀의 합계다.','']
    for kind,label in [('FA','오수락'),('FR','오거부')]:
        r=max((row for row in by_pair if row['kind']==kind),key=lambda row:row['dist'])
        who=f"{r['finger_a']}–{r['finger_b']}" if kind=='FA' else f"{r['finger_a']}번 손가락"
        lines.append(f"- {who}의 {label} 건수는 {r['dist']}건에서 {r['candidate']}건으로 변했다.")
    lines+=['','[보류의 모든 손가락 조합](held-by-finger.csv)']
    fullold=sums['all-10','dist',DB];fullnew=sums['all-10','candidate',DB]
    fa_by_pair=Counter()
    for (m,a,b),c in all_errors.items():
        if a!=b:fa_by_pair[a,b]+=c['candidate']-c['dist']
    (a,b),growth=fa_by_pair.most_common(1)[0]
    lines+=['',f"전체 10-ID의 고정점에서는 FVC2004 오수락 {fullold['fa']} → {fullnew['fa']}건, "
            f"오거부 {fullold['fr']} → {fullnew['fr']}건이었다. 오수락이 가장 많이 증가한 {a}–{b} 쌍의 순증가는 {growth}건이었다. "
            "같은 촬영본 쌍이 시드·조건에 걸쳐 반복되므로 건수와 독립된 손가락 수를 구분해야 한다. [전체 10-ID 손가락·조건별 오류](full-errors.csv)"]
    checks=read(OUT/'score-changes.csv')
    other=[r for r in checks if r['db']!=DB]
    assert sum(int(r['all_score_changes']) for r in other)==0
    lines+=['',f"검증한 후보 SHA-256은 `{lock['dll']}`다. FVC2004에만 반전 특징을 추가했다. "
        f"FVC2000·2002 전체 10-ID의 {sum(int(r['all_pairs']) for r in other):,}쌍(그중 보류 {sum(int(r['held_pairs']) for r in other):,}쌍)에서 배포본과 점수 차이가 0건이었다. "
        "두 DB의 모든 최종 평가 입력에서 후보가 추출한 템플릿도 배포본과 바이트 단위로 일치했다. "
        "개발 원본·흑백 점에서 FVC2004와 다른 센서 간 양방향 비교 200건의 점수 차이도 0건이었다. [셀별 회귀 대조](score-changes.csv) · [교차 센서 대조](cross-sensor.csv)",'',
        "각 DB·조건·시드의 최종 점수는 동결한 DLL과 배포 DLL로 직접 계산했다. 노이즈 EER은 시드·조건·DB 순으로 동일 가중 평균했다. "
        "보류 93셀·72,540쌍을 포함해 전체 10-ID 293,880쌍을 채점하고 압축 파일을 다시 읽어 372개 지표 행을 재집계했다. "
        "배포 계수에는 과거 보류 ID가 포함됐고 공통 백본은 원본 240장으로 학습했다. 이번 반전 오프셋 +7점은 개발 5-ID 원본에서만 정했다. 전체 10-ID에는 그 개발 손가락도 포함된다. 결과의 적용 범위는 이 세 DB다. "
        "FVC2004 전체 97,960쌍의 반전 템플릿을 배포 DLL로 따로 비교해 후보 점수를 재구성했고 실제 DLL과의 차이는 0건이었다. "
        "[최종 집계](final-summary.csv) · [조건·시드·운영점](final-cells.csv) · [독립 재계산](final-reflection-parity.csv) · [손가락별 오류 변화](final-finger-errors.csv) · [압축 점수 행 수와 해시](final-archives.csv)",'',
        '### 템플릿 호환성과 실행 비용','',
        '후보 DLL에서 FVC2004의 기존 등록·새 인증 및 새 등록·기존 인증은 원래 방향으로 비교한다. 개발 10,140쌍과 보류 원본·흑백 점 1,560쌍에서 양방향 모두 배포 점수를 재현했다. 반전 결합 효과는 양쪽이 모두 새 템플릿일 때 생긴다. 기존 배포 DLL은 새 템플릿을 읽으면 오류 4를 반환했다. [개발 API 검증](dev-native.csv) · [보류 호환성](final-compatibility.csv)','',
        '| 개발 조건 | 추출 중앙값 / P95 (ms) · 배포 → 후보 | 비교 중앙값 / P95 (µs) · 배포 → 후보 | 중앙 템플릿 크기 · 배포 → 후보 |','| --- | --- | --- | --- |']
    bench={(r['mode'],r['arm'],r['operation']):r for r in read(OUT/'benchmark.csv')}
    for m in ('clean','impulse','g40'):
        def comparison(op):
            vals=[bench[m,arm,op] for arm in ('dist','candidate')]
            if op=='template':return ' → '.join(f"{int(float(v['median'])):,} B" for v in vals)
            return ' → '.join(f"{float(v['median']):.1f} / {float(v['p95']):.1f}" for v in vals)
        lines.append(f"| {m} | {comparison('extraction')} | {comparison('comparison')} | {comparison('template')} |")
    lines+=['','장당 추출 시간은 개발 손가락당 원본 촬영 2장으로 구성한 조건별 10장에서 번갈아 측정했다. 비교 시간은 같은 45쌍을 5회 반복했다. [시간 측정](benchmark.csv)','',
        '[별도 후보 DLL](../../build/fvc2004-reflection-final/IndustryAlgorithm.dll) · [런타임](../../build/fvc2004-reflection-final/onnxruntime.dll) · [소스·계수·운영점 동결](frozen.json) · [폴드별 실제 KISA 점수 대조](native-fold-parity.csv)','',
        '저장소 루트의 Windows 명령 프롬프트에서 전체 과정을 재현한다.','',
        '~~~bat','log\\fvc2004-reflection-typicality\\verify.cmd','~~~','']
    heading,development=doc.split('\n',1)
    top=(f"별도 빌드한 반전 결합 DLL의 **FVC2004 보류 5-ID** 결과는 원본 {pct(old,'clean')} → {pct(new,'clean')}, "
         f"양측 노이즈 {pct(old,'noise')} → {pct(new,'noise')}다. 고정점 오수락은 {old['fa']} → {new['fa']}건, "
         f"오거부는 {old['fr']} → {new['fr']}건이었다. FVC2000·2002의 동일 촬영본 쌍 점수 차이는 0건이다. "
         "[최종 결과 CSV](final-summary.csv) · [후보 DLL](../../build/fvc2004-reflection-final/IndustryAlgorithm.dll)")
    (OUT/'README.md').write_text(heading+'\n\n'+top+'\n'+development+'\n'+'\n'.join(lines),encoding='utf-8')
    print('Confirmed 293880 unique full pair/cell observations, 72540 held, all 372 final metric rows.',flush=True)

if __name__=='__main__':main()
