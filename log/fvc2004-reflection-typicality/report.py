"""Recompute each development cell from the saved scores and report the paired changes."""
import csv
import gzip
import json
from collections import Counter,defaultdict
from statistics import mean,median
from acquire import CFG, DIST, HISTORY, OUT, audit_gz, counts, read, save, sha
from develop import ARMS,error_change

def main():
    lock=json.loads((OUT/'decision.json').read_text())
    assert lock['deployment']==sha(DIST) and lock['protocol']==sha(OUT/'protocol.json')
    for r in read(OUT/'archives.csv'):
        assert r=={k:str(v) for k,v in audit_gz(OUT/r['path'],int(r['rows'])).items()}
    groups=defaultdict(list)
    shifts=defaultdict(Counter)
    with gzip.open(OUT/'development-pairs.csv.gz','rt') as stream:
        for row in csv.DictReader(stream):
            a,b=int(row['finger_a']),int(row['finger_b'])
            i,j=(a-101)*8+int(row['shot_a'])-1,(b-101)*8+int(row['shot_b'])-1
            fold=(int(row['held_a']),int(row['held_b']))
            assert i<j and {a,b}<=set(fold)
            cut=int(row['fixed'])
            for arm in ARMS:
                score=int(row[arm])
                key=row['mode'],int(row['seed']),arm
                for split in (fold,()):
                    groups[key,split].append((i,j,score,cut))
                if arm!='dist':
                    label=error_change(i,j,int(row['dist']),score,cut)
                    shifts[arm,*key[:2],a,b][label]+=1
    fold_rows=read(OUT/'fold-cells.csv')
    cells=read(OUT/'cells.csv')
    for r in fold_rows+cells:
        fold=(int(r['held_a']),int(r['held_b'])) if 'held_a' in r else ()
        obs=groups.pop(((r['mode'],int(r['seed']),r['arm']),fold))
        assert len(obs)==(120 if fold else 1200)
        assert all(abs(float(r[k])-v)<1e-10 for k,v in counts(obs).items())
    assert not groups
    save(OUT/'finger-errors.csv',[dict(arm=arm,mode=m,seed=s,id_a=a,id_b=b,**{k:v[k]
        for k in ('new_fa','recovered_fa','new_fr','recovered_fr','same')}) for (arm,m,s,a,b),v in shifts.items()])
    summ=read(OUT/'selection.csv')
    base=summ[0]
    labels={'dist':'배포 DLL','reflection':'좌우 반전 점수 결합','typicality':'평균 특징과의 유사도 보정'}
    lines=['# FVC2004 DB1_B의 좌우 반전 정합과 템플릿 점수 보정','']
    def para(x):
        lines.extend((x,''))
    def table(header,rows):
        lines.extend(('| '+' | '.join(header)+' |','| '+' | '.join('---' for _ in header)+' |'))
        lines.extend('| '+' | '.join(str(v) for v in row)+' |' for row in rows)
        lines.append('')
    if not lock['selected']:
        para('두 후보가 사전 승격 기준을 충족하지 못해 개발 단계에서 종료했다. 최종 손가락과 시드는 사용하지 않았다.')
    else:
        para('개발 단계에서 '+labels[lock['selected']]+'을 선택했다.')
    table(['개발 10폴드','원본 EER','양측 6조건 EER','시드 13217 / 13219','고정점 오수락 / 오거부'],
        [(labels[r['arm']],f"{float(r['clean']):.4f}%",f"{float(r['noise']):.4f}%",
        f"{float(r['noise_13217']):.4f}% / {float(r['noise_13219']):.4f}%",r['fa']+' / '+r['fr']) for r in summ])
    for r in summ[1:]:
        para(f"{labels[r['arm']]}의 배포 대비 차이는 원본 {float(r['clean'])-float(base['clean']):+.4f}%p, "
            f"노이즈 {float(r['noise'])-float(base['noise']):+.4f}%p, 오수락 {int(r['fa'])-int(base['fa']):+d}건, "
            f"오거부 {int(r['fr'])-int(base['fr']):+d}건이다. [개발 판정 및 각 시드 σ=5](selection.csv)")
    para('개발 원본에서 본인 점수가 낮은 촬영본 쌍과 타인 점수가 높은 쌍을 같은 운영점에서 추적했다. 첫 후보는 두 영상을 각각 좌우 반전한 뒤 배포본에서 다시 추출하고 반전끼리 비교한 점수에 25%를 부여했다. 둘째 후보는 학습 측 원본의 분기별 평균 특징 벡터와 각 입력이 얼마나 비슷한지 계산해 보정했다. 두 방법의 보정폭은 최대 ±30점이다. 각 후보의 점수 오프셋과 운영 임계값은 학습 측의 세 손가락 원본에서만 계산했다. [사전 고정한 식과 승격 기준](protocol.json) · [폴드별 학습 정보](folds.csv)')
    para('## 원본에서 어떤 판정이 바뀌었나')
    table(['후보','새 오수락','회복한 오수락','새 오거부','회복한 오거부'],[
        (labels[r['arm']],r['new_fa'],r['recovered_fa'],r['new_fr'],r['recovered_fr']) for r in cells
        if r['mode']=='clean' and r['arm']!='dist'])
    with gzip.open(OUT/'development-pairs.csv.gz','rt') as stream:
        focus=[r for r in csv.DictReader(stream) if (r['mode'],r['held_a'],r['held_b'])==('clean','102','106')
               and (r['finger_a'],r['shot_a'],r['finger_b'],r['shot_b']) in
               [('106','2','106','3'),('106','2','106','5'),('102','4','106','5')]]
    table(['촬영본 쌍 · 102/106 보류 폴드','기준 임계값','배포','반전 결합','평균 특징 보정'],[
        (f"{r['finger_a']}_{r['shot_a']}–{r['finger_b']}_{r['shot_b']}",r['fixed'],*[r[k] for k in ARMS]) for r in focus])
    para('촬영본과 조건이 같은 행에서 수락 여부를 비교했다. 셀마다 본인 560건과 타인 640건이며, 같은 본인 쌍이 서로 다른 학습 집합을 쓰는 네 폴드에 등장한다. 정량적 위치 차이나 생체 변형의 정답은 없다. [손가락별 오류 증감](finger-errors.csv) · [판정이 바뀐 촬영본](changed-pairs.csv.gz)')
    acquisition=json.loads((OUT/'acquisition.json').read_text())
    times=sorted(float(r['extract_ms']) for r in read(OUT/'extraction.csv'))
    para(f"등록·인증 양측에 같은 종류의 노이즈를 적용했다. 개발 입력 {acquisition['images']}장에 대해서는 반전 처리를 메모리에서 수행해 배포 DLL로 직접 특징을 추출했다. 반전 입력의 추가 추출 중앙값은 {median(times):.1f}ms였다(4개 작업 병렬 실행 시의 장당 경과시간). 원래 방향은 입력·추출기 해시가 같은 배포 템플릿을 재사용했다. 13개 셀에서 원래 방향과 반전 방향을 각각 10,140쌍 직접 비교했고 배포 기준과 기존 기록의 차이는 0건이었다. 후보 점수는 오프라인에서 결합했다. [배포·모델·계수 해시](assets.csv) · [직접 비교 점수](native-pairs.csv.gz)")
    para(f"검증 시 압축 점수 15,600행에서 {len(fold_rows)}개 폴드 지표와 {len(cells)}개 합산 지표를 다시 계산했다. [촬영본별 점수](development-pairs.csv.gz) · [조건별 EER 및 고정점 FAR·FRR](cells.csv) · [폴드별 임계값 및 지표](fold-cells.csv) · [행 수와 해시](archives.csv)")
    if not lock['selected']:
        previous=[r for r in read(HISTORY/'summary.csv') if r['split']=='held-5' and r['arm']=='candidate' and r['db'] in (CFG['db'],'macro')]
        table(['기존 보류 검증 · 배포 계수','원본 EER','양측 노이즈 EER'],[
            (r['db'],f"{float(r['clean']):.4f}%",f"{float(r['noise']):.4f}%") for r in previous])
        para('새 후보 DLL은 생성하지 않았다. 기존 배포 검증에서 세 DB 평균 목표선까지 원본 0.2738%p, 양측 노이즈 0.6863%p가 남았다. 공통 백본은 원본 240장으로 학습했고 과거 보류 ID가 배포 계수 학습에 포함됐다. [기존 최종 검증](../fvc2004-repair-crosscheck-deployment/README.md)')
    para('저장소 루트의 Windows 명령 프롬프트에서 개발 실험을 재현한다.')
    para('~~~bat\nlog\\fvc2004-reflection-typicality\\reproduce.cmd\n~~~')
    development='\n'.join(lines)
    (OUT/'development.md').write_text(development,encoding='utf-8')
    if not (OUT/'final-summary.csv').exists():
        (OUT/'README.md').write_text(development,encoding='utf-8')
    print(f'Verified {len(fold_rows)+len(cells)} cells from archived pairs',flush=True)

if __name__=='__main__':
    main()
