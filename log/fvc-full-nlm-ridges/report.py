"""Verify full-population artifacts and generate the official comparison tables."""
from collections import defaultdict
from statistics import mean
from common import *
from finalize import load,selected
from evaluate import summary,audit_gz

LABEL={'clean':'원본','g5':'가우시안 σ=5','g20':'가우시안 σ=20','g40':'가우시안 σ=40',
       'impulse':'흑백 점','mixed':'혼합','speckle':'스페클'}

def table(header,rows):
    return '\n'.join('| '+' | '.join(map(str,row))+' |' for row in (header,['---']*len(header),*rows))

def group(cells,arm):
    result={}
    for db in DB:
        rows=[r for r in cells if r['db']==db and r['arm']==arm]
        assert len(rows)==31 and {(r['mode'],int(r['seed'])) for r in rows}==set(scenarios(TEST))
        for r in rows:assert int(r['genuine'])==280 and int(r['impostor'])==2880
        result[db]=summary(rows,arm)
    result['macro']={k:(sum if k in ('fa','fr') else mean)(s[k] for s in result.values()) for k in result[DB[0]]}
    return result

def official(arm):
    records=read(DEPLOY/'cells.csv')
    assert len(records)==93
    by_key={(r['db'],r['mode'],int(r['seed'])):r for r in records}
    # Independently reconstruct the installed official cells from verified full pair archives.
    for db in DB:
        for (mode,seed),scores in original_scores(db).items():
            saved=by_key[db,mode,seed]
            metrics=counts([(i,j,v,CUT[db]) for (i,j),v in scores.items()])
            assert all(abs(float(saved[k])-v)<1e-10 for k,v in metrics.items())
    if arm:return read(OUT/'official-cells.csv')
    results=[]
    for r in records:
        results.append(dict(**r,arm='dist',direction='clean' if r['mode']=='clean' else 'both',
                            provenance='verified archived installed full-10 KISA scores'))
    save_rows('official-cells.csv',results)
    return results

def main():
    baseline()
    arm=selected()
    cells=official(arm)
    ref=group(cells,'dist')
    selected_name='trial' if arm else 'dist'
    current=group(cells,selected_name)
    a=load('A-decision.json');b=load('B-diagnostic.json')
    assert sha(BINARY)==load('build-A.json')['dll']==a['dll']
    assert sha(BINARY.with_name('onnxruntime.dll'))==LOCK['runtime']
    assert sha(OUT/'protocol.json')==a['protocol']==b['protocol']==load('build-off.json')['protocol']
    parity=read(OUT/'off-parity.csv')
    assert len(parity)==6 and all(int(r['pairs'])==3160 and r['dist']==r['off']==LOCK['dll'] and
            int(r['score_differences'])==int(r['template_differences'])==0 for r in parity)
    reg=read(OUT/'A-regression.csv')
    assert len(reg)==62 and sum(int(r['all_pairs']) for r in reg)==195920
    regdiff=sum(int(r['score_differences']) for r in reg)
    assert regdiff==0
    scores=read(OUT/'A-dev-cells.csv')
    assert len(scores)==34 and all(r['split']=='all-10' for r in scores)
    assert summary(scores,'trial')==a['trial'] and summary(scores,'dist')==a['base']
    masks=read(OUT/'A-masks.csv')
    assert len(masks)==1040 and all(r['release_blocks']==r['candidate_blocks'] and
                int(r['inactive_pixel_differences'])==int(r['mask_pixel_differences'])==0 for r in masks)
    for file in ('A-dev-archive.csv','B-clean-archive.csv')+(('official-archive.csv',) if arm else ()):
        for r in read(OUT/file):
            actual=audit_gz(OUT/r['path'],int(r['rows']))
            assert all(str(v)==r[k] for k,v in actual.items())
    official_rows=[]; display=[]
    for db in [*DB,'macro']:
        before,after=ref[db],current[db]
        row={'db':db,'population':'all-10','selection':arm or 'retain_dist'}
        values=[]
        for k in ('clean','noise'):
            delta=after[k]-before[k]
            row.update({k+'_dist':before[k],k+'_result':after[k],k+'_delta_pp':delta})
            values.extend([f'{before[k]:.4f} → {after[k]:.4f}',f'{delta:+.4f}'])
        row.update(fa=after['fa'],fr=after['fr'])
        official_rows.append(row);display.append([db,*values])
    save_rows('official-summary.csv',official_rows)
    name='최종 후보' if arm else '유지 배포본'
    out=['# 전체 10-ID 지문 인식 DLL 평가',table(['DB','원본 EER (%) · dist → '+name,'Δ (%p)',
          '양측 노이즈 EER (%) · dist → '+name,'Δ (%p)'],display)]
    text=('후보 '+arm+'를 고정하고 93셀에서 직접 채점했다.' if arm else
          '개발을 통과한 후보가 없어 현 배포본을 유지했다. 오른쪽 값은 배포본의 기존 전체 점수를 다시 집계한 값이다.')
    out.append(text+' 각 DB의 101–110번 손가락과 촬영본 8장을 모두 포함한다. 셀마다 본인 280쌍과 타인 2,880쌍이다. '
               '원본 240장은 개발과 전체 평가에 모두 사용됐다. 노이즈 시드는 개발과 최종 평가에서 분리했다. '
               '결과의 적용 범위는 이 세 DB다.')
    out+=['## 공식 노이즈 조건과 고정 운영점']
    conditions=[];drows=[]
    for db in DB:
        line=[db]
        for m in NOISE:
            def mode_mean(k):
                return mean(float(r['eer_pct']) for r in cells if r['db']==db and r['arm']==k and r['mode']==m)
            old,new=mode_mean('dist'),mode_mean(selected_name)
            conditions.append(dict(db=db,mode=m,dist_eer_pct=old,result_eer_pct=new,delta_pp=new-old))
            line.append(f'{new:.4f}')
        line.extend([f'{CUT[db]/1000:.3f}',current[db]['fa'],current[db]['fr']]);drows.append(line)
    save_rows('official-conditions.csv',conditions)
    out.append(table(['DB',*[LABEL[m]+' (%)' for m in NOISE],'운영점','오수락','오거부'],drows))
    out.append('노이즈는 시드 5개 → 조건 6개 → DB 3개 순서로 동일 가중 평균했다. 오류 건수는 원본 1셀과 양측 노이즈 30셀의 합이다.')
    out.append('## 목표')
    targets=[('세 DB 원본',current['macro']['clean'],.5),('세 DB 양측 노이즈',current['macro']['noise'],1.5),
             ('FVC2004 원본',current[DB[2]]['clean'],1.)]
    out.append(table(['지표','측정 (%)','목표 (%)','판정','목표선까지 (%p)'],[
        [k,f'{value:.4f}',f'<{target:.1f}','달성' if value<target else '미달',f'{max(0.,value-target):.4f}']
        for k,value,target in targets]))
    out.append('## A · FVC2002 블록 단위 NL-means')
    out.append('배포 경로의 3×3 중값 처리, 영상·16×16 블록 적용 조건, 센서 보정과 정합 가중치를 고정했다. '
               '쓰기가 허용된 픽셀에서 방향성 필터의 이웃 평균을 3×3 패치와 7×7 탐색창, 고정 강도 12의 NL-means로 바꿨다. '
               '개발 시드 13217·13219에서 두 DLL을 같은 10-ID 전체로 직접 채점했다. 배포본의 공식 5시드에서 양측 σ=40 EER은 7.3418%, 혼합은 4.2902%였다. '
               '양측 σ=40의 기존 공식 5시드 점수는 원본보다 타인 중앙값 +57점, 본인 중앙값 −40점이었다. '
               '개발 영상 1,040건에서 영상 적용 판정과 블록 쓰기 마스크를 대조했고, 마스크 차이와 비활성 영역 픽셀 차이는 모두 0건이었다.')
    dev_table=[]
    for mode,direction in [('clean','clean'),*[(m,'both') for m in NOISE],('g40','enroll_only'),('g40','probe_only')]:
        vals=[]
        for side in ('dist','trial'):
            rs=[r for r in scores if (r['arm'],r['mode'],r['direction'])==(side,mode,direction)]
            vals.append(mean(float(r['eer_pct']) for r in rs))
        dev_table.append([LABEL[mode],{'both':'양측','clean':'양측 원본','enroll_only':'등록만','probe_only':'인증만'}[direction],
                          f'{vals[0]:.4f}',f'{vals[1]:.4f}',f'{vals[1]-vals[0]:+.4f}'])
    out.append(table(['조건','방향','dist EER (%)','A EER (%)','Δ (%p)'],dev_table))
    changes=[]
    for mode in NOISE:
        rows=[r for r in scores if r['mode']==mode and r['arm']=='trial' and r['direction']=='both']
        changes.append([LABEL[mode],*[sum(int(r[k]) for r in rows) for k in ('new_fa','recovered_fa','new_fr','recovered_fr')]])
    out.append(table(['개발 양측 조건','신규 오수락','회복 오수락','신규 오거부','회복 오거부'],changes))
    gates=read(OUT/'A-gates.csv')
    out.append(table(['승격 항목','dist','A','Δ (%p 또는 건)','판정'],[[r['metric'],f"{float(r['dist']):.4f}",
              f"{float(r['trial']):.4f}",f"{float(r['delta']):+.4f}",'통과' if r['passed']=='1' else '탈락'] for r in gates]))
    out.append(f'FVC2000과 FVC2004의 전체 62셀에서 A와 배포본을 직접 비교했다. 195,920쌍 중 점수 차이는 {regdiff}건이다.')
    out.append('## B · FVC2004 원본의 국소 융선 이동')
    out.append(f"전체 원본 {b['original_pairs']:,}쌍을 배포 DLL로 다시 채점했다. 양방향 공통 전경 조건을 충족한 쌍은 {b['supported']:,}개였다. "
        f"낮은 본인 점수 주변 ±5점 안의 타인 쌍과 비교할 수 있었던 본인 쌍은 {b['matched_genuine']}개였다. "
        f"이동 허용 전후의 평균 NCC 증가는 본인 {b['genuine_gain']:.5f}, 같은 점수대의 타인 {b['impostor_gain']:.5f}였다. "
        f"이웃 이동의 일관성까지 반영한 근거가 본인 쪽에서 클 확률은 {100*b['superiority']:.2f}%였다. 사전 기준은 60%다.")
    out.append('운영점 0.855에서 전체 오수락 27건 중 102–106이 18건, 전체 오거부 12건 중 107번이 7건이었다.')
    if not b['evidence_pass']:
        out.append('국소 정합의 사전 구분력 기준을 충족하지 못해 B 점수 보정과 제품 DLL 빌드를 종료했다. '
                   '진단용 기술자는 영상당 9,216바이트였다. 진단 코드의 추출·비교 중앙값은 각각 '
                   f"{b['descriptor_ms_median']:.2f} ms와 {b['compare_ms_median']:.2f} ms, 95백분위는 "
                   f"{b['descriptor_ms_p95']:.2f} ms와 {b['compare_ms_p95']:.2f} ms였다. 새 등록 템플릿은 생성하지 않았다.")
    out.append('## 검증 파일과 재현')
    out.append('배포 DLL과 모델·보정 계수·런타임의 실제 경로와 SHA-256은 [assets.csv](assets.csv)에 있다. '
               '동결 소스에서 실험을 끄고 재빌드한 DLL은 배포본과 해시가 일치했다. 세 DB의 원본과 양측 σ=40에서 '
               '직접 대조한 18,960쌍 모두 같은 점수였다. [배포 소스 동결 기록](../fvc2004-reflection-typicality/frozen.json) · '
               '[사전 실험 규칙](protocol.json) · [빌드 옵션](build-A.json) · [쌍별 동일성](off-parity.csv)')
    out.append('공식 배포 지표는 [기존 배포 검증 CSV](../fvc2004-reflection-deployment/cells.csv)와 '
               '[DB별 촬영본 쌍 점수의 해시 목록](../fvc2004-reflection-typicality/final-archives.csv)에서 대조했다. '
               '각 압축 점수에서 31셀 × 3개 DB의 EER과 오류 건수를 재계산했다. '
               '이번 실험의 개발 셀과 회귀 셀에서는 KISA_Compare를 직접 호출했다. '
               '입력·DLL·템플릿 해시가 일치한 기존 추출 결과는 재사용했다. '
               '[배포본 템플릿 출처](A-dev-templates-dist.csv) · [A 템플릿 출처](A-dev-templates-A.csv)')
    out.append(f"실험 A DLL 해시는 `{a['dll']}`다. 실제 경로는 `{BINARY}`, 런타임은 `{BINARY.with_name('onnxruntime.dll')}`이다.")
    if arm:out.append('최종 DLL·런타임·고정 설정은 [frozen.json](frozen.json)에 기록했다.')
    out.append('전체 지표와 셀별 EER 임계값·FAR·FRR·실패 수는 [공식 셀](official-cells.csv)에 있다. '
               '개발은 [A 셀](A-dev-cells.csv), [A 판정 변화](A-dev-changes.csv.gz), [A 점수 변화](A-dev-score-changes.csv.gz), '
               '[A 마스크](A-masks.csv), [다른 DB 회귀](A-regression.csv), [B 원본 전체 쌍](B-clean-pairs.csv.gz), '
               '[B 점수대 매칭](B-matched.csv)에 기록했다. 각 압축 파일은 압축 및 해제 SHA-256과 행 수를 다시 확인했다.')
    out.append('저장소 루트의 Windows 명령 프롬프트에서 실행한다. 기존 manifest와 동결 소스, 저장소에 설치된 도구를 사용한다. '
               '두 번째 명령은 보관된 점수, 해시, 행 수와 공식 집계를 다시 확인한다.')
    out.append('```cmd\nlog\\fvc-full-nlm-ridges\\reproduce.cmd\nlog\\fvc-full-nlm-ridges\\reproduce.cmd verify\n```')
    (OUT/'README.md').write_text('\n\n'.join(out)+'\n',encoding='utf-8')
    print('Official report verified.',flush=True)

if __name__=='__main__':main()
