"""Audit the pair-level observations and render the decision using the locked gates."""
from collections import Counter,defaultdict
from math import ceil
from statistics import median
from common import *
from experiment_a import ARMS,metrics
from goal_score import calibrated_path

def audit():
    for rec in read(OUT/'archives-a.csv')+read(OUT/'archives-b.csv'):
        assert rec=={k:str(v) for k,v in audit_gz(OUT/rec['path'],int(rec['rows'])).items()}
    groups=defaultdict(list);focus=defaultdict(Counter);changed=[];seen=set()
    with gzip.open(OUT/'development-pairs.csv.gz','rt') as f:
        for r in csv.DictReader(f):
            i,j=index(r,'a'),index(r,'b')
            a,b=int(r['hold_a']),int(r['hold_b']);m,s=r['mode'],int(r['seed'])
            assert i<j and {finger(i),finger(j)}<={a,b}
            key=(m,s,a,b,i,j);assert key not in seen;seen.add(key)
            k=int(r['fixed']);scores=[int(r[x]) for x in ('dist','previous_mcc','quality_mcc','random_mcc')]
            groups[m,s,a,b].append((i,j,k,scores))
            old,new=scores[0]>=k,scores[2]>=k;genuine=finger(i)==finger(j)
            if old!=new:
                label=('recovered_' if new==genuine else 'new_')+('fr' if genuine else 'fa')
                changed.append(dict(**r,error_change=label))
                focus[m,finger(i),finger(j)][label]+=1
    fold=read(OUT/'fold-cells.csv');pooled=read(OUT/'pooled-cells.csv')
    assert len(seen)==15600 and len(fold)==520 and len(pooled)==52
    for r in fold+pooled:
        m,s=r['mode'],int(r['seed'])
        obs=groups[m,s,int(r['hold_a']),int(r['hold_b'])] if 'hold_a' in r else [
            v for a,b in FOLDS for v in groups[m,s,a,b]]
        assert len(obs)==(120 if 'hold_a' in r else 1200)
        assert all(abs(float(r[k])-v)<1e-10 for k,v in metrics(obs,ARMS.index(r['arm'])).items())
    save(OUT/'changed-a.csv',changed)
    save(OUT/'finger-shifts.csv',[dict(mode=m,finger_a=a,finger_b=b,**{k:c[k] for k in
        ('new_fa','recovered_fa','new_fr','recovered_fr')}) for (m,a,b),c in sorted(focus.items())])
    return changed

def main():
    changed=audit()
    pooled=read(OUT/'pooled-cells.csv')
    sums={r['arm']:r for r in read(OUT/'summary-a.csv')}
    def cell(arm,mode,seed):
        return next(r for r in pooled if (r['arm'],r['mode'],int(r['seed']))==(arm,mode,seed))
    ref=sums['dist'];new=sums['quality-mcc']
    gate=[]
    for k in ('clean',*[f'noise_{s}' for s in DEV],'fa','fr'):
        x,y=float(ref[k]),float(new[k]);gate.append(dict(arm='A',criterion=k,baseline=x,observed=y,
            delta=y-x,pass_gate=int(y<=x+1e-10)))
    for s in DEV:
        x,y=[float(cell(a,'g5',s)['eer_pct']) for a in ('dist','quality-mcc')]
        gate.append(dict(arm='A',criterion=f'g5_{s}',baseline=x,observed=y,delta=y-x,pass_gate=int(y<=x+1e-10)))
    delta=min(float(new[k])-float(ref[k]) for k in ('noise','clean'))
    gate.append(dict(arm='A',criterion='strict gain: smaller clean/noise delta',baseline=0,observed=delta,
        delta=delta,pass_gate=int(delta < -1e-10)))
    speckle=read(OUT/'speckle-gate.csv');eligible=sum(int(r['passed']) for r in speckle)
    gate.append(dict(arm='B',criterion='replicated folds',baseline=6,observed=eligible,
        delta=eligible-6,pass_gate=int(eligible>=6)))
    save(OUT/'selection.csv',gate)
    # If a different implementation/data set qualifies, stop here rather than reporting a rejection.
    assert any(not r['pass_gate'] for r in gate if r['arm']=='A') and eligible<6
    tiffs=[]
    for m,s in [*CELLS,('g5',TRAIN),('speckle',TRAIN)]:
        manifest,_=input_rows(DB,m,s)
        for i,r in inputs(m,s).items():
            assert sha(ROOT/r['path'])==r['tiff_sha256']
            tiffs.append(dict(db=DB,mode=m,seed=s,finger=finger(i),shot=i%8+1,
                path=r['path'],sha256=r['tiff_sha256'],manifest=manifest.name))
    save(OUT/'development-inputs.csv',tiffs)
    sources=[OUT/'protocol.json',*sorted(OUT.glob('*.py')),OUT/'measure.cpp',OUT/'reproduce.cmd',
        *[ROOT/'tools/noisy_kisa'/p for p in ('mcc_probe.cpp','mcc_evaluate.py','projection_noise_math.cpp',
        'repair_crosscheck_inputs.py','repair_crosscheck_validate.py','dist_screen.py','development_pair_coverage.py')],
        calibrated_path(DB,'package'),MCC/'training.csv',MCC/'development-pairs.csv.gz',
        STUDY/'frozen.json',STUDY/'development-pairs.csv.gz',STUDY/'dev-extraction.csv',
        REVIEW/'review-development-cells.csv',WORK/'measure.dll']
    save(OUT/'reproduction.csv',[dict(path=str(p.relative_to(ROOT)),sha256=sha(p)) for p in sources])
    assert sha(LIVE)==CFG['baseline']
    summary=[r for r in read(STUDY/'summary.csv') if r['arm']=='candidate']
    save(OUT/'last-verified.csv',[dict(**r,source='previous frozen deployment verification',dll_sha256=sha(LIVE)) for r in summary])
    rr=read(OUT/'repeatability.csv');timings=read(OUT/'timing-a.csv')
    times=sorted(float(r['extract_ms']) for r in read(OUT/'point-extraction.csv'))
    lines=[]
    def table(head,rows):
        lines.append('| '+' | '.join(head)+' |');lines.append('| '+' | '.join('---' for _ in head)+' |')
        for row in rows:lines.append('| '+' | '.join(map(str,row))+' |')
        lines.append('')
    def paragraph(t):lines.extend((t,''))
    paragraph('# FVC2004 특징점 재검출과 스페클 대비 실험')
    paragraph('**두 실험 모두 개발 단계에서 종료했다.** 특징점 신뢰도 선별은 두 시드에서 재검출률을 높였으나 원본 EER과 전체 오거부가 증가했다. 스페클 대비 손실과 분기 점수 악화의 관계는 두 개발 시드에서 함께 재현된 폴드가 3/10이었다. 승격된 인식 DLL은 없다. [사전 규약](protocol.json) · [승격 기준별 격차](selection.csv)')
    paragraph('## 실험 A')
    table(['개발 10폴드','원본 EER','양측 노이즈','13217 / 13219 노이즈','오수락 / 오거부'],[
        (label,f"{float(sums[a]['clean']):.4f}%",f"{float(sums[a]['noise']):.4f}%",
        f"{float(sums[a]['noise_13217']):.4f}% / {float(sums[a]['noise_13219']):.4f}%",f"{sums[a]['fa']} / {sums[a]['fr']}")
        for a,label in zip(ARMS,['배포 DLL','직전 조건부 MCC','신뢰도 선택 MCC','동수 무작위 선택 MCC'])])
    paragraph('좌표는 128×128로 정규화했다. 같은 촬영본의 원본과 σ=5 사이에서 종류가 같고 거리 3 이하, 방향차 30° 이하인 점을 거리순으로 일대일 대응했다. 끝점은 유향, 분기점은 축 방향이다. 각 점의 17×17 패치에서 중앙값 필터 후 밝기 P90−P10과 내부 중앙차분의 방향 일관성을 측정했다. 학습 측 세 ID의 시드 13513으로 로지스틱 계수를 적합하고, 끝점·분기점마다 상위 75%를 올림하여 남겼다. 동일 유형별 수의 무작위 선택과 대조했다. 세 MCC 방식의 짧은 템플릿 양측 조건, ±15점 제한과 학습 측 MCC 계수는 공통이다. 새 점수는 오프라인에서 계산했다. [학습 계수](training.csv) · [특징점별 대응](point-labels.csv.gz)')
    table(['개발 평가 시드','전체 점 재검출','신뢰도 선택','무작위 선택'],[
        (s,*[f"{float(next(r['repeat_pct'] for r in rr if int(r['seed'])==s and r['arm']==a)):.2f}%" for a in ('all','quality','random')]) for s in DEV])
    paragraph('학습에서 보류한 개발 손가락에서 양방향 점 관측을 집계했다. 같은 촬영본이 여러 폴드에 등장한다. 점의 재검출과 서로 다른 촬영본의 본인 비교는 별도로 평가했다. [분자·분모](repeatability.csv)')
    table(['FVC2004 개발 조건','배포 EER','A EER','배포 FA / FR','A FA / FR'],[
        (m,f"{mean(float(r['eer_pct']) for r in pooled if r['arm']=='dist' and r['mode']==m):.4f}%",
        f"{mean(float(r['eer_pct']) for r in pooled if r['arm']=='quality-mcc' and r['mode']==m):.4f}%",
        *[' / '.join(str(sum(int(r[k]) for r in pooled if r['arm']==a and r['mode']==m)) for k in ('fa','fr')) for a in ('dist','quality-mcc')])
        for m in CFG['conditions']])
    paragraph('A에서 원본 EER이 +0.0670%p, 전체 노이즈가 +0.0335%p, 시드 13217의 노이즈 평균이 +0.0986%p였다. 해당 시드 σ=5는 2.3996%→2.9911%(+0.5915%p)였고, 13219에서는 2.8348%→2.5670%였다. 전체 오수락은 11건 감소하고 오거부는 10건 증가했다. 원본에서 본인 점수 하위 5%가 864→856점, 타인 상위 1%가 873→871점이었다. 원본의 신규/회복 오수락은 1/4건, 신규/회복 오거부는 6/1건이었다. [조건별 점수 분포](pooled-cells.csv) · [폴드별 EER·두 임계값·FAR·FRR](fold-cells.csv)')
    examples=[next(r for r in changed if r['mode']==m and r['error_change']==e) for m,e in [('clean','new_fr'),('clean','recovered_fa'),('g5','new_fr')]]
    table(['조건 / 시드','개발 보류 폴드','촬영본 쌍','배포→A / 운영점','판정 변화'],[(r['mode']+' / '+r['seed'],r['hold_a']+'·'+r['hold_b'],
        f"{r['finger_a']}_{r['shot_a']}–{r['finger_b']}_{r['shot_b']}",f"{r['dist']}→{r['quality_mcc']} / {r['fixed']}",r['error_change']) for r in examples])
    paragraph('각 예시는 해당 두 손가락 보류 폴드의 운영점 기준이다. [전체 판정 변화](changed-a.csv) · [손가락 쌍별 변화](finger-shifts.csv) · [모든 촬영본 쌍·네 점수](development-pairs.csv.gz)')
    paragraph('## 실험 B')
    paragraph('기존 배포 검증에서 FVC2004 보류 5-ID의 양측 스페클은 EER 4.1808%, 고정점 오수락 25건·오거부 99건이었다. 이번 실험에서 밝기 구간과 분기를 고르는 데 사용한 값은 각 폴드 학습 측의 개발 점수다. [보류 스페클 기록](../fvc2004-repair-crosscheck-validation/README.md)')
    paragraph('전경 16×16 블록을 원본 밝기로 세 구간에 나눴다. 원본과 스페클의 같은 위치에서 국소 대비(P90−P10 × 방향 일관성)를 비교하고 촬영본 쌍 양끝의 평균 상대 손실을 계산했다. 질감·특징점 점수는 배포 교차 확인 규칙이 선택한 특징 벡터에서 재구성했고, 원본과 세 스페클 시드의 정수 결합 점수를 실제 KISA_Compare와 대조했다(4×780쌍, 차이 0건). 원본 정보는 이 진단의 기준으로만 사용했다. [블록 구간별 측정](contrast-images.csv) · [쌍별 전후 분기 점수](speckle-branches.csv.gz)')
    paragraph('학습 측에서 밝기 구간·분기·오류 방향을 선택했다. 10개 폴드 중 9개에 학습 기준을 충족한 조합이 있었고, 이 중 3개만 두 보류 개발 시드에서 함께 재현됐다. 사전 기준 6개에 3개 부족했다. 예를 들어 102·104 보류 폴드의 어두운 영역·본인 질감 점수에서 상관계수는 13217의 +0.089에서 13219의 −0.408로 바뀌었다. B의 대비 보정은 적용 단계에 진입하지 않아 조건별 보정 EER은 미측정이다. [학습 및 보류 상관계수](speckle-tests.csv) · [폴드별 중단 근거](speckle-gate.csv)')
    paragraph('## 마지막으로 검증된 배포 성능')
    table(['모집단','DB','원본 EER','양측 노이즈 EER','고정점 FA / FR'],[(r['split'],r['db'],f"{float(r['clean']):.4f}%",f"{float(r['noise']):.4f}%",r['fa']+' / '+r['fr']) for r in summary])
    paragraph('표는 같은 배포 해시의 기존 검증 기록에서 재사용했다. 보류 5-ID·배포 계수의 세 DB 평균은 원본 0.7738%, 양측 노이즈 2.1863%다. 목표선 0.5%와 1.5%까지 각각 0.2738%p와 0.6863%p 부족하다. 개발 후보가 탈락해 이번 실행에서 보류 ID나 최종 시드의 영상을 채점하지 않았다. 배포 계수에는 과거 평가 ID가 포함됐으며 공통 백본은 원본 240장으로 학습했다. 결과 해석 범위는 이 세 DB다. [DB별 재사용 출처](last-verified.csv)')
    paragraph('## 시간·호환성과 재현')
    paragraph(f"개발 TIFF {len(times)}개 고유 입력에서 추가 특징 측정 중앙/P95는 {median(times):.2f}/{times[ceil(.95*len(times))-1]:.2f}ms였다(디코딩·해시 확인·골격 및 단일 입력 품질 특징 포함, MCC 원통 생성 별도). 선택된 원통의 국소 비교 중앙/P95는 {float(timings[1]['local_match_median_us']):.2f}/{float(timings[1]['local_match_p95_us']):.2f}µs였다. 이 값은 오프라인 계측이며 최종 DLL 종단 시간은 미측정이다. 배포본의 FVC2004 템플릿은 2,064 또는 4,120바이트이며 직전 구 형식도 읽는다. 구 DLL은 이 배포본의 새 FVC2004 템플릿을 읽을 수 없다. 이번 실험에서 새 인식 DLL이나 템플릿 형식은 만들지 않았다. [추가 특징 추출 시간](point-extraction.csv) · [국소 비교 시간](timing-a.csv) · [기존 배포본 호환성 검증](../fvc2004-repair-crosscheck-validation/compatibility.csv)")
    paragraph('원본과 13217의 σ=5에서 배포 DLL을 TIFF부터 직접 실행해 80개 템플릿 및 1,560쌍의 점수 일치를 확인했다. 나머지 개발 기준 점수·템플릿과 직전 MCC의 폴드별 보정 계수는 기존 기록을 재사용했다. A의 점·대응·선택·MCC와 B의 영상대비·분기 분석은 이번에 계산했다. 학습용 스페클 40장은 배포본으로 직접 추출했다. 세 손가락의 배포 원본에서 폴드별 운영점을 다시 정했다. 셀 내 10폴드를 합산하면 본인 560쌍·타인 640쌍이고 같은 본인 쌍은 네 번 관측된다. [대표 셀 직접 대조](baseline-direct.csv) · [운영 임계값](thresholds.csv) · [DLL·런타임·모델·계수 SHA-256](assets.csv)')
    paragraph('압축 파일을 다시 읽어 행 수·압축 전후 SHA-256을 검증하고, 촬영본 쌍별 점수에서 520개 폴드 셀과 52개 합산 셀의 지표를 재구성했다. [A 압축 파일 검증](archives-a.csv) · [B 압축 파일 검증](archives-b.csv) · [개발 입력 해시](development-inputs.csv) · [재현 자산](reproduction.csv)')
    paragraph('사용 중인 [배포 DLL](../../dist/IndustryAlgorithm.dll)과 [런타임](../../dist/onnxruntime.dll)은 기존 경로에 있다. 별도 빌드 폴더의 measure.dll은 오프라인 측정 도구다. 저장소 루트의 Windows 명령 프롬프트에서 다음 명령으로 재현한다.')
    paragraph('~~~bat\nlog\\fvc2004-point-repeatability\\reproduce.cmd\n~~~')
    (OUT/'README.md').write_text('\n'.join(lines),encoding='utf-8')
    print('Audited archives and 572 metric rows; both arms stopped in development.',flush=True)

if __name__=='__main__':main()
