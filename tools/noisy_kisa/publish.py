"""Produce the team's short Markdown report after native and fold evaluations finish."""
import json
import mmap
from hashlib import sha256
from statistics import mean
from pathlib import Path
from analysis import DBS,NOISE,REPORT,ROOT,read,write
from workflow import dll,sha

def embedded_model_hash(library, model):
    with model.open("rb") as source:
        prefix=source.read(1024)
    size=model.stat().st_size
    with library.open("rb") as stream, mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as image:
        offset=image.find(prefix)
        if offset<0 or offset+size>len(image):
            raise ValueError(f"Missing model in {library}")
        with memoryview(image)[offset:offset+size] as data:
            digest=sha256(data).hexdigest()
    if digest!=sha(model):
        raise ValueError(f"Embedded model differs from {model} in {library}")
    return digest

def publish():
    dec=json.loads((REPORT/"decision.json").read_text())
    fixed=json.loads((REPORT/"fixed-selection.json").read_text())
    primary=read(REPORT/"primary-summary.csv");native=read(REPORT/"native-eer.csv")
    ex=read(REPORT/"exhaustive.csv");geo=read(REPORT/"geometry-selection.csv")
    train=read(REPORT/"training-selection.csv");held=read(REPORT/"training-outer-scores.csv")
    def val(row,key):return float(row[key])
    def keyrow(tag,db,seed="mean"):
        return next(r for r in primary if (r["arm"],r["db"],r["seed"])==(tag,db,str(seed)))
    release=keyrow("baseline","macro")
    winner=keyrow(dec["adopted"],"macro")
    population="최종 DLL의 80장 표는 학습에 사용한 촬영본을 포함한다. 보류 촬영본은 회차별 DLL로 따로 평가했다." if dec["adopted"]=="trained" else ""
    text=["# 양측 노이즈 검증 결과","",
          f"80장 평가의 양측 노이즈 평균 EER은 {val(release,'primary_eer_pct'):.2f}%에서 {val(winner,'primary_eer_pct'):.2f}%로, 원본 평균은 {val(release,'clean_eer_pct'):.2f}%에서 {val(winner,'clean_eer_pct'):.2f}%로 바뀌었다. {population}",
          "",
          "교수자의 실제 노이즈 분포가 공개되지 않아 가정한 여섯 조건과 두 평가 시드에 동일 비중을 주었다. 수치는 실패 포함 EER(%)이며 개선 폭은 기준에서 후보를 뺀 %p다. 각 폴더는 서로 다른 촬영의 본인 280쌍, 타인 2,880쌍이다.",
          "",f"최종 판정은 **{ {'baseline':'발표 DLL 유지','fixed':'미세조정 없는 전처리 조합 채택','trained':'보류 촬영 검증을 통과한 미세조정 모델 채택'}[dec['adopted']]}**이다. 배포용 파일 이름은 `IndustryAlgorithm.dll`이다.",
          "","## 기준과 고정 전처리 후보","","| DB | 원본 기준 | 원본 후보 | 양측 노이즈 기준 | 후보 | 개선(%p) | 시드 3301 개선 | 시드 3307 개선 |","|---|---:|---:|---:|---:|---:|---:|---:|"]
    for db in DBS+("macro",):
        a,b=keyrow("baseline",db),keyrow("fixed",db)
        text.append(f"| {db} | {val(a,'clean_eer_pct'):.2f} | {val(b,'clean_eer_pct'):.2f} | {val(a,'primary_eer_pct'):.2f} | {val(b,'primary_eer_pct'):.2f} | {val(b,'gain_pp'):+.2f} | {val(keyrow('fixed',db,3301),'gain_pp'):+.2f} | {val(keyrow('fixed',db,3307),'gain_pp'):+.2f} |")
    text+=["","FVC2004 원본의 중심 보정 단독 DLL은 과거 ONNX 결과를 재현했다. 전체 10개 ID는 4.78% → 4.63%, 확인용 5개 ID는 4.56% → 4.13%였다. FVC2000·2002 원본에서는 320개 역할별 템플릿과 6,320개 쌍의 점수가 기준과 일치했다. [과거 ONNX와 이번 DLL 대조](center-reproduction.csv) · [영향 밖의 두 DB 검증](center-unaffected.csv)"]
    sequence=["baseline","fixed"]
    if dec["adopted"]=="trained":sequence.append("trained")
    text+=["","아래는 두 평가 시드에서 측정한 양측 노이즈 EER(%)이다. 셀 순서는 "+" → ".join({"baseline":"발표본","fixed":"고정 전처리","trained":"8장 학습 최종 DLL"}[tag] for tag in sequence)+"이다.",
           "","| 노이즈 | "+" | ".join(db[:7] for db in DBS)+" |","|---|---:|---:|---:|"]
    for m in NOISE:
        cells=[]
        for db in DBS:
            def er(tag):
                return 100*mean(float(r["eer"]) for r in native if r["arm"]==tag and r["db"]==db and
                                r["enroll_condition"]==m and r["attempt_condition"]==m)
            cells.append(" → ".join(f"{er(tag):.2f}" for tag in sequence))
        text.append("| "+m+" | "+" | ".join(cells)+" |")
    text+=["","## 후보별 계측","","| 후보 | 검증 경로 | 주 EER | 원본 EER | 최악 DB·조건·시드 EER | 실패/예정 쌍 | 추출 ms (등록/비교) | 정합 μs | 바이트 |","|---|---|---:|---:|---:|---|---:|---:|---:|"]
    names={"baseline":"발표본","center":"FVC2004 절반 중심 보정","none":"FVC2002 필터 없음","median":"FVC2002 중앙값 필터","weight":f"가중치 단독 (질감 {fixed['weight_only']:.2f})","fixed":"개발 고정 조합"}
    if any(r["arm"]=="geometry" for r in primary):names["geometry"]="좌표 융합 단독 (기하 0.15)"
    if any(r["arm"]=="trained" for r in primary):
        names["trained-only"]="미세조정 단독 (본 촬영본)"
        names["trained"]="8장 학습 최종 DLL (본 촬영본)"
    for tag,label in names.items():
        r=keyrow(tag,"macro")
        text.append(f"| {label} | KISA DLL | {val(r,'primary_eer_pct'):.2f} | {val(r,'clean_eer_pct'):.2f} | {val(r,'worst_cell_pct'):.2f} | {r['failed_pairs']}/{r['total_pairs']} | {val(r,'enroll_ms'):.1f}/{val(r,'attempt_ms'):.1f} | {val(r,'match_us'):.2f} | {val(r,'template_bytes'):.0f} |")
    text+=["","전처리가 바뀌는 DB는 후보 DLL에서 등록·비교했다. 단일 변경의 영향 밖에 있는 DB는 동일한 추출기/정합기의 기준 계측을 사용했다. 가중치 단독은 양 역할의 발표 DLL 템플릿을 그 후보 DLL의 KISA_Compare에 전달했다. 고정 조합은 세 DB 모두 자체 DLL로 다시 등록·비교했다. 시간은 다른 실험이 함께 실행된 Windows 경과 시간이다. [조건·방향별 실측](native-eer.csv) · [시드별 요약](primary-summary.csv)",
           "","## 좌표 융합과 입력 손상","","| 기하 가중치 | 개발 주 EER | 개발 원본 EER | 기하 유효 비율 |","|---:|---:|---:|---:|"]
    for r in geo:
        text.append(f"| {r['geometry_weight']} | {val(r,'primary_pct'):.2f} | {val(r,'clean_macro_pct'):.2f} | {100*val(r,'coverage'):.1f}% |")
    text+=["","체크포인트에서 복원한 특징점 맵에서 방향과 품질을 읽고, 전경이 겹치는 영역에서 강체변환과 일대일 대응을 계산했다. 유효한 기하 점수가 없는 결합 쌍에는 원래 딥 점수를 적용했다. [고친 오판·새로 만든 오판 및 정합 시간](geometry-scores.csv) · [카메라 입력·전경·이진화·좌표 반복성](input-diagnostics.csv) · [FVC2002 촬영별 오류 사례](fvc2002-error-cases.csv) · [FVC2004 중심 변화와 제한 도달률](center-diagnostics.csv) · [분기별 본인·타인 점수](branch-distributions.csv)",
           "","## 학습한 ID의 새 촬영본","","각 회차의 2장을 학습·시드 선택에서 보류했다. 개발 단계에서 동일한 원본을 공유한 여러 증강 쌍은 별도 독립 표본으로 세지 않았다. 아래 수치는 기존 전처리·22:78에서 네 회차 각각의 DB·조건·두 시드 평균이다. 회차당 각 DB의 본인 쌍은 10개다.","","| 학습 | 회차 1 | 회차 2 | 회차 3 | 회차 4 | 평균 |","|---|---:|---:|---:|---:|---:|"]
    for arm in ("frozen","original","old","independent"):
        folds=[100*mean(val(r,"eer") for r in held if r["arm"]==arm and r["feature_set"]=="baseline" and int(r["fold"])==f and r["condition"]!="clean") for f in range(4)]
        text.append("| "+arm+" | "+" | ".join(f"{x:.2f}" for x in folds+[mean(folds)])+" |")
    text+=["","학습 대조군은 같은 초기 투영층과 스텝 수를 사용했다. 회차별 선택은 그 회차 안쪽 갤러리와 검증 촬영으로 결정했다. 바깥쪽 성적은 그 결과를 적용해 별도 집계했다. [학습 후보 선택](training-selection.csv) · [회차별 독립 선택과 바깥 검증](training-nested.csv) · [DLL 보류 촬영 실측](training-native.csv) · [DLL과 캐시 점수의 EER 차이](training-native-parity.csv) · [배치 역할별 실제 증강 수](training-outer-batches.csv)",
           "","## 유한 증강 목록 전수 비교","","| DB | 후보 | 전체 고유 쌍 | 같은 촬영 파생 쌍 | 서로 다른 촬영 주 EER | 같은 촬영 포함 EER | 순서 교환 시 점수 차이(전체 쌍) |","|---|---|---:|---:|---:|---:|---:|"]
    for db in DBS:
        for tag in dict.fromkeys(r["arm"] for r in ex):
            def subset(k):return next(r for r in ex if r["arm"]==tag and r["db"]==db and r["subset"]==k and r["direction"]=="0")
            allpairs=subset("including-derived");same=subset("same-shot");different=subset("distinct-shot")
            text.append(f"| {db} | {tag} | {int(allpairs['genuine'])+int(allpairs['impostor']):,} | {int(same['genuine']):,} | {100*float(different['eer']):.2f} | {100*float(allpairs['eer']):.2f} | {allpairs['asymmetric']} |")
    text+=["","서로 다른 노이즈 종류·강도·시드가 교차하는 쌍과 원본·기하·명암·반전도 모두 포함했다. 각 DB에 1,280장이며, 같은 촬영 파생 쌍에는 타인 쌍이 없어 해당 부분집합만으로는 EER을 정의할 수 없다. [전수 분류별 결과](exhaustive.csv) · [후보 채택 판정](decision.json) · [재현 및 논문과의 대응](README.md)"]
    if dec["training_arm"]!="frozen":
        actual=read(REPORT/"training-native.csv")
        chosen=[r for r in actual if r["feature_set"]==dec["training_family"] and r["arm"]==dec["training_arm"]]
        control=[r for r in held if r["feature_set"]==dec["training_family"] and r["arm"]=="frozen"]
        text+=["","## 보류 촬영의 미세조정 효과","","표의 각 값은 네 회차와 여섯 양측 노이즈 조건의 평균이다. 대조군은 해당 회차 안쪽에서 고정한 전처리와 가중치를 공유한다.","","| DB | 시드 3301 동결 → 학습 | 시드 3307 동결 → 학습 |","|---|---:|---:|"]
        for db in DBS+("macro",):
            cells=[]
            for seed in ("3301","3307"):
                def get(rr):
                    return 100*mean(float(r["eer"]) for r in rr if r["seed"]==seed and r["condition"] in NOISE and (db=="macro" or r["db"]==db))
                cells.append(f"{get(control):.2f} → {get(chosen):.2f}")
            text.append("| "+db+" | "+" | ".join(cells)+" |")
        if dec["package_held_gain_pp"]:
            gains=dec["package_held_gain_pp"]
            text+=["",f"발표 후보에 넣은 고정 전처리와 22:78 가중치를 네 회차에 똑같이 적용한 대조에서도, 독립 노이즈 미세조정은 동결 모델 대비 두 시드의 보류 촬영 EER을 각각 {gains[0]:.3f}, {gains[1]:.3f}%p 낮췄다. [고정 배포 설정의 보류 촬영별 점수](training-package-held.csv) · [검증 원본 쌍 목록](capture-split-pairs.csv)"]
        nested=read(REPORT/"training-nested.csv")
        text+=["","학습 방법까지 매 회차 안쪽 촬영만으로 고르면 다음과 같다. 양수는 해당 회차 동결 대조군 대비 개선(%p)이다.","","| 회차 | 안쪽 검증이 고른 학습 | 보류 시드 3301 | 보류 시드 3307 |","|---|---|---:|---:|"]
        for fold in range(4):
            result={r["seed"]:r for r in nested if r["feature_set"]==dec["training_family"] and int(r["fold"])==fold}
            text.append(f"| {fold+1} | {result['3301']['inner_choice']} | {float(result['3301']['held_gain_vs_frozen_pp']):+.3f} | {float(result['3307']['held_gain_vs_frozen_pp']):+.3f} |")
    if dec["adopted"]=="trained":
        seen=read(REPORT/"seen-capture-new-noise.csv")
        text+=["","## 이미 본 촬영본의 노이즈 강건성","","손가락당 8장을 모두 사용해 재학습한 뒤 새 픽셀 시드 4409를 한 번 평가했다. 다음은 동일 영상·쌍에서 여섯 노이즈 조건 EER을 평균한 값이다.","","| DB | 발표 DLL | 고정 전처리 | 8장 학습 최종 DLL | 발표 대비 개선(%p) |","|---|---:|---:|---:|---:|"]
        for db in DBS+("macro",):
            values=[100*mean(float(r["eer"]) for r in seen if r["arm"]==tag and (db=="macro" or r["db"]==db)) for tag in ("baseline","fixed","trained")]
            text.append("| "+db+" | "+" | ".join(f"{v:.2f}" for v in values)+f" | {values[0]-values[2]:+.2f} |")
        text+=["","[새 시드 조건별 검증](seen-capture-new-noise.csv) · [채택 판정](decision.json)"]
    timings=read(REPORT/"timing.csv")
    text+=["","## 발표본과 채택 후보의 실행 시간","","동일 PC에서 후보를 하나씩 실행하고 세 DB를 같은 비중으로 평균했다. 각 DB의 혼합 폴더에서 20장을 두 역할로 추출하고 190쌍을 정합했다.","","| DLL | 첫 등록 ms | 준비 후 등록 ms | 준비 후 비교용 추출 ms | 정합 μs | 템플릿 바이트 |","|---|---:|---:|---:|---:|---:|"]
    for tag in dict.fromkeys(("baseline",dec["adopted"])):
        def latency(operation):
            return mean(float(r["mean"]) for r in timings if r["arm"]==tag and r["operation"]==operation)
        size=mean(float(r["mean_template_bytes"]) for r in timings if r["arm"]==tag and r["operation"]=="enroll")
        text.append(f"| {tag} | {latency('cold_enroll'):.1f} | {latency('enroll'):.1f} | {latency('attempt'):.1f} | {latency('compare'):.2f} | {size:.0f} |")
    text+=["","[후보 구현·채택 상태](candidate-status.csv) · [모든 후보의 실행 시간과 p95](timing.csv) · [전수 예상 비용과 완료량](exhaustive-cost.csv) · [해시 및 분모 검증](final-checks.csv)"]
    (REPORT/"RESULTS.md").write_text("\n".join(text)+"\n",encoding="utf8")
    hashes=[]
    pretrained=Path("models/release/deepprint_texminu_512.onnx")
    for tag in names.keys()|({dec["adopted"]}):
        path=dll(tag)
        model=(ROOT/"map.onnx" if tag=="geometry" else ROOT/"training"/f"4-{dec['training_arm']}.onnx" if tag in ("trained","trained-only") else pretrained)
        hashes.append(dict(arm=tag,path=str(path.as_posix()),dll_sha256=sha(path),runtime_sha256=sha(path.parent/"onnxruntime.dll"),
                           embedded_model=model.as_posix(),model_sha256=embedded_model_hash(path,model)))
    write("dll-hashes.csv",sorted(hashes,key=lambda r:r["arm"]))
    development=json.loads((REPORT/"development-selection.json").read_text())
    status=[
        dict(candidate="baseline",implementation="발표 DLL",evaluation="전체 KISA 실측 완료",decision="기준"),
        dict(candidate="center",implementation="격리 DLL",evaluation="변경 DB KISA 실측 완료",decision="고정 조합에 포함" if fixed["fixed"]["center"]=="center" else "개발 탈락"),
        dict(candidate="median",implementation="격리 DLL",evaluation="변경 DB KISA 실측 완료",decision="고정 조합에 포함" if fixed["fixed"]["filter"]=="median" else "개발 탈락"),
        dict(candidate="none",implementation="격리 DLL",evaluation="변경 DB KISA 실측 완료",decision="고정 조합에 포함" if fixed["fixed"]["filter"]=="none" else "개발 탈락"),
        dict(candidate="weight",implementation="격리 DLL",evaluation="재사용 템플릿 KISA 비교 완료",decision="고정 조합은 질감 가중치 "+str(fixed["fixed"]["texture_weight"])),
        dict(candidate="geometry",implementation="체크포인트 맵 헤드 및 C++ 강체 정합",evaluation="개발·확인 연구 경로, v2 KISA DLL 및 호환성 실측" if development["geometry_weight"] else "개발·확인 연구 경로 실측",decision="개발 상보성 기준 미달, DLL 미구현" if development["geometry_weight"]==0 else "개발 개선, 확인 ID의 FVC2002·2004 원본 악화로 조합에서 제외"),
        dict(candidate="finetuning",implementation="마지막 두 투영층 rank-4",evaluation="네 회차 캐시 대조·별도 DLL 보류 촬영 실측",decision="채택" if dec["training_pass"] else "채택 기준 미달"),
        dict(candidate="fixed",implementation="격리 DLL",evaluation="세 DB KISA·전수 실측 완료",decision="채택 기준 통과" if dec["fixed_pass"] else "채택 기준 미달")]
    if dec["adopted"]=="trained":
        status.extend([
            dict(candidate="trained-only",implementation="8장 학습 ONNX와 기존 전처리·22:78",evaluation="세 DB KISA 실측 완료",decision="학습 단독 효과 대조"),
            dict(candidate="trained",implementation="8장 학습 ONNX와 채택된 고정 전처리",evaluation="세 DB KISA·전수·새 시드 실측 완료",decision="채택")])
    write("candidate-status.csv",status)

if __name__=="__main__":publish()
