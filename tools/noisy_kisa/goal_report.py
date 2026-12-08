"""Write the report from measured cells, with a shared development operating point."""
from goal_final import *

def rotation_reference(lock):
    rows=[];changes=[]
    for db in DB:
        fixed=lock['cutoffs'][db]
        coefficients(db,'package',HEADER)
        for arm in ('release','current'):
            base=check_native(arm,db,'clean',0,EVEN,'nn','package',rule(db),arm)
            for d in (-15,-10,-5,0,5,10,15):
                for orient in (orientations('rotation') if d==10 else ('clean_noisy',)):
                    pts=check_native(arm,db,f'rot{d}',0,EVEN,orient,'package',rule(db),arm)
                    if not d:assert base==pts
                    rows.append(row(arm,db,f'rot{d}',0,orient,'dev original package',metrics(pts,EVEN,fixed)))
                    for (i,j,v,t,k),(_,_,old,ot,om) in zip(pts,base):
                        if (old>=fixed)!=(v>=fixed):
                            changes.append(dict(arm=arm,db=db,angle=d,orientation=orient,finger_a=101+i//8,shot_a=1+i%8,
                                finger_b=101+j//8,shot_b=1+j%8,old_score=old,new_score=v,old_texture=ot,new_texture=t,
                                old_minutiae=om,new_minutiae=k,old_accept=int(old>=fixed),new_accept=int(v>=fixed),cutoff=fixed/1000))
    save('rotation-baselines-fixed.csv',rows);save('rotation-baselines-fixed-changes.csv',changes)

def measurements(lines, lock, values):
    final_rows=read(OUT/'final-cells.csv')
    reference='current-held-adapter'
    changes=[]
    for db in DB:
        clean,noise=values('final','held-5',db)
        old_clean,old_noise=values(reference,'held-5',db)
        changes.append(dict(db=db,clean_delta_pp=clean-old_clean,noise_delta_pp=noise-old_noise))
    save('db-changes.csv',changes)
    lines+=['','## 기존 패키지를 그대로 쓴 보류 ID 점수','','기존 배포 계수의 학습에 이 ID가 포함됐다. 목표 판정과 센서별 보류 계수 비교는 앞의 보류 평가 표를 사용한다. 단위는 원본 / 양측 노이즈 EER(%)다.','',
            '| DB | 배포 DLL | 기준 후보 DLL |','|---|---:|---:|']
    for db in (*DB,'macro'):
        line=[db]
        for arm in ('release','current'):
            line.append(' / '.join(f'{v:.3f}' for v in values(arm,'held-5-package-descriptive',db)))
        lines.append('| '+' | '.join(line)+' |')
    summary={r['db']:r for r in read(OUT/'summary.csv') if r['arm']=='final' and r['split']=='held-5'}
    lines+=['','## 최종 DLL의 양측 노이즈 조건별 보류 EER(%)','',
            '| DB | 가우시안 5 | 가우시안 20 | 가우시안 40 | 흑백 점 | 스페클 | 혼합 |',
            '|---|---:|---:|---:|---:|---:|---:|']
    for db in (*DB,'macro'):
        lines.append('| '+db+' | '+' | '.join(f'{float(summary[db][m]):.3f}' for m in NOISE)+' |')
    worse=[r['db'] for r in changes if r['clean_delta_pp']>0 or r['noise_delta_pp']>0]
    lines+=['','## 배포 판단과 운영점','',
            ('기준 후보의 보류 계수와 동일 손가락에서 비교했을 때 다음 DB에서 원본 또는 양측 노이즈 EER이 악화됐다. '+', '.join(worse)+'.'
             if worse else '모든 DB에서 원본과 양측 노이즈가 보류 계수를 적용한 기준 후보의 EER 이하였다.'),
            ('DB 전체 악화 방지 기준에 따라 새 후보의 배포 채택을 보류했다. ' if worse else '')+
            '배포 DLL은 원래 해시로 보존했다. [DB별 변화량](db-changes.csv) · [보호 경로 및 동결 설정 재검증](verified-assets.csv)','',
            '개발 원본에서 고정한 운영 임계값을 최종 원본에 적용한 결과다. 각 DB의 보류 손가락은 서로 다른 본인 촬영본 140쌍, 타인 640쌍이다.','',
            '| DB | 고정 임계값 | 최종 원본 EER 임계값 | 오수락 / 640 | 오거부 / 140 | FAR | FRR |',
            '|---|---:|---:|---:|---:|---:|---:|']
    for r in final_rows:
        if (r['arm'],r['split'],r['mode'])==('final','held-5','clean'):
            lines.append(f"| {r['db']} | {r['fixed_cutoff']} | {r['eer_cutoff']} | {r['fa']} | {r['fr']} | {float(r['far_pct']):.3f}% | {float(r['frr_pct']):.3f}% |")
    lines+=['','양측·단측 노이즈를 구분한 보류 EER(%)이다. 평균은 시드, 조건, DB 순서로 계산했다.','',
            '| DB | 양측 | 등록만 | 인증만 |','|---|---:|---:|---:|']
    directions=[]
    for db in DB:
        result={}
        for orientation in ('nn','noisy_clean','clean_noisy'):
            mm=[]
            for m in NOISE:
                rs=[r for r in final_rows if (r['arm'],r['split'],r['db'],r['mode'],r['orientation'])==('final','held-5',db,m,orientation)]
                assert {int(r['seed']) for r in rs}==set(TEST)
                mm.append(mean(float(r['eer_pct']) for r in rs))
            result[orientation]=mean(mm)
        directions.append(result)
        lines.append('| '+db+' | '+' | '.join(f'{v:.3f}' for v in result.values())+' |')
    lines.append('| 동일 가중 평균 | '+' | '.join(f'{mean(r[k] for r in directions):.3f}' for k in directions[0])+' |')
    pre=read(OUT/'preprocessing-native.csv')
    lines+=['','FVC2004 원본 40장의 전처리 단독 효과다. 두 전경 기준의 경계가 32픽셀 이상 다를 때만 각 변을 최대 32픽셀 확장했다. 동일한 무보정 KISA 비교기와 개발 임계값 0.853을 적용했다.','',
            '| 전처리 | 본인 특징점 평균 | 타인 평균 점수 | 타인 점수 99백분위 | 오수락 / 640 | 오거부 / 140 |',
            '|---|---:|---:|---:|---:|---:|']
    for r in pre:
        if r['db']==DB[2] and r['mode']=='clean':
            lines.append(f"| {r['arm']} | {float(r['genuine_minutiae']):.5f} | {float(r['impostor_score']):.5f} | {r['impostor_p99']} | {r['fa']} | {r['fr']} |")
    lines+=['','[흑백 점·혼합과 FVC2002 강한 노이즈의 본인·타인 점수 및 운영점](preprocessing-native.csv) · [무보정 비교기 빌드 옵션과 해시](uncalibrated-build.csv)']
    rr=[r for r in read(OUT/'rotation-comparison.csv') if r['reference']=='current' and r['orientation']=='clean_noisy' and int(r['angle'])!=0]
    inc=[r for r in rr if float(r['delta_eer_pp'])>1e-9]
    worst=max(rr,key=lambda r:float(r['delta_eer_pp']))
    lines+=['',f"인증만 회전한 18개 보류 DB·각도 조합 중 {len(inc)}개에서 기준 후보보다 EER이 높았다. "+
            (f"가장 큰 악화는 {worst['db']} {int(worst['angle']):+d}°에서 {float(worst['old_eer_pct']):.3f}→{float(worst['new_eer_pct']):.3f}%였다." if inc else ''),
            '[동일 보류 촬영본의 기준 DLL·최종 DLL 회전 대조](rotation-comparison.csv) · [변환 픽셀 해시](rotation-inputs.csv)','',
            '원본 240장, DB별 10개 손가락 × 8회 촬영을 사용했다. 개발은 102·104·106·108·110과 13217·13219, 최종은 101·103·105·107·109와 10501·10513·10529·10531·10559를 사용했다. 학습 노이즈 시드는 13513이다. 가우시안 σ=5·20·40, 검정 2%와 흰색 2%, 곱셈 스페클 표준편차 0.15, 촬영본마다 이 다섯 종류 중 하나를 사용하는 혼합을 동일 가중했다. 같은 촬영본의 파생본끼리 본인 비교한 쌍은 없다. 회전은 양측 노이즈 평균에서 제외했다.',
            '', '보존한 헤더와 모델을 사용해 공용 폴더에 다시 빌드하고 평가하는 Windows 명령 프롬프트 명령이다. archive 인수는 보관 점수로 EER·FAR·FRR을 독립 재계산하고 해시를 확인한다.','',
            '~~~cmd',r'cd /d C:\Users\hajaemin\Desktop\Advanced_OOP',r'tools\noisy_kisa\verify_held_dll.cmd',r'tools\noisy_kisa\verify_held_dll.cmd archive','~~~','',
            'MinGW로 다시 링크할 때 PE 파일 헤더 시각, 내보내기 디렉터리 시각, 체크섬이 달라질 수 있다. 이 세 필드 외 모든 바이트가 동결 파일과 일치하는지 검사한 다음 공용 빌드 산출물의 세 필드를 복원해 동결 SHA-256을 재현한다. [링커 메타데이터 대조](rebuild-pe-metadata.csv) · [재빌드 DLL 실제 점수 대조](rebuild-verification.csv) · [기존 평가 함수로 ZIP 재검산](archive-verification.csv) · [평가 코드 해시](evaluation-source-hashes.csv)']
    evidence=read(OUT/'rotation-noise-evidence.csv')
    lines+=['','FVC2002 개발 세트에서 +10°와 σ=40을 각각 인증에 적용했을 때 두 조건에서 함께 새로 거부된 동일 본인 쌍 수는 '+
            ', '.join(f"{r['seed']} 시드 {r['same_new_fr']}쌍" for r in evidence)+'이었다. [겹친 촬영본](rotation-noise-evidence.csv)']
    if all(int(r['same_new_fr']) for r in evidence):
        lines.append('두 시드에서 겹침이 확인되어 인증 영상에 σ=40 적용 후 +10° 회전한 개발 진단도 수행했다. [결합 조건의 실제 KISA 결과](rotation-noise-development.csv)')
    else:
        lines.append('두 개발 시드에서 반복되는 공통 오류를 기준으로 결합 조건 추가 여부를 결정했다. 회전과 노이즈의 결합은 주 지표에서 제외했다.')
    provenance=read(OUT/'score-provenance.csv')
    lines+=['','## 점수와 입력의 출처','','아래 각 행의 93개 셀에서 KISA_Compare를 실제로 실행했다. 혼합의 촬영본별 TIFF 해시와 그 촬영에 배정된 실제 노이즈 TIFF의 해시가 일치하는지 모두 확인했다.','',
            '| 추출기 | 이번 실험에서 직접 추출 | 동일 DLL·런타임·manifest의 과거 템플릿 | 동일 TIFF의 혼합 템플릿 |',
            '|---|---:|---:|---:|']
    for arm in ('release','current','final'):
        subset=[r['extraction'] for r in provenance if r['arm']==arm and r['orientation']=='nn']
        direct=sum(v=='direct KISA extraction' for v in subset)
        mixed=sum(v.startswith('same-DLL') for v in subset)
        assert len(subset)==93
        lines.append(f'| {arm} | {direct} | {len(subset)-direct-mixed} | {mixed} |')
    spot=read(OUT/'baseline-fresh-verification.csv')
    assert len(spot)==8 and all(int(r['directly_matched_scores'])==3160 for r in spot)
    lines+=['','위 주 채점과 별도로 배포본과 기준 후보 각각에서 세 DB 원본 전부와 FVC2002 양측 σ=40(10501)을 TIFF부터 새로 추출했다. 8개 셀의 템플릿 전체 바이트와 25,280개 KISA 점수가 보관본과 일치했다. 이 점검은 주 평균에 중복 반영하지 않았다. [두 기준 DLL 직접 재측정](baseline-fresh-verification.csv)']
    batches=read(OUT/'rotation-batch-comparison.csv')
    lines+=['','## 회전 학습 배치 대조','',
            '동결한 FVC2002 보정기는 매 배치 본인 4개 중 1개에 회전을 적용했다. 배치 절반에서만 본인 4개 중 2개를 회전하는 배치 구성도 같은 초기화·스텝·총 회전 수로 별도 비교했다. 이 개발 전용 대조는 동결 이후 수행해 최종 후보 선택에 사용하지 않았다. FVC2002의 두 내부 검증 그룹을 동일 가중한 결과다.','',
            '| FVC2002 학습 | 원본 EER | 양측 노이즈 EER | 인증 ±10° EER |','|---|---:|---:|---:|']
    for recipe in ('ordinary','rotation','alternate-batches'):
        rs=[r for r in batches if r['db']==DB[1] and r['recipe']==recipe]
        lines.append('| '+recipe+' | '+' | '.join(f'{mean(float(r[k]) for r in rs):.3f}%' for k in ('clean','noise','rotation'))+' |')
    lines+=['','[세 DB의 배치별 회전 대조](rotation-batch-comparison.csv) · [학습 ID·계수 해시](rotation-batch-training.csv)']

def report():
    lock=json.loads((OUT/'frozen.json').read_text());rotation_reference(lock)
    by={(r['arm'],r['split'],r['db']):r for r in read(OUT/'summary.csv')}
    def values(a,sp,db):
        r=by[a,sp,db];return float(r['clean']),float(r['noise'])
    def fmt(a,sp,db):return ' / '.join(f'{v:.3f}' for v in values(a,sp,db))
    c,n=values('final','held-5','macro');c0,n0=values('current-held-adapter','held-5','macro')
    base10=values('current','all-10','macro')
    deltas=[r for r in read(OUT/'historical-reproduction.csv') if abs(float(r['difference_pp']))>1e-8]
    history=historical_cells()[1]
    def goal(v,target):return '달성' if v<target else f'미달, 목표선과 {v-target:.3f}%p 차이'
    lines=['# FVC 지문 DLL의 보류 손가락 평가','',
        f'고정한 최종 DLL의 보류 ID 원본 EER은 **{c:.3f}%** ({goal(c,.5)}), 양측 노이즈 평균은 **{n:.3f}%** ({goal(n,1.5)})다. '
        f'같은 최종 ID를 보정 학습에서 제외한 기준 후보 대비 변화는 원본 {c-c0:+.3f}%p, 노이즈 {n-n0:+.3f}%p다.','',
        '## 보류 손가락 결과','','각 칸은 원본 / 노이즈 EER(%)이다. 기준 패키지는 각자의 특징 추출 경로와 짝수 ID로 학습한 기존 센서별 보류 계수를 사용했다. FVC2002는 전용 60스텝 보류 DLL을 사용했다. 최종 후보는 세 DB에서 같은 DLL을 사용했다.','',
        '| DB | 배포 추출기 + 보류 계수 | 기준 후보 추출기 + 보류 계수 | 최종 DLL |','|---|---:|---:|---:|']
    for db in (*DB,'macro'):lines.append('| '+' | '.join([db,fmt('release-held-adapter','held-5',db),fmt('current-held-adapter','held-5',db),fmt('final','held-5',db)])+' |')
    lines+=['','## 과거와 동일한 전체 10-ID 비교','','배포·기준 후보는 원래 패키지의 계수로 채점했다. 해당 계수 학습에 같은 손가락이 포함됐다.','',
           '| DB | dist | 기준 후보 | 최종 DLL |','|---|---:|---:|---:|']
    for db in (*DB,'macro'):lines.append('| '+' | '.join([db]+[fmt(a,'all-10',db) for a in ('release','current','final')])+' |')
    lines+=['',f'보관된 배포 셀과 전처리 변경 실측 셀로 재집계한 기존 후보는 원본 {mean(history[d,"clean",0][0] for d in DB):.6f}%, 노이즈 {mean(history[d,m,s][0] for d in DB for m in NOISE for s in TEST):.6f}%다. '
           f'이번에 기준 후보 DLL로 다시 채점한 값은 {base10[0]:.6f}%, {base10[1]:.6f}%다. '
           +(f"첫 차이는 {deltas[0]['arm']} {deltas[0]['db']} {deltas[0]['mode']} 시드 {deltas[0]['seed']}, {float(deltas[0]['difference_pp']):+.6f}%p다." if deltas else '비교한 모든 과거 셀이 1e-8%p 이내에서 일치했다.'),
           '', '## 후보 선택','',
           'FVC2004에서 개발 원본 40장 중 2장의 crop이 확장됐다. ROI 확장은 원본 EER을 회복하지 못했고, 중심 정렬 해제와 두 변경 조합은 원본을 악화시켰다. 흑백 점 복원은 유지했다. FVC2002의 약한 혼합과 좁은 적용 범위도 양측 σ=40·혼합 개발 평균을 악화시켰다. [촬영본별 crop](crop-observations.csv) · [본인 분기 점수와 오수락](preprocessing.csv) · [단독·조합 비교](preprocessing-selection.csv)',
           '', '| DB | 질감 기본 비중 | 품질 변동치 | 보정기 |','|---|---:|---:|---|']
    for db in DB:
        r=lock['fusion'][db];lines.append(f"| {db} | {r['center']:.2f} | {r['shift']:.2f} | {lock['adapter'][db]} |")
    lines+=['','품질은 입력 템플릿의 질감·특징점 분기별 정규화 4차 모멘트 차이다. 두 템플릿의 평균이 개발 중앙값 이상이면 변동치를 더하고, 아래면 빼며 질감 비중은 0~1로 제한한다. 센서는 실제 템플릿 헤더에서 읽는다. '
           '개발 원본과 노이즈 평균 둘 다 기준 이하인 가중치 중 두 EER 합으로 선택했다. 내부 검증 그룹은 {102,108} 및 {104,106,110}이다. 보정 학습의 기준·본인·타인 샘플에서 매번 해당 검증 ID와 전체 최종 ID를 제외했다. '
           '기존 잔차 보정, 배치당 4개 삼중항 중 1개의 본인 촬영본을 회전한 보정, 손가락 내 변동의 주성분 16개 방향을 65% 축소한 보정을 비교했다. 회전 각도는 −10°, −5°, +5°, +10° 중에서 시드 13513으로 배정했다. 회전 유무 외에 초기화 104, 샘플 순서 시드 5123, 학습 스텝을 맞췄다. 두 내부 검증 그룹에서 원본+노이즈 EER 합을 비교했다. 센서 번호는 TIFF 크기에서 정한 KISA iType으로 전달됐다. '
           '[가중치 비교](fusion-development.csv) · [보정기 채택·탈락](calibration-decisions.csv) · [학습 ID와 계수 해시](calibration-sources.csv)',
           '', '공통 ONNX와 과거 ft-ordinary-gate 모델의 SHA-256이 일치한다. 과거에는 이 ONNX의 마지막 두 투영층을 원본 240장 전체로 20스텝 학습했다. 이번에는 ONNX를 동결했고, 최종 ID를 새 전용 보정기 학습·후보 선택·운영 임계값 결정에서 모두 제외했다. 보류 결과는 이 세 DB의 보정기 검증에 한정한다. [과거 학습 기록](../gate-finetune/RESULTS.md) · [ONNX 해시](../gate-finetune/artifacts.csv) · [기존 센서 계수 학습](../fvc-benchmark-adapters/RESULTS.md)','',
           '## 회전과 반복 오류','','회전 중심은 ((너비−1)/2, (높이−1)/2), 보간법은 양선형, 경계 채움은 255였다. 인증만 회전한 보류 ID의 EER(%)은 다음과 같다.','',
           '| DB | −15° | −10° | −5° | 0° | +5° | +10° | +15° |','|---|---:|---:|---:|---:|---:|---:|---:|']
    rotation=read(OUT/'rotation-held.csv')
    for db in DB:
        rr={int(r['angle']):float(r['eer_pct']) for r in rotation if r['db']==db and r['orientation']=='clean_noisy'}
        lines.append('| '+db+' | '+' | '.join(f'{rr[d]:.3f}' for d in sorted(rr))+' |')
    lines+=['','0°의 촬영본별 점수가 원본과 일치했다. EER이 0°보다 높은 각도에서는 회전으로 성능이 악화됐다. +10° 양측 회전·등록만 회전한 결과도 기록했다. [기준 DLL 회전](rotation-baselines-fixed.csv) · [보류 회전·FAR·FRR](rotation-held.csv) · [변경된 판정](rotation-held-changes.csv)','']
    counts=defaultdict(lambda:[0,0,0])
    for r in read(OUT/'target-pairs.csv'):
        if r['reference']!='current-held-adapter' or r['orientation']!='nn' or r['mode'] not in ('g40','mixed'):continue
        a,b=int(r['finger_a']),int(r['finger_b']);x=counts[r['db'],a,b,r['mode']]
        x[0]+=1;x[1]+=bool(int(r['old_accept']))!=(a==b);x[2]+=bool(int(r['new_accept']))!=(a==b)
    target=[dict(db=d,finger_a=a,finger_b=b,mode=m,pairs=v[0],reference_errors=v[1],candidate_errors=v[2]) for (d,a,b,m),v in sorted(counts.items())]
    save('target-summary.csv',target)
    lines+=['| DB | 손가락 | 양측 조건 | 비교 수 | 기준 오류 → 최종 오류 |','|---|---|---|---:|---:|']
    for r in target:lines.append(f"| {r['db']} | {r['finger_a']}–{r['finger_b']} | {r['mode']} | {r['pairs']} | {r['reference_errors']} → {r['candidate_errors']} |")
    lines+=['','교차 분할 쌍은 설정 고정 후 진단에만 사용했다. 이전 FVC2000 전경 마스크 후보는 전체 10-ID 원본 0.826→1.057%, 양측 σ=40 0.843→1.535%를 기록해 재채택하지 않았다. 같은 비교에서 혼합은 2.117→2.081%였다. [과거 원표](../../experiments/noisy-kisa/fvc-pair-preprocessing-trial/summary.csv) · [촬영본별 오류](target-pairs.csv)','',
           '## 재현','','Windows 명령 프롬프트에서 아래 각 명령의 종료 코드 0을 확인한 뒤 진행한다. 기존 manifest, 모델과 저장소 연구 도구가 필요하다.','',
           '~~~cmd',r'cd /d C:\Users\hajaemin\Desktop\Advanced_OOP']
    for cmd in ('goal_banks.py prepare','goal_crop.py','goal_build.py controls','goal_banks.py baseline','goal_development.py',
                'goal_covariance.py','goal_build.py freeze','goal_ablation_native.py','goal_final.py banks','goal_build.py replay','goal_final.py score',
                'goal_baseline_spot.py','goal_rotation_compare.py prepare','goal_rotation_compare.py compare','goal_rotation_noise.py','goal_rotation_batches.py','goal_verify.py','goal_report.py'):
        lines.append('python -B tools\\noisy_kisa\\'+cmd)
    lines+=['~~~','',f"최종 DLL SHA-256은 {lock['sha256']}이다. 공용 빌드 폴더는 build/fvc-held-trial이다. [최종 DLL](../../build/fvc-held-final/IndustryAlgorithm.dll) · [런타임](../../build/fvc-held-final/onnxruntime.dll) · [동결 설정](frozen.json) · [기준 DLL·런타임·모델 해시](baseline-assets.csv)",
           '', '등록·인증은 같은 추출 함수를 사용한다. 역할을 교대로 호출하고 손가락당 한 촬영본의 두 역할 템플릿 일치를 검사했다. 최종 DLL은 원본과 확률 변형 5종의 템플릿을 직접 생성했다. 혼합은 TIFF 해시가 일치하는 같은 DLL의 템플릿을 사용했다. 모든 최종 셀·방향의 점수는 KISA_Compare로 직접 채점했다. '
           '고정 임계값은 전용 보정 없는 기준 추출기의 동일 DB 개발 원본에서 얻었다. 각 셀의 별도 EER 임계값과 구분했다. 원본·노이즈는 3개 DB × (원본 1 + 6조건 × 5시드) = 93셀이다. [셀별 지표](final-cells.csv) · [동일 가중 집계](summary.csv) · [직접 측정·재사용](score-provenance.csv) · [기존 재현값과 차이](historical-reproduction.csv) · [쌍별 점수 ZIP](native-pairs.zip)']
    for arm in ('release','current'):
        first=next((r for r in deltas if r['arm']==arm),None)
        if first:
            lines.append(f"과거 셀과 {arm} 직접 채점의 첫 차이는 {first['db']} {first['mode']} 시드 {first['seed']}에서 {float(first['difference_pp']):+.6f}%p였다.")
    measurements(lines,lock,values)
    (OUT/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')

if __name__=='__main__':report()
