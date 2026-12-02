"""Paired seed summaries for the registered, same-capture noise task."""
import json
import mmap
from hashlib import sha256
from pathlib import Path
from statistics import mean
from id_study import AUX, BASE, DBS, DEV, FINAL, MODEL, NOISE, REPORT, ROOT, STRESS, WORK, clean_guard, dll, read, save, selection, sha

def shared_backbone_digest(model):
    """Hash the ONNX graph and every byte outside the four exported projection parameters."""
    def fields(buf, begin, end):
        pos = begin
        def varint():
            nonlocal pos
            value = 0
            for shift in range(0, 70, 7):
                if pos >= end:raise ValueError("Truncated ONNX")
                byte = buf[pos]
                pos += 1
                value |= (byte & 127) << shift
                if byte < 128:return value
            raise ValueError("Invalid ONNX varint")
        while pos < end:
            key = varint()
            wire = key & 7
            if wire == 0:
                start = pos
                varint()
            elif wire in (1,2,5):
                size = varint() if wire == 2 else {1:8,5:4}[wire]
                start = pos
                pos += size
            else:raise ValueError("Unexpected ONNX wire type")
            if pos > end:raise ValueError("Invalid ONNX field size")
            yield key >> 3, start, pos
    names={f"{branch}.{param}".encode() for branch in ("texture.6","minutia_embedding._4_linear") for param in ("weight","bias")}
    with model.open("rb") as source, mmap.mmap(source.fileno(),0,access=mmap.ACCESS_READ) as data:
        lo,hi=next((a,b) for n,a,b in fields(data,0,len(data)) if n==7)
        ranges=[]
        for n,a,b in fields(data,lo,hi):
            if n!=5:continue
            tensor={k:(x,y) for k,x,y in fields(data,a,b)}
            x,y=tensor[8]
            if data[x:y] in names:ranges.append(tensor[9])
        if len(ranges)!=4:raise ValueError("Unexpected projection layout")
        digest=sha256()
        last=0
        with memoryview(data) as view:
            for x,y in sorted(ranges):
                digest.update(view[last:x])
                last=y
            digest.update(view[last:])
        return digest.hexdigest()

def audit_backbones():
    rows=[]
    for fold in range(5):
        p=ROOT/"training"/f"{fold}-independent.onnx"
        rows.append(dict(fold=fold,checkpoint_sha256=sha(p),frozen_graph_sha256=shared_backbone_digest(p)))
    if len({r["frozen_graph_sha256"] for r in rows})!=1:
        raise ValueError("Fold models differ outside the final projections")
    save("shared-backbone.csv",rows)

def audit_inputs():
    integrity=[]
    training=set()
    training_files=[]
    for db in DBS:
        for view in range(18):
            path=WORK/"features"/db/f"5119-draw{view}.csv"
            rows=read(path)
            if len(rows)!=80 or len({(r["finger"],r["shot"]) for r in rows})!=80:
                raise ValueError(path)
            for row in rows:
                seed=int(row["pixel_seed"])
                if seed in training:raise ValueError("Training pixel seed repeated")
                training.add(seed)
            training_files.append(dict(db=db,view=view,images=len(rows),recipe_sha256=sha(path),
                                       features_sha256=sha(path.with_suffix(".f32"))))
    save("training-inputs.csv",training_files)
    manifests={}
    for seed in (*DEV,AUX,*FINAL):
        path=ROOT/f"manifest-{seed}.csv"
        raw=read(path)
        index={(r["database"],r["condition"],int(r["finger"]),int(r["shot"])):r for r in raw}
        expected=3*(8 if seed in FINAL else 6)*80
        if len(index)!=len(raw) or len(raw)!=expected:raise ValueError(path)
        for (db,mode,finger,shot),r in index.items():
            actual=sha(Path(r["path"]))
            if actual!=r["tiff_sha256"] or int(r["pixel_seed"]) in training:raise ValueError(r["path"])
            if mode=="mixed":
                selected=NOISE[(finger-101+shot-1+seed)%5]
                if actual!=index[db,selected,finger,shot]["tiff_sha256"]:raise ValueError("Mixed pixels differ")
        basis={int(r["pixel_seed"]) for r in raw if r["condition"]!="mixed"}
        if len(basis)!=len(raw)-240 or any(basis & other for other in manifests.values()):
            raise ValueError("Reused pixel seeds across evaluated images")
        manifests[seed]=basis
        integrity.append(dict(seed=seed,images=len(raw),manifest_sha256=sha(path)))
    save("input-audit.csv",integrity)
    choice=selection()
    for tag in ("a","b005","b020"):
        path=WORK/(tag+"-batches.csv")
        if sha(path)!=choice["schedule_sha256"]:raise ValueError("A/B schedule changed")
    for fold in range(5):
        name="a" if fold==4 else f"aux-{fold}"
        batches=read(WORK/(name+"-batches.csv"))
        groups={}
        drawn=set()
        for r in batches:
            key=(r["db"],r["step"],r["batch_i"])
            groups.setdefault(key,{})[int(r["role"])]=(int(r["finger"]),int(r["shot"]))
            view=(r["db"],r["finger"],r["shot"],r["view"])
            if view in drawn or (fold<4 and (int(r["shot"])-1)//2==fold):raise ValueError(r)
            drawn.add(view)
        for group in groups.values():
            a,p,n=map(group.get,(0,1,2))
            if a[0]!=p[0] or a==p or a[0]==n[0]:raise ValueError(group)
        if any(len({(f,s) for db2,f,s,_ in drawn if db2==db})!=(80 if fold==4 else 60) for db in DBS):
            raise ValueError("Original image coverage")
    if sha(dll(BASE))!="6807bd4fec7c37bd35685eea534031996437ab848fcd16aab5c318bbaac18c7b" or sha(dll("baseline"))!="dc28157c92dda32d418feec442f20944a7a929c573dd03e38f69041e40f3c872":
        raise ValueError("Reference DLL changed")
    artifacts=read(REPORT/"artifacts.csv")
    if any(sha(dll(r["arm"]))!=r["dll_sha256"] or sha(WORK/(r["arm"]+".onnx"))!=r["embedded_onnx_sha256"] or
           sha(dll(r["arm"]).parent/"onnxruntime.dll")!=r["runtime_sha256"] for r in artifacts):
        raise ValueError("Candidate artifact changed")
    cache_audit=[]
    for tag in (BASE,choice["selected"]["arm"]):
        library_hash=sha(dll(tag))
        runtime_hash=sha(dll(tag).parent/"onnxruntime.dll")
        for seed in FINAL:
            manifest_hash=next(r["manifest_sha256"] for r in integrity if r["seed"]==seed)
            expected=[library_hash,runtime_hash,manifest_hash]
            files=[ROOT/"cache"/tag/f"{db}_{mode}_{seed}.bin.id" for db in DBS for mode in (*NOISE[:-1],*STRESS)]
            if any(marker.read_text().split()!=expected for marker in files):
                raise ValueError("Template bank identity differs from evaluated inputs")
            cache_audit.append(dict(arm=tag,seed=seed,banks=len(files),dll_sha256=library_hash,
                                    runtime_sha256=runtime_hash,manifest_sha256=manifest_hash))
    save("native-cache-audit.csv",cache_audit)

def make_report():
    audit_backbones()
    audit_inputs()
    choice=selection()["selected"];tag=choice["arm"]
    rows=read(REPORT/"native-final.csv")
    if len(rows)!=2*3*(1+5*8) or len({(r["arm"],r["db"],r["seed"],r["condition"]) for r in rows})!=len(rows):
        raise ValueError("Missing or repeated native cell")
    def pct(arm,db,modes,seeds):
        selected=[100*float(r["eer"]) for r in rows if r["arm"]==arm and (r["db"]==db or db=="macro")
                  and r["condition"] in modes and int(r["seed"]) in seeds]
        if len(selected)!=(3 if db=="macro" else 1)*len(modes)*len(seeds):raise ValueError("Cell denominator")
        return mean(selected)
    def compare(db,modes,seeds):
        a=pct(BASE,db,modes,seeds);b=pct(tag,db,modes,seeds)
        return dict(reference=a,selected=b,gain_pp=a-b)
    seeds=[dict(seed=seed,**compare("macro",NOISE,[seed])) for seed in FINAL]
    save("seed-results.csv",seeds)
    summary=[dict(db=db,mode=mode,**compare(db,NOISE if mode=="primary" else [mode],[0] if mode=="clean" else FINAL))
             for db in (*DBS,"macro") for mode in ("primary","clean",*NOISE,*STRESS)]
    save("summary.csv",summary)
    changes=[-r["gain_pp"] for r in summary if r["mode"]=="clean" and r["db"]!="macro"]
    gain=mean(r["gain_pp"] for r in seeds)
    wins=sum(r["gain_pp"]>0 for r in seeds)
    adopted=choice["eligible"] and clean_guard(changes) and gain>=.20 and wins>=4
    primary=[r for r in rows if r["condition"] in NOISE]
    failures={a:sum(int(r["fail"]) for r in primary if r["arm"]==a) for a in (BASE,tag)}
    for a in (BASE,tag):
        if sum(int(r["genuine"])+int(r["impostor"]) for r in primary if r["arm"]==a)!=284400:raise ValueError("Primary comparisons")
    result=dict(selected=tag,adopted=tag if adopted else BASE,primary_gain_pp=gain,positive_seeds=wins,
                clean_delta_pp_by_db=changes,failed_primary_pairs=failures,primary_pairs_per_dll=284400)
    (REPORT/"decision.json").write_text(json.dumps(result,indent=2)+"\n")
    held=read(REPORT/"held-capture.csv")
    table=[]
    for fold in range(4):
        def held_pct(step):
            rr=[r for r in held if int(r["fold"])==fold and int(r["steps"])==step and r["mode"] in NOISE]
            if len(rr)!=18 or any((int(r["genuine"]),int(r["impostor"]))!=(10,180) for r in rr):raise ValueError("Invalid held counts")
            return mean(100*float(r["eer"]) for r in rr)
        a,b=held_pct(0),held_pct(choice["steps"])
        table.append(dict(fold=fold+1,reference=a,selected=b,gain_pp=a-b))
    save("held-summary.csv",table)
    text=["# 기존 촬영본의 독립 노이즈 실험","",
          f"개발에서 잠근 후보는 **{tag}**이며 {choice['steps']}스텝, 분류 손실 가중치 {choice['alpha']}를 사용했다. 최종 채택은 **{result['adopted']}**다. 기준은 직전 실험의 trained DLL이다.",
          "", "## 실제 KISA DLL 결과","",
          "손가락당 여덟 촬영을 모두 학습했다. 가정한 여섯 양측 노이즈 조건과 다섯 새 시드의 EER을 동일 비중으로 평균했다. 개선 폭은 기준 EER에서 후보 EER을 뺀 값이다.",
          "","| DB | 깨끗한 원본 기준 → 후보 | 양측 노이즈 기준 → 후보 | 개선(%p) |","|---|---:|---:|---:|"]
    for db in (*DBS,"macro"):
        clean=compare(db,["clean"],[0]);noise=compare(db,NOISE,FINAL)
        text.append(f"| {db} | {clean['reference']:.2f} → {clean['selected']:.2f} | {noise['reference']:.2f} → {noise['selected']:.2f} | {noise['gain_pp']:+.2f} |")
    text+=["",f"시드별 개선(%p)은 "+", ".join(f"{r['seed']}에서 {r['gain_pp']:+.2f}" for r in seeds)+
           f"였다. 주 비교 실패는 기준 {failures[BASE]:,}건, 후보 {failures[tag]:,}건이며 각각 예정된 284,400쌍에 포함했다.",
           "", "| 양측 조건 | FVC2000 기준 → 후보 | FVC2002 기준 → 후보 | FVC2004 기준 → 후보 |","|---|---:|---:|---:|"]
    for m in (*NOISE,*STRESS):
        cells=[compare(db,[m],FINAL) for db in DBS]
        text.append("| "+m+" | "+" | ".join(f"{c['reference']:.2f} → {c['selected']:.2f}" for c in cells)+" |")
    text+=["","g30과 compound는 강도 및 복합 손상 보조 실험이다. 각 DLL에서 추가로 94,800쌍을 측정했다. 실제 교수자 노이즈 분포는 알려지지 않았다.",
           "","## 학습 후보의 개발 비교","","| 후보 | 스텝 | 분류 손실 | 개발 주 EER | FVC2002 σ=40 |","|---|---:|---:|---:|---:|"]
    dev=read(REPORT/"development.csv")
    for a,v in selection()["arms"].items():
        matched=[100*float(r["eer"]) for r in dev if r["db"]==DBS[1] and r["mode"]=="g40" and int(r["steps"])==v["steps"] and float(r["alpha"])==v["alpha"]]
        text.append(f"| {a} | {v['steps']} | {v['alpha']} | {v['development_eer_pct']:.2f} | {mean(matched):.2f} |")
    b=selection()["arms"]["id-b"]
    def matched_development(alpha,db=None,mode=None):
        return mean(100*float(r["eer"]) for r in dev if int(r["steps"])==b["steps"] and float(r["alpha"])==alpha
                    and r["mode"] in NOISE and (not db or r["db"]==db) and (not mode or r["mode"]==mode))
    a_value,b_value=(matched_development(alpha) for alpha in (0,b["alpha"]))
    a_strong,b_strong=(matched_development(alpha,DBS[1],"g40") for alpha in (0,b["alpha"]))
    text+=["",f"두 후보를 같은 {b['steps']}스텝에서 비교한 분류 손실의 추가 개선은 개발 전체 {a_value-b_value:.2f}%p, FVC2002 σ=40에서 {a_strong-b_strong:.2f}%p였다."]
    text+=["","전체 학습 스텝별 A와 B는 같은 240장, 삼중항 순서, 역할별 노이즈 바이트를 사용했다. 두 분기 rank-16 잔차를 최종 투영층에 병합했다. B의 DB별 10분류기는 훈련에서만 사용했다. 최종 비교에는 개발에서 고른 후보 하나만 넣었다. [모든 개발 설정](development-grid.csv) · [실제 DLL과 개발 점수 대조](native-parity.csv)",
           "","## 학습에서 뺀 촬영본","","이전 6장 학습 체크포인트에서 회차별로 다시 시작해 공통 설정을 적용했다. 각 DB에서 보류한 2장끼리 본인 10쌍, 타인 180쌍을 비교했다. 개발에서 공통 설정을 선택할 때는 모든 원본을 사용했으므로 이 표는 보조 지표다. 회차별 모델의 동결 백본 특징과 새 투영층으로 기존 0.001 채점 규칙을 적용했다.",
           "","| 보류 촬영 | 기존 회차 모델 | 추가 학습 | 개선(%p) |","|---|---:|---:|---:|"]
    for r in table:text.append(f"| {2*r['fold']-1}·{2*r['fold']}번 | {r['reference']:.2f} | {r['selected']:.2f} | {r['gain_pp']:+.2f} |")
    text+=["","## 재현","","이전 실험의 체크포인트·원본·Windows 연구 빌드 환경에서 저장소 루트를 작업 디렉터리로 사용한다.",
           "","```powershell","python tools/noisy_kisa/id_study.py all","```","",
           "모델과 학습 기록은 experiments/noisy-kisa/id-study, 후보 DLL은 experiments/noisy-kisa/dll/id-a와 id-b에 있다. 시드별 파일·픽셀 해시는 experiments/noisy-kisa/manifest-<seed>.csv, 실제 개별 쌍은 experiments/noisy-kisa/scores/ 아래에 있다. [사전 계획](protocol.md) · [후보 해시](artifacts.csv) · [실측 원표](native-final.csv) · [검증 시드별 해시](input-audit.csv) · [채택 판정](decision.json)"]
    (REPORT/"RESULTS.md").write_text("\n".join(text)+"\n",encoding="utf8")
    print(result,flush=True)
