"""Reopen the pair archives, verify the oracle and publish the frozen-candidate report."""
import csv
import gzip
import hashlib
import struct
from collections import Counter, defaultdict
from statistics import mean
from dist_screen import audit_gz, counts
from goal_banks import DB, NOISE, TEST, read, save, sha
from repair_crosscheck_build import CODE, DLL, DIST, HEADER, MODEL, OUT, PREV, REPAIR, ROOT, WORK
from repair_crosscheck_validate import SENSOR, verify_final

def audit():
    digest={(r['db'],r['mode'],r['seed']):r['score_sha256'] for r in read(OUT/'independent-scores.csv')}
    cells={tuple(r[k] for k in ('db','split','arm','mode','seed','direction')):r for r in read(OUT/'cells.csv')}
    audit_rows=[];changed=OUT/'changed-pairs.csv.gz';changed_count=0
    with gzip.open(changed,'wt',newline='') as out:
        writer=None
        for rec in read(OUT/'archives.csv'):
            p=OUT/rec['path'];assert rec=={k:str(v) for k,v in audit_gz(p,int(rec['rows'])).items()}
            db=p.name.split('-')[0];groups=defaultdict(list);hashes=defaultdict(hashlib.sha256)
            with gzip.open(p,'rt',newline='') as f:
                reader=csv.DictReader(f)
                if writer is None:
                    writer=csv.DictWriter(out,['db','error_change',*reader.fieldnames]);writer.writeheader()
                for r in reader:
                    i=(int(r['finger_a'])-101)*8+int(r['shot_a'])-1;j=(int(r['finger_b'])-101)*8+int(r['shot_b'])-1
                    assert i<j
                    held=i//8%2==0 and j//8%2==0
                    a,b,cut=[int(r[k]) for k in ('dist','candidate','fixed')]
                    old,new=a>=cut,b>=cut
                    assert int(old)==int(r['dist_accept']) and int(new)==int(r['candidate_accept']) and int(held)==int(r['held'])
                    k=r['mode'],r['seed'],r['direction']
                    if k[2]=='both':
                        hashes[k[:2]].update(struct.pack('<BBHH',i,j,a,b))
                        groups['all-10',*k].append((i,j,a,b,cut))
                    if held:groups['held-5',*k].append((i,j,a,b,cut))
                    if old!=new:
                        ge=i//8==j//8;label=('recovered_' if new==ge else 'new_')+('fr' if ge else 'fa')
                        writer.writerow(dict(db=db,error_change=label,**r));changed_count+=1
            for (m,s),h in hashes.items():
                assert h.hexdigest()==digest.pop((db,m,s))
                audit_rows.append(dict(db=db,mode=m,seed=s,unique_pairs=3160,held_pairs=780,
                    score_differences_from_independent_oracle=0,direct_score_sha256=h.hexdigest()))
            for key,rows in groups.items():
                split,m,s,d=key
                assert len(rows)==len({(i,j) for i,j,*_ in rows})==(780 if split=='held-5' else 3160)
                for arm,col in [('dist',2),('candidate',3)]:
                    cell=cells.pop((db,split,arm,m,s,d))
                    for k,v in counts([(p[0],p[1],p[col],p[4]) for p in rows]).items():
                        assert abs(v-float(cell[k]))<1e-9
    assert not digest and not cells and len(audit_rows)==93
    save(OUT/'score-audit.csv',audit_rows)
    save(OUT/'changed-archive.csv',[audit_gz(changed,changed_count)])

def main():
    lock=verify_final();audit()
    assets=[DLL,DIST,REPAIR,*(p.with_name('onnxruntime.dll') for p in (DLL,DIST,REPAIR)),HEADER,MODEL,
            PREV/'protocol.json',PREV/'score.py',OUT/'protocol.json',OUT/'frozen-api.cpp',OUT/'frozen.json',
            ROOT/'log/fvc-dist-study/build-sources.zip',ROOT/'tools/fvc/tiff_image.cpp',
            *sorted((WORK/'source/include').rglob('*.h')),*sorted((WORK/'source/src').rglob('*.in')),
            *sorted(CODE.glob('repair_crosscheck*.*'))]
    save(OUT/'assets.csv',[dict(path=str(p.relative_to(ROOT)),size=p.stat().st_size,sha256=sha(p)) for p in assets])
    sums={(r['split'],r['arm'],r['db']):r for r in read(OUT/'summary.csv')}
    dev={r['arm']:r for r in read(PREV/'summary.csv')}
    cond={(r['split'],r['arm'],r['db'],r['mode']):r for r in read(OUT/'conditions.csv')}
    fair={(r['arm'],r['db']):r for r in read(OUT/'held-excluded-summary.csv')}
    timings=read(OUT/'benchmark.csv');cells=read(OUT/'cells.csv');flags=read(OUT/'errors.csv')
    add=[];line=add.append
    def link_table(headers,rows):
        line('| '+' | '.join(headers)+' |');line('| '+' | '.join('---' for _ in headers)+' |')
        for row in rows:line('| '+' | '.join(map(str,row))+' |')
        line('')
    def original_noise(r):return ' / '.join(f"{float(r[k]):.4f}%" for k in ('clean','noise'))
    def errors(r):return f"{r['fa']} / {r['fr']}"
    line('# FVC2004 복원 점수 교차 확인 검증\n')
    held=sums['held-5','candidate','macro'];old=sums['held-5','dist','macro']
    line(f"보류 5-ID에서 세 DB 평균 원본·양측 노이즈 EER은 배포본 {original_noise(old)}, 후보 {original_noise(held)}였다. 고정 운영점의 오수락·오거부 합계는 각각 {errors(old)}건에서 {errors(held)}건으로 바뀌었다.\n")
    line(f"후보의 원본 목표선 0.5%와 차이는 {float(held['clean'])-.5:+.4f}%p, 노이즈 목표선 1.5%와 차이는 {float(held['noise'])-1.5:+.4f}%p다. 두 목표 모두 미달이다. 배포 작업은 수행하지 않았다.\n")
    for split,title in [('held-5','보류 5-ID · 배포 계수'),('all-10','전체 10-ID · 배포 계수')]:
        line('## '+title+'\n')
        link_table(['DB','배포 원본 / 노이즈','후보 원본 / 노이즈','배포 오수락 / 오거부','후보 오수락 / 오거부'],
            [(db,original_noise(sums[split,'dist',db]),original_noise(sums[split,'candidate',db]),
            errors(sums[split,'dist',db]),errors(sums[split,'candidate',db])) for db in (*DB,'macro')])
    line('## FVC2004 조건별 결과\n')
    link_table(['보류 조건','배포 EER','후보 EER','차이 %p','배포 오수락 / 오거부','후보 오수락 / 오거부'],
        [(m,f"{float((a:=cond['held-5','dist',SENSOR,m])['eer_pct']):.4f}%",f"{float((b:=cond['held-5','candidate',SENSOR,m])['eer_pct']):.4f}%",
          f"{float(b['eer_pct'])-float(a['eer_pct']):+.4f}",errors(a),errors(b)) for m in ('clean',*NOISE)])
    seeds=[]
    for s in TEST:
        both=[]
        for arm in ('dist','candidate'):
            selected=[float(r['eer_pct']) for r in cells if (r['split'],r['db'],r['direction'],r['arm'],r['seed'])==('held-5',SENSOR,'both',arm,str(s))]
            assert len(selected)==6
            both.append(mean(selected))
        seeds.append(dict(db=SENSOR,split='held-5',seed=s,dist=both[0],candidate=both[1],delta_pp=both[1]-both[0]))
    save(OUT/'held-noise-seeds.csv',seeds)
    epsilon=1e-10
    line('고정한 다섯 시드에서 FVC2004 양측 노이즈 EER이 낮아진 시드는 '+str(sum(r['delta_pp'] < -epsilon for r in seeds))+'개다. [시드별 차이](held-noise-seeds.csv) · [등록 또는 인증 한쪽 σ=40 포함 셀별 결과](cells.csv) · [판정이 바뀐 촬영본 쌍](changed-pairs.csv.gz)\n')
    line('## 배포 판단\n')
    findings=[]
    for split,title in [('held-5','보류 5-ID'),('all-10','전체 10-ID')]:
        a=sums[split,'dist',SENSOR];b=sums[split,'candidate',SENSOR]
        fa=int(b['fa'])-int(a['fa']);fr=int(b['fr'])-int(a['fr'])
        noise=float(b['noise'])-float(a['noise']);clean=float(b['clean'])-float(a['clean'])
        findings.append(clean<=epsilon and noise < -epsilon and max(fa,fr)<=0)
        line(f"- {title} FVC2004의 후보−배포 차이는 원본 {clean:+.4f}%p, 노이즈 {noise:+.4f}%p, 오수락 {fa:+}건, 오거부 {fr:+}건이다.")
    if all(findings) and max(r['delta_pp'] for r in seeds)<=epsilon:
        line('\n두 모집단의 평균과 고정 운영점에서 성능 승격 근거가 있다. 실배포에는 FVC2004 신규 템플릿을 읽는 모든 시스템의 버전 정합과 재등록·롤백 방안이 필요하다.\n')
    else:
        line('\n현재 배포본 유지를 권한다. 노이즈 EER, 고정 운영점의 두 오류, 시드별 재현성을 함께 검토했을 때 두 모집단에서 일관된 승격 조건을 충족하지 못했다. FVC2004의 새 템플릿은 구 DLL에서 읽을 수 없어 교체 비용도 있다.\n')
    line('## 개발 검증과 고정\n')
    line('FVC2004에서 원 영상과 흑백 점을 복원한 영상의 특징을 함께 저장했다. 양측 복원 점수가 원래 점수보다 낮거나 같으면 복원 점수를 쓴다. 점수가 올라가면 등록만 복원한 점수와 인증만 복원한 점수가 각각 원래 점수를 초과할 때 그 상승을 허용했다. 모든 비교에 같은 규칙을 사용했다.\n')
    link_table(['개발 방식','원본 EER','양측 노이즈 EER','오수락 / 오거부'],
        [(label,f"{float(dev[k]['clean']):.4f}%",f"{float(dev[k]['noise']):.4f}%",errors(dev[k])) for k,label in
         [('dist','배포본'),('repair','복원만 적용'),('crosscheck','교차 확인')]])
    line('개발의 5개 짝수 ID, 시드 13217·13219에서 13셀의 실제 DLL 점수 10,140개가 기존 특징으로 독립 계산한 점수와 일치했다. 두 손가락 보류 10개 폴드에서 운영점은 나머지 세 손가락의 배포 원본 기준이다. 본인 쌍은 4개 폴드에 중복 등장한다. 개발 지표와 최종 지표의 모집단은 서로 다르다. 직전 스크리닝에서 후보를 선택했고 이번에 새 학습이나 임계값 탐색은 수행하지 않았다. [개발 쌍](development-pairs.csv.gz) · [폴드별 결과](development-folds.csv) · [고정 설정](frozen.json)\n')
    line('## 증거 범위와 재현성\n')
    line('단일 DLL이 원본 240장과 manifest의 TIFF로부터 직접 등록·인증 템플릿을 추출했다. 내용 SHA-256이 같은 혼합 입력과 원본은 결과를 재사용했다. 추출기는 촬영 번호에 따라 두 API를 번갈아 호출했고 각 DB·조건에서 지정한 대표 입력의 양 역할 출력도 비교했다. 보류 5-ID의 93셀·72,540쌍은 전체 10-ID 93셀·293,880쌍에 포함된다. 같은 촬영본의 파생본끼리 비교하지 않았다. 셀별 EER을 먼저 계산해 시드, 여섯 조건, DB 순으로 같은 무게를 주었다. 모든 최종 운영 임계값은 짝수 ID의 배포 원본에서 고정한 0.833 / 0.743 / 0.855다. 최종 결과를 후보 선정에 사용하지 않았다.\n')
    direct=read(OUT/'final-extraction.csv');sizes=Counter(int(r['size']) for r in direct if r['db']==SENSOR)
    line(f"최종 입력 {len(direct):,}개 고유 TIFF를 해시로 확인했다. 배포 기준의 특징은 해시가 확인된 기존 파일을 재사용하고 현재 배포 DLL로 직접 채점했다. 배포 특징은 후보 DLL의 원본 특징과 모든 입력에서 바이트가 같았다. 고정된 후보로 직접 채점한 293,880쌍의 배포·후보 점수는 기존 두 추출기의 특징을 이용한 독립 계산과 쌍별로 일치했다. 모든 주 평가 셀의 추출·비교 실패는 0건이다. [입력별 추출 기록](final-extraction.csv) · [점수 해시 대조](score-audit.csv) · [압축 파일 원문 해시와 행 수](archives.csv)\n")
    for db in DB[:2]:
        diff=sum(int(r['score_differences']) for r in flags if (r['db'],r['split'],r['direction'])==(db,'all-10','both'))
        line(f"- {db} 원본·양측 노이즈 97,960쌍에서 배포 대비 점수 차이 {diff}건.")
    line('\n## 보류 ID를 제외한 계수와 회전\n')
    line('배포 계수에는 과거 평가 ID가 포함됐으며 공통 백본 학습에는 원본 240장이 쓰였다. 보류 손가락도 과거 실험에서 평가한 이력이 있다. 아래 보조 결과는 보류 ID를 학습에서 제외한 기존 센서 계수 DLL로 네 점수를 계산한 것이다. 실제 배포 패키지의 주 평가와 별도로 제시한다. 세 DB 밖의 성능을 추정할 수 없다.\n')
    link_table(['보류 제외 계수','배포 원본 / 노이즈','후보 규칙 원본 / 노이즈','배포 오수락 / 오거부','후보 오수락 / 오거부'],
        [(db,original_noise(fair['dist',db]),original_noise(fair['candidate',db]),errors(fair['dist',db]),errors(fair['candidate',db])) for db in (*DB,'macro')])
    rot=read(OUT/'rotation.csv')
    line('회전은 영상 중심, 기존 양선형 보간과 흰색 경계를 사용한 인증 단측 조건이다. 기존 회전 특징의 해시를 확인해 후보 형식으로 조립한 뒤 실제 DLL로 점수를 계산했다. 0°에서 원본과 점수 차이는 0건이었다. [세 DB 회전 결과](rotation.csv) · [보류 제외 계수별 결과](held-excluded-cells.csv)\n')
    link_table(['FVC2004 인증 회전','배포 EER','후보 EER'],[(angle,*[f"{float(next(r['eer_pct'] for r in rot if (r['db'],r['arm'],r['degrees'])==(SENSOR,arm,str(angle)))):.4f}%" for arm in ('dist','candidate')]) for angle in (-15,-10,-5,0,5,10,15)])
    line('## 형식과 처리 비용\n')
    line(f"배포 템플릿은 2,056바이트다. 후보의 FVC2004 템플릿은 고유 TIFF 기준으로 2,064바이트 {sizes[2064]:,}개, 4,120바이트 {sizes[4120]:,}개였다. 다른 두 DB는 2,056바이트다. 새 DLL에서 기존 등록·새 인증과 새 등록·기존 인증은 기존 점수를 반환했다. 원본과 양측 흑백 점의 보류 FVC2004 1,560쌍을 방향별로 검사했다. 구 DLL에서 이 새 템플릿을 읽으면 두 방향 모두 오류 코드 4가 반환됐다. 기존 템플릿만 저장된 서비스에서 점수 개선을 얻으려면 등록과 인증 모두 새 형식이어야 한다. 혼용이나 롤백 시 구 리더가 새 템플릿을 읽지 않도록 배포 순서와 저장 포맷을 관리해야 한다. [호환성](compatibility.csv) · [서로 다른 센서 간 비교](cross-sensor.csv)\n")
    line('FVC2004 개발 원본·흑백 점·σ=40에서 조건마다 같은 40장을 사용했다. DLL을 예열하고 입력 순서마다 호출 순서를 교차했다. 추출시간은 TIFF 읽기와 버퍼 할당을 제외한다. 비교시간은 조건당 780쌍이며 Python 네이티브 호출 오버헤드가 포함된다. [촬영본별 처리시간](benchmark-samples.csv)\n')
    link_table(['조건','작업','단위','배포 중앙 / P95','후보 중앙 / P95'],
        [(m,op,'ms' if op=='extract' else 'µs',*[next(f"{float(r['median']):.2f} / {float(r['p95']):.2f}" for r in timings if (r['mode'],r['operation'],r['arm'])==(m,op,arm)) for arm in ('dist','candidate')]) for m in ('clean','impulse','g40') for op in ('extract','compare')])
    line('## 파일과 Windows 재현 명령\n')
    line(f"- [후보 DLL](../../build/fvc2004-repair-crosscheck-final/IndustryAlgorithm.dll) SHA-256 `{sha(DLL)}`")
    line(f"- [런타임](../../build/fvc2004-repair-crosscheck-final/onnxruntime.dll) SHA-256 `{lock['runtime']}`")
    line(f"- [검증 당시 배포 DLL](../../{DIST.relative_to(ROOT).as_posix()}) SHA-256 `{sha(DIST)}`")
    line('- [빌드 옵션·모델·계수 해시](build.json) · [재현 파일과 SHA-256](assets.csv) · [단일 DLL의 API 소스](frozen-api.cpp) · [실험 프로토콜](protocol.json) · [최종 집계](summary.csv) · [셀별 지표](cells.csv)\n')
    line('저장소 루트의 Windows 명령 프롬프트에서 실행한다. 현재 저장소의 동결 소스, 모델, manifest, 기존 특징 기록 및 MinGW 도구 체인이 필요하다.\n')
    line('~~~bat\ntools\\noisy_kisa\\repair_crosscheck_verify.cmd\n~~~\n')
    (OUT/'README.md').write_text('\n'.join(add),encoding='utf-8')
    print('Verified all archived scores and wrote',OUT/'README.md',flush=True)

if __name__=='__main__':main()
