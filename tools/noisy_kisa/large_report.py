"""Independent score-archive audit and report for the fixed development screen."""
from collections import Counter,defaultdict
import csv
import gzip
import hashlib
import io
import json
from statistics import mean
from zipfile import ZipFile

from development_pair_coverage import FINGERS,rates
from goal_banks import DB,DEV,LIBS,NOISE,OUT as PRIOR,ROOT,read,save,sha
from goal_verify import historical_metric
from large_inputs import OUT,WORK,CFG,PRIMARY,PROTOCOL,evaluations,paths
from large_screen import arm_names

def archive_audit(db):
    folder=OUT/db
    verified=[]
    for r in read(folder/'archives.csv'):
        p=folder/r['path']
        assert sha(p)==r['sha256']
        digest=hashlib.sha256()
        with gzip.open(p,'rb') as fp:
            n=0
            for line in fp:digest.update(line);n+=1
        assert n-1==int(r['rows']) and digest.hexdigest()==r['raw_sha256']
    groups=defaultdict(list)
    with gzip.open(folder/'scores.csv.gz','rt',newline='') as fp:
        for r in csv.DictReader(fp):
            a,b=int(r['hold_a']),int(r['hold_b'])
            assert {int(r['finger_a']),int(r['finger_b'])}<={a,b}<=set(FINGERS)
            i=(int(r['finger_a'])-101)*8+int(r['shot_a'])-1
            j=(int(r['finger_b'])-101)*8+int(r['shot_b'])-1
            assert i<j
            groups[a,b,r['mode'],int(r['seed']),r['orientation']].append((i,j,r))
    assert len(groups)==10*len(evaluations(db))
    reference={(int(r['hold_a']),int(r['hold_b']),r['mode'],int(r['seed']),r['orientation'],r['candidate']):r
               for r in read(folder/'fold-cells.csv')}
    for key,items in groups.items():
        assert len({(i,j) for i,j,_ in items})==len(items)==120
        for name in arm_names(db):
            g=Counter();n=Counter();fa=fr=0
            for i,j,row in items:
                v=int(row[name]);fixed=int(row['fixed_milliscore'])
                if i//8==j//8:g[v]+=1;fr+=v<fixed
                else:n[v]+=1;fa+=v>=fixed
            r=reference[(*key,name)]
            eer,threshold=rates(g,n)
            assert abs(eer-float(r['eer_pct']))<1e-9 and threshold==round(float(r['eer_cutoff'])*1000)
            assert (fa,fr,g.total(),n.total())==tuple(int(r[k]) for k in ('fa','fr','genuine','impostor'))
            verified.append((key,name))
    return dict(db=db,archive_rows=sum(map(len,groups.values())),verified_fold_candidate_cells=len(verified))

def archived_supplement():
    metric=historical_metric()
    digest=sha(LIBS['final'])
    old=read(PRIOR/'final-cells.csv')
    rotations=[r for r in read(PRIOR/'rotation-held.csv') if r['orientation']=='clean_noisy']
    one=[r for r in old if r['arm']=='final' and r['split']=='held-5' and r['mode']=='g40' and r['orientation']!='nn']
    assert len(rotations)==21 and len(one)==30
    with ZipFile(PRIOR/'native-pairs.zip') as z:
        def load(path):
            scores={}
            for row in csv.DictReader(io.StringIO(z.read(path).decode())):
                i,j=[(int(row['finger_'+s])-101)*8+int(row['shot_'+s])-1 for s in ('a','b')]
                if not (i//8%2 or j//8%2):scores[i,j]=int(row['kisa_milliscore'])
            assert len(scores)==780
            return scores
        for r in rotations+one:
            db,m,s,d=r['db'],r['mode'],r['seed'],r['orientation']
            path=f'rotation/{db}/{m}-{d}.csv' if m.startswith('rot') else f'final/{db}/{m}-{s}-{d}.csv'
            scores=load(path)
            if m=='rot0':assert scores==load(f'final/{db}/clean-0-nn.csv')
            st=metric(scores,0,round(1000*float(r['fixed_cutoff'])))
            assert all(abs(float(r[k])-v)<1e-9 for k,v in st.items())
            r.update(source='prior frozen DLL, archived KISA pairs verified',archive_entry=path,
                     dll_sha256=digest)
    save(OUT/'held-rotation-historical.csv',rotations);save(OUT/'held-one-sided-historical.csv',one)
    return rotations

def perf():
    rows=[]
    for db in DB[1:]:
        src=[r for r in read(OUT/'features.csv') if r['db']==db]
        cpp=[json.loads(paths(db,*c).with_suffix('.json').read_text()) for c in evaluations(db)]
        abi=[r for r in read(OUT/'template-compatibility.csv') if r['db']==db]
        rows.append(dict(db=db,base_bytes=2056,extended_bytes=int(abi[0]['proposed_bytes']),
                         auxiliary_extract_us=mean(float(r['extract_us']) for r in src),
                         auxiliary_compare_us=1e6*sum(r['wall_seconds'] for r in cpp)/sum(r['pairs'] for r in cpp),
                         actual_base_compare_us=mean(float(r['legacy_kisa_us']) for r in abi)))
    save(OUT/'performance.csv',rows)
    return rows

def link(path):
    return str(path.relative_to(ROOT)).replace('\\','/')

def report():
    lock=json.loads((OUT/'screen-receipt.json').read_text())
    assert lock['protocol_sha256']==sha(PROTOCOL) and lock['summary_sha256']==sha(OUT/'development-summary.csv')
    rows=read(OUT/'development-summary.csv')
    candidates=[r for r in rows if r['candidate']!='base']
    assert len(candidates)==18 and set(CFG['candidates'])=={r['candidate'] for r in candidates}
    passed=[r for r in candidates if r['eligible']=='True']
    if passed or lock['eligible']:raise RuntimeError('Eligible configuration requires native validation before reporting')
    checks=[archive_audit(db) for db in DB[1:]]
    save(OUT/'archive-audit.csv',checks)
    supplement=[]
    for db in DB[1:]:
        cells=read(OUT/db/'pooled-cells.csv')
        for name in arm_names(db):
            current=[r for r in cells if r['candidate']==name]
            for mode,direction in sorted({(r['mode'],r['orientation']) for r in current}):
                subset=[r for r in current if (r['mode'],r['orientation'])==(mode,direction)]
                supplement.append(dict(db=db,candidate=name,mode=mode,orientation=direction,
                    seeds='|'.join(r['seed'] for r in subset),eer_pct=mean(float(r['eer_pct']) for r in subset),
                    fa=sum(int(r['fa']) for r in subset),fr=sum(int(r['fr']) for r in subset)))
    save(OUT/'development-conditions.csv',supplement)
    rotations=archived_supplement()
    timings=perf()
    for r in read(OUT/'protected.csv'):assert sha(ROOT/r['path'])==r['sha256']
    old=read(OUT/'historical-summary.csv')
    def get(arm,split,db):
        r=next(x for x in old if (x['arm'],x['split'],x['db'])==(arm,split,db))
        return f"{float(r['clean']):.3f}% / {float(r['noise']):.3f}%"
    lines=['# FVC 지문 인식 개발 후보 18개 실험','',
           '승격 기준을 모두 충족한 후보는 **0/18개**다. 이번 실행에서 고정한 신규 DLL은 없다. 마지막으로 전체 검증한 단일 DLL은 보류 손가락에서 원본 **3.110%**, 양측 노이즈 **3.641%**였다. 목표 0.5%·1.5%에 각각 **2.610%p·2.141%p 미달**이다. 기존 기준 후보 추출기와 보류 계수의 노이즈 평균은 3.325%였다.','',
           '## 기준 재현과 평가 모집단','',
           '배포·현재 기준 DLL마다 각 DB의 원본과 양측 σ=40(10501)을 새로 추출·채점했다. 12개 셀, 셀당 3,160쌍, 총 **37,920개 KISA 점수**가 보관본과 일치했다. 이 결과는 기준 재현에만 사용했다. 아래 표는 보관 점수를 원래 쌍과 임계값으로 다시 집계한 값이다. [이번 직접 측정](fresh-baselines.csv) · [아카이브 재집계](historical-cells.csv) · [보호 모델·DLL·런타임·계수 해시](protected.csv)','']
    for title,split,arms in [('최종 보류 5-ID','held-5',('release-held-adapter','current-held-adapter','final')),
                           ('과거 비교용 전체 10-ID','all-10',('release','current','final'))]:
        lines.extend(['### '+title,'','| DB | 배포 기준 | 현재 후보 기준 | 이전 최종 DLL |',
                      '|---|---:|---:|---:|'])
        for db in (*DB,'macro'):
            lines.append('| '+' | '.join([db]+[get(a,split,db) for a in arms])+' |')
        lines.append('')
    lines.extend(['각 칸은 원본 / 양측 노이즈 EER이다. 보류 표의 두 기준은 기존 보류 계수를 적용한 측정이다. 전체 10-ID 표는 원래 패키지 계수를 사용했다. 현재 후보의 전체 10-ID 평균을 원본 **1.031746%**, 노이즈 **2.297095%**로 재현했다. 보류 ID는 과거에도 평가됐고 공통 백본의 과거 학습에는 원본 240장이 사용됐다. 결론은 이 세 DB에 한정한다.','',
                  '## 개발 후보별 판정','',
                  '학습은 각 DB의 짝수 개발 ID 다섯 개 중 세 개, 검증은 남은 두 개로 구성한 10개 폴드에서 수행했다. 학습 노이즈 시드는 13513, 평가 시드는 13217·13219다. 조건별로 본인 140개 고유 쌍을 네 폴드에서 평가하고 타인 640쌍은 한 번씩 평가했다. 원본·양측 노이즈 13개 셀의 오수락 분모는 8,320회, 오거부 분모는 7,280회다. 운영 임계값은 각 폴드의 학습 손가락 원본에서 정한 일반 보정기 임계값이다. 노이즈는 시드와 6조건을 동일 가중 평균했다. 회전은 인증 영상만 ±10° 회전한 별도 개발 평균이다.','',
                  '| DB·설정 | 원본 | 양측 노이즈 | 회전 | 오수락 | 오거부 | 탈락 항목 |','|---|---:|---:|---:|---:|---:|---|'])
    translation={'clean':'원본 EER','noise_13217':'시드 13217 EER','noise_13219':'시드 13219 EER',
                 'fr':'오거부','fa':'오수락','no strict primary improvement':'주지표 개선 없음'}
    for r in rows:
        name=r['candidate'] if r['candidate']!='base' else r['db'][:7]+' 기준'
        reason=', '.join(translation[k] for k in r['reason'].split('|')) if r['candidate']!='base' else '기준'
        lines.append('| '+' | '.join([name]+[f"{float(r[k]):.3f}%" for k in ('clean','noise','rotation')]+[r['fa'],r['fr'],reason])+' |')
    lines.extend(['','FVC2002의 결합 0.10은 오수락을 24→21회로 줄였으나 오거부는 761→797회였다. 108–110은 타인 오수락 4회를 회복했고, 106과 110에서는 각각 본인 오거부가 순 11·16회 늘었다. FVC2004의 분포 ±5는 전체 오수락 438→437회, 오거부 549→561회였다. 104–108 타인 오수락은 순 4회 줄고 102–106은 3회 늘었으며, 106 본인 오거부는 순 24회 늘었다.','',
                  '| FVC2004 개발 비교 | 102–106 오수락 변화 | 104–108 오수락 변화 | 근거 |',
                  '|---|---:|---:|---|','| 이전 대응 8개 및 왕복 조건 | −9 | +37 | [이전 측정](../fvc2004-spatial-support/impostor-changes.csv) |',
                  '| 이번 대응점 분포 ±5 | +3 | −4 | [이번 측정](FVC2004_DB1_B/pair-shifts.csv) |','',
                  'FVC2000은 기준 입력·점수 경로를 유지했다. 이번 개발 원본과 12개 노이즈 셀에서 총 10,140쌍의 템플릿 경로 점수가 기준 KISA와 일치했다. 이전 전경 마스크 후보는 전체 10-ID 원본 0.826→1.057%, 양측 σ=40 0.843→1.535%, 혼합 2.117→2.081%였다. [FVC2000 회귀 확인](fvc2000-regression.csv) · [과거 원표](../../experiments/noisy-kisa/fvc-pair-preprocessing-trial/summary.csv)','',
                  '## 회전과 한쪽 노이즈','',
                  '아래는 이전 최종 DLL의 보류 손가락 점수를 이번에 보관본에서 확인한 결과다. 0° 점수를 원본과 대조해 세 DB 모두 780쌍씩 일치했다. 이번 개발 후보의 한쪽 σ=40과 회전은 조건별 개발 CSV에 별도로 기록했다.','',
                  '| DB | −15° | −10° | −5° | 0° | +5° | +10° | +15° |','|---|---:|---:|---:|---:|---:|---:|---:|'])
    for db in DB:
        lines.append('| '+' | '.join([db]+[f"{float(r['eer_pct']):.3f}%" for r in sorted((r for r in rotations if r['db']==db),key=lambda r:int(r['angle']))])+' |')
    lines.extend(['','[보류 회전](held-rotation-historical.csv) · [보류 한쪽 σ=40](held-one-sided-historical.csv) · [FVC2002 개발 조건·방향](FVC2002_DB2_B/pooled-cells.csv) · [FVC2004 개발 조건·방향](FVC2004_DB1_B/pooled-cells.csv)','',
                  '## 템플릿과 자원','',
                  '실험용 리더로 구형 v3 등록 및 확장 형식의 기본 임베딩을 왕복 검증했다. 한쪽에 필요한 추가 특징이 없을 때의 기본 점수는 기존 DLL의 실제 KISA_Compare와 비교했다. 승격 DLL이 없어 새 DLL의 ABI·처리시간은 실측 대상에서 제외했다. 아래 추출 시간은 추가 특징 추출, 특징 비교 시간은 별도 네이티브 도구의 배치 시간(프로세스 시작·입출력 포함), KISA 시간은 현재 기준 DLL의 비교 호출이다.','',
                  '| DB | 기존 → 제안 바이트 | 추가 추출 ms/장 | 특징 비교 ms/쌍 | 기준 KISA 비교 ms/쌍 |','|---|---:|---:|---:|---:|'])
    for t in timings:
        lines.append(f"| {t['db']} | 2056 → {t['extended_bytes']} | {t['auxiliary_extract_us']/1000:.3f} | {t['auxiliary_compare_us']/1000:.3f} | {t['actual_base_compare_us']/1000:.3f} |")
    index=lines.index('## 회전과 한쪽 노이즈')+2
    detail=['FVC2002 개발에서 시드별 EER을 동일 가중한 값이다. 결합 0.10은 전체 양측 노이즈 EER이 가장 낮았던 탈락 후보이다.','',
            '| 조건 | 기준 | 결합 0.10 |','|---|---:|---:|']
    for m,d,label in [('clean','nn','원본'),('g40','nn','양측 σ=40'),('g40','noisy_clean','등록만 σ=40'),
                      ('g40','clean_noisy','인증만 σ=40'),('mixed','nn','양측 혼합')]:
        v=[next(r['eer_pct'] for r in supplement if (r['db'],r['candidate'],r['mode'],r['orientation'])==
                (DB[1],n,m,d)) for n in ('base','FVC2002_joint_0.1')]
        detail.append(f'| {label} | {v[0]:.3f}% | {v[1]:.3f}% |')
    lines[index:index]=detail+['','[모든 후보의 조건·방향별 평균](development-conditions.csv)','']
    pilot=json.loads((OUT/'pilot.json').read_text())
    storage=sum(p.stat().st_size for p in WORK.rglob('*') if p.is_file())
    lines.extend(['',
        f"FVC2004 시드 13217의 6조건 최초 생성·채점은 {pilot['seconds']:.2f}초였다. 이 묶음의 추가 작업 파일 최고 합계는 {pilot['peak_incremental_scratch_bytes']/2**20:.2f} MiB였다. 당시 전체 특징 38개 작업의 직렬 환산 예상은 {pilot['projected_serial_feature_seconds_38_jobs']:.1f}초·{pilot['projected_scratch_bytes']/2**20:.2f} MiB였다. 실행 후 전용 빌드·특징 작업 폴더 합계는 {storage/2**20:.2f} MiB다. 과거 캐시와 보고서 크기는 이 합계에서 제외했다. [최초 실측](pilot.json) · [단계별 재현 시간](timings.csv) · [템플릿 호환성](template-compatibility.csv) · [성능 측정](performance.csv)",'',
        '## 산출물과 재현','',
        '18개 후보의 새 조정 점수는 개발 분할에서 오프라인으로 측정했다. 보정 계수·기준 분기 점수는 해시가 일치하는 기존 개발 자료를 사용했다. 새 특징은 실제 TIFF에서 추출했다. 전체 압축 점수를 다시 읽어 행 수·해시와 모든 후보·폴드·조건의 EER·임계값·오류 수를 검증했다. 폴드별 CSV에 고정 임계값, 본인·타인 수, 추출·비교 실패 수, FAR·FRR을 기록했다. 신규 DLL 빌드 0개, 최종 후보 0개다. 최종 평가용 93개 셀은 기존 결과 재집계에만 사용했다.','',
        '[사전 설정](protocol.json) · [18개 후보 요약](development-summary.csv) · [독립 재집계](archive-audit.csv) · [소스·실행 파일 해시](reproduction-assets.csv)','',
        '| DB | 폴드별 지표 | 전체 점수(압축 CSV) | 판정 변화 | 지정 촬영본 점수 |','|---|---|---|---|'])
    for db in DB[1:]:
        lines.append(f'| {db} | [지표]({db}/fold-cells.csv) | [점수]({db}/scores.csv.gz) | [변경]({db}/changes.csv.gz) | [촬영본]({db}/focus.csv.gz) |')
    lines.extend(['','기존 배포 DLL은 `dist/IndustryAlgorithm.dll`, 기준 후보는 `build/fvc-noise-candidate/IndustryAlgorithm.dll`, 이전 최종 DLL은 `build/fvc-held-final/IndustryAlgorithm.dll`이다. 각 런타임은 같은 폴더의 `onnxruntime.dll`이다.','',
        '저장소 루트의 Windows 명령 프롬프트에서 실행한다. 저장소의 기존 보류·개발 계수, 템플릿 뱅크, 240장 원본과 manifest 입력, Python 및 MinGW g++가 필요하다. 명령은 연구 도구 빌드, 기준 직접 채점, 18개 개발 실험, 아카이브 검증과 보고서를 재현한다.','',
        '```cmd','python -B tools\\noisy_kisa\\large_study.py','```'])
    sources=list((ROOT/'tools/noisy_kisa').glob('large_*.*'))+[PROTOCOL,WORK/'features.exe',
        ROOT/'src/matching/minutiae_geometry.h',ROOT/'src/feature/skeleton_minutiae.h',ROOT/'tools/noisy_kisa/goal_score.py',
        ROOT/'tools/noisy_kisa/goal_banks.py',ROOT/'tools/noisy_kisa/goal_baseline_spot.py',ROOT/'tools/noisy_kisa/goal_verify.py',
        ROOT/'tools/noisy_kisa/fvc2004_spatial.py',ROOT/'tools/noisy_kisa/development_pair_coverage.py']
    save(OUT/'reproduction-assets.csv',[dict(path=link(p),sha256=sha(p)) for p in sources])
    (OUT/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('Verified',checks,'No eligible new DLL.',flush=True)

if __name__=='__main__':
    report()
