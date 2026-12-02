"""Reproduce the ID-B follow-up from the frozen ID-B and ID-study feature banks."""
import argparse
import csv
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean
from math import ceil

from analysis import DBS, NOISE, ROOT, comparison_row, file_for, native_table, paired_metrics, read
from id_study import DEV, WORK as ORIGINAL, clean_guard
from id_report import shared_backbone_digest
from publish import embedded_model_hash
from study_cache import cached_tool, fvc2002_inputs, train_refinement
from workflow import BUILD, CMAKE, build_candidate, capture, dll, run, sha, tool

BASE = "id-b"
MODEL = Path("models/release/deepprint_id_b.onnx")
WORK = ROOT / "refinement"
REPORT = Path("log/id-b-refinement")
FINAL = (8303, 8311, 8329, 8353, 8363)
ARMS = ("continuation", "hard", "teacher", "hard-teacher")


def save(name, rows):
    path = REPORT / name
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def check_baseline():
    if sha(dll(BASE)) != "e8e305f30228a569ad02b4fa688f265425e8d3ccd43e84fd061633efd2243944":
        raise ValueError("Unexpected archived ID-B release DLL")
    if sha(MODEL) != "8508f8e08099768a1c3264315665ae8f6f3568806e6cc05bb0bca12c22c4fea7":
        raise ValueError("Unexpected release ONNX")
    originals = read(Path("log/noisy-kisa/originals.csv"))
    if len(originals) != 240 or any(sha(Path(r["path"])) != r["tiff_sha256"] for r in originals):
        raise ValueError("Original TIFF set changed")
    if shared_backbone_digest(MODEL) != shared_backbone_digest(ROOT / "training/4-independent.onnx"):
        raise ValueError("ID-B does not share the cached convolutional backbone")


def mask_gate():
    rows = read(WORK / "mask-diagnostic.csv")
    if len({(r["finger"],r["shot"]) for r in rows}) != 80:
        raise ValueError("Expected 80 matched mask observations")
    return sum(int(r["added"])-int(r["lost"]) for r in rows) > 0


def diagnostic_pairs():
    db=DBS[1]
    clean=read(file_for(BASE,db,"clean",0,"pairs"))
    noisy=[r for r in read(file_for(BASE,db,"g40",DEV[0],"pairs"))
           if r["enroll_role"]==r["attempt_role"]=="g40"]
    if len(clean)!=3160 or len(noisy)!=3160:raise ValueError("Expected full development pair list")
    masks=read(WORK/"mask-diagnostic.csv")
    areas={(int(r["finger"])-101)*8+int(r["shot"])-1:
           100*(int(r["added"])-int(r["lost"]))/int(r["pixels"]) for r in masks}
    pairs=[]
    for a,b in zip(clean,noisy):
        i,j=int(a["i"]),int(a["j"])
        if (a["i"],a["j"])!=(b["i"],b["j"]):raise ValueError("Pair order changed")
        old,new=int(a["forward"])/1000,int(b["forward"])/1000
        pairs.append(dict(enroll=f"{101+i//8}_{1+i%8}",attempt=f"{101+j//8}_{1+j%8}",
                          genuine=i//8==j//8,clean_score=old,noisy_score=new,delta=round(new-old,3),
                          enroll_mask_growth_pp=areas[i],attempt_mask_growth_pp=areas[j]))
    groups=[]
    for genuine,label in ((True,"largest_genuine_drop"),(False,"largest_impostor_rise")):
        subset=[r for r in pairs if r["genuine"]==genuine]
        groups.extend(dict(group=label,**r) for r in sorted(subset,key=lambda r:r["delta"],reverse=not genuine)[:5])
        groups.extend(dict(group="stable_"+label.split("_")[1],**r) for r in sorted(subset,key=lambda r:abs(r["delta"]))[:5])
    save("diagnostic-pairs.csv",groups)


def prepare():
    check_baseline()
    WORK.mkdir(exist_ok=True)
    run(CMAKE,"-S",".","-B",BUILD)
    run(CMAKE,"--build",BUILD,"--parallel","3","--target","noisy_foreground","noisy_id_features",
        "noisy_id_train","noisy_capture","noisy_compare")
    cached_tool("foreground", ["diagnostic"], [MODEL, *fvc2002_inputs("clean", 0), *fvc2002_inputs("g40", DEV[0])],
                [WORK/"mask-diagnostic.csv"], lambda stage: tool("foreground", "diagnostic", stage))
    save("mask-diagnostic.csv", read(WORK / "mask-diagnostic.csv"))
    diagnostic_pairs()
    for db in DBS:
        tool("id_features",db,5119,*(f"draw{i}" for i in range(12,24)))
    if mask_gate():
        tool("id_features","masked",DBS[1],0,"clean")
        for seed in DEV:
            tool("id_features","masked",DBS[1],seed,*NOISE[:-1])
        tool("foreground","pixels")
        save("mask-pixels.csv",read(WORK/"mask-pixels.csv"))


def train(label, mode, steps, export=False, masked=False):
    return read(train_refinement(label, mode, steps, export, masked, DEV))


def grid_row(arm, steps, rows, base_clean):
    cells = [r for r in rows if int(r["steps"]) == steps]
    primary = {(r["db"],int(r["seed"]),r["mode"]):100*float(r["eer"]) for r in cells if r["mode"] in NOISE}
    if set(primary) != {(db,s,m) for db in DBS for s in DEV for m in NOISE}:
        raise ValueError("Incomplete development scores")
    clean = {r["db"]:100*float(r["eer"]) for r in cells if r["mode"]=="clean"}
    deltas = [clean[d]-base_clean[d] for d in DBS]
    return dict(arm=arm,steps=steps,primary_pct=mean(primary.values()),clean_pct=mean(clean.values()),
                clean_mean_delta_pp=mean(deltas),clean_max_delta_pp=max(deltas),eligible=clean_guard(deltas),
                fvc2002_g40_pct=mean(primary[DBS[1],s,"g40"] for s in DEV))


def lock():
    check_baseline()
    training_inputs = []
    used_seeds = set()
    for db in DBS:
        for v in range(12,24):
            p = ORIGINAL/"features"/db/f"5119-draw{v}.csv"
            recipes = read(p)
            seeds = {r["pixel_seed"] for r in recipes}
            if len(seeds)!=80 or used_seeds.intersection(seeds):
                raise ValueError("Non-independent training views")
            used_seeds.update(seeds)
            training_inputs.append(dict(db=db,view=v,recipe_sha256=sha(p),backbone_sha256=sha(p.with_suffix(".f32"))))
    save("training-inputs.csv", training_inputs)
    cells, grid = [], []
    base = train("frozen",0,0)
    clean = {r["db"]:100*float(r["eer"]) for r in base if r["mode"]=="clean"}
    grid.append(grid_row("frozen",0,base,clean))
    cells.extend(dict(arm="frozen",**r) for r in base)
    for mode,arm in enumerate(ARMS):
        rows = train(arm,mode,80)
        grid.extend(grid_row(arm,n,rows,clean) for n in (20,40,80))
        cells.extend(dict(arm=arm,**r) for r in rows)
    schedules = {arm:read(WORK/(arm+"-batches.csv")) for arm in ARMS}
    if schedules[ARMS[0]] != schedules["teacher"] or schedules["hard"] != schedules["hard-teacher"]:
        raise ValueError("Teacher ablation changed training batches")
    ordered, mined = schedules[ARMS[0]], schedules["hard"]
    if len(ordered) != 80*3*3*4 or len(ordered)!=len(mined):raise ValueError("Incomplete training schedule")
    changed=0
    for a,b in zip(ordered,mined):
        if any(a[k]!=b[k] for k in ("db","role","step","batch_i","view")):raise ValueError("Role/view order changed")
        if (a["finger"],a["shot"])!=(b["finger"],b["shot"]):
            if a["role"]!="2":raise ValueError("Mining altered a positive or anchor")
            changed+=1
    if not changed:raise ValueError("No mined negatives changed")
    for arm,table in schedules.items():
        coverage=Counter((r["db"],r["view"],r["finger"],r["shot"]) for r in table)
        if len(coverage)!=len(table) or max(coverage.values())!=1:raise ValueError("Training corruption reused within an arm")
        for step in range(0,len(table),12):
            for i in range(4):
                a,p,n=(table[step+i+4*j] for j in range(3))
                if a["finger"]!=p["finger"] or a["shot"]==p["shot"] or a["finger"]==n["finger"]:
                    raise ValueError("Invalid triplet")
    save("schedule-audit.csv",[dict(arm=arm,role_observations=len(table),different_negatives=changed if "hard" in arm else 0,
                                    schedule_sha256=sha(WORK/(arm+"-batches.csv"))) for arm,table in schedules.items()])
    if mask_gate():
        rows = train("mask",0,0,masked=True)
        grid.append(grid_row("mask",0,rows,clean))
        cells.extend(dict(arm="mask",**r) for r in rows)

    def key(r):
        changes={"frozen":0,"mask":1,"continuation":1,"hard":2,"teacher":2,"hard-teacher":3}
        cost=changes[r["arm"]] if r["arm"] in changes else changes[r["arm"].removesuffix("-mask")]+1
        return (r["primary_pct"],cost,r["steps"])
    trained = min((r for r in grid if r["arm"] in ARMS and r["eligible"]),key=key,default=None)
    def export(r):
        name = f'selected-{r["arm"]}-{r["steps"]}'
        repeat = train(name,ARMS.index(r["arm"]),r["steps"],True)
        if grid_row(r["arm"],r["steps"],repeat,clean) != r:
            raise ValueError("Training replay changed selected checkpoint")
        return WORK/(name+".onnx")
    model = MODEL
    if trained and trained["primary_pct"] < grid[0]["primary_pct"]:
        model = export(trained)
        mask = next((r for r in grid if r["arm"]=="mask"),None)
        if mask and mask["eligible"] and mask["primary_pct"] < grid[0]["primary_pct"]:
            tool("id_train","refine-masked-score",model,"combined")
            rows = read(WORK/"combined.csv")
            combo = grid_row(trained["arm"]+"-mask",0,rows,clean)
            combo["steps"] = trained["steps"]
            grid.append(combo)
            cells.extend(dict(arm=combo["arm"],**{**r,"steps":combo["steps"]}) for r in rows)
    best = min((r for r in grid if r["eligible"]),key=key)
    if best["arm"] in ("mask","frozen"): model=MODEL
    save("development.csv",cells)
    save("development-grid.csv",grid)
    selected=dict(**best,model=str(model.as_posix()),model_sha256=sha(model),
                  filter="masked" if "mask" in best["arm"] else "median", final_seeds=FINAL)
    path = REPORT/"selection.json"
    data = json.dumps(selected,indent=2)+"\n"
    if path.exists() and path.read_text()!=data:raise ValueError("An existing final selection differs")
    path.write_text(data)
    print(data,flush=True)


def native_cell(arm, db, mode, seed):
    if mode != "mixed": capture(arm,arm,db,mode,seed)
    tag="refinement-"+arm
    tool("compare",tag,dll(arm),db,mode,seed,arm)
    rows = read(file_for(tag,db,mode,seed))
    row = comparison_row(rows, mode, mode)
    return dict(arm=arm,**row)


def final():
    check_baseline()
    best=json.loads((REPORT/"selection.json").read_text())
    if best["arm"]=="frozen":
        print("No development winner");return
    model=Path(best["model"])
    if sha(model)!=best["model_sha256"]:raise ValueError("Locked model changed")
    tag="refined-"+best["arm"]
    if not dll(tag).exists():
        build_candidate(tag,best["filter"],"center",.22,model)
    artifacts=[]
    for arm,onnx in ((BASE,MODEL),(tag,model)):
        artifacts.append(dict(arm=arm,path=dll(arm).as_posix(),dll_sha256=sha(dll(arm)),
                              embedded_onnx_sha256=embedded_model_hash(dll(arm),onnx),
                              runtime_sha256=sha(dll(arm).parent/"onnxruntime.dll")))
    if len({r["runtime_sha256"] for r in artifacts})!=1:raise ValueError("Different runtime")
    save("artifacts.csv",artifacts)
    dev = read(REPORT/"development.csv")
    parity=[]
    for arm,method,steps in ((BASE,"frozen",0),(tag,best["arm"],best["steps"])):
        for db,mode,seed in [(d,"clean",0) for d in DBS]+[(DBS[1],"g40",DEV[0])]:
            cell=native_cell(arm,db,mode,seed)
            offline=next(r for r in dev if (r["arm"],int(r["steps"]),r["db"],int(r["seed"]),r["mode"])==
                         (method,steps,db,seed,mode))
            diff=100*(float(cell["eer"])-float(offline["eer"]))
            parity.append(dict(arm=arm,db=db,mode=mode,seed=seed,native_eer_pct=100*float(cell["eer"]),difference_pp=diff))
    save("native-parity.csv",parity)
    if max(abs(r["difference_pp"]) for r in parity)>.05:raise ValueError("Check development/native parity")
    for s in FINAL:
        tool("capture", "id-images", s, 0)
    for arm in (tag,BASE):
        def evaluate_db(db):
            rows = [native_cell(arm,db,"clean",0)]
            for seed in FINAL:
                for mode in NOISE:rows.append(native_cell(arm,db,mode,seed))
                print("Final scored",arm,db,seed,flush=True)
            return rows
        with ThreadPoolExecutor(max_workers=3) as pool:
            rows=[r for table in pool.map(evaluate_db,DBS) for r in table]
        save(arm+"-native.csv",rows)


def background_followup():
    run(CMAKE,"--build",BUILD,"--target","noisy_foreground","--parallel","2")
    base=read(WORK/"frozen.csv")
    rows=[]
    def assess(mode,seed):
        path=WORK/f"relative-{mode}-{seed}.csv"
        cached_tool("foreground", ["relative", mode, seed], [MODEL, *fvc2002_inputs(mode, seed)], [path],
                    lambda stage: tool("foreground", "relative", mode, seed, stage))
        candidate=read(path)[0]
        old=next(r for r in base if (r["db"],r["mode"],int(r["seed"]))==(DBS[1],mode,seed))
        previous=100*float(old["eer"]);current=100*float(candidate["eer"])
        rows.append(dict(**candidate,baseline_pct=previous,candidate_pct=current,gain_pp=previous-current))
    assess("clean",0)
    for seed in DEV:assess("g40",seed)
    if rows[0]["gain_pp"]>=-.50 and all(r["gain_pp"]>0 for r in rows[1:]):
        for seed in DEV:
            for mode in NOISE:
                if mode!="g40":assess(mode,seed)
    save("relative-mask-development.csv",rows)


def score_distributions(candidate):
    """Describe how the preselected model moved each class in the two hard FVC2002 conditions."""
    rows = []
    for seed in FINAL:
        for mode in ("g40", "mixed"):
            previous = None
            for arm in (BASE, candidate):
                table = read(file_for("refinement-" + arm, DBS[1], mode, seed, "pairs"))
                scores = {(int(r["i"]), int(r["j"])): int(r["forward"])
                          for r in table if r["enroll_role"] == r["attempt_role"] == mode}
                if len(scores) != 3160 or (previous is not None and scores.keys() != previous.keys()):
                    raise ValueError("Paired score keys differ")
                for same, label in ((True, "genuine"), (False, "impostor")):
                    values = sorted(v / 1000 for (i,j),v in scores.items() if (i//8 == j//8) == same and v >= 0)
                    rows.append(dict(arm=arm, seed=seed, condition=mode, relation=label, valid=len(values),
                                     mean_score=mean(values) if values else None,
                                     p05=values[ceil(.05*len(values))-1] if values else None,
                                     p95=values[ceil(.95*len(values))-1] if values else None))
                previous = scores
    save("fvc2002-score-distributions.csv", rows)


def summarize_image_roles(candidate):
    """Keep the two one-sided noise comparisons separate from the primary two-sided test."""
    summaries = []
    for arm in (BASE, candidate):
        for db in DBS:
            by_role = {"clean/noisy": [], "noisy/clean": [], "noisy/noisy": []}
            for seed in FINAL:
                for mode in NOISE:
                    rows = read(file_for("refinement-" + arm, db, mode, seed))
                    for enroll, attempt in (("clean", mode), (mode, "clean"), (mode, mode)):
                        row = comparison_row(rows, enroll, attempt)
                        role = "/".join("clean" if r == "clean" else "noisy" for r in (enroll, attempt))
                        by_role[role].append(row)
            for role, rows in by_role.items():
                summaries.append(dict(arm=arm, db=db, enroll_attempt=role, cells=len(rows),
                                      pairs=3160*len(rows), eer_pct=100*mean(float(r["eer"]) for r in rows),
                                      failed=sum(int(r["fail"]) for r in rows),
                                      asymmetric=sum(int(r["asymmetry"]) for r in rows),
                                      enroll_ms=mean(float(r["enroll_ms"]) for r in rows),
                                      attempt_ms=mean(float(r["attempt_ms"]) for r in rows),
                                      match_us=mean(float(r["match_us"]) for r in rows),
                                      mean_template_bytes=mean(float(r["mean_bytes"]) for r in rows)))
    save("image-role-results.csv", summaries)


def timing():
    best = json.loads((REPORT / "selection.json").read_text())
    if best["arm"] == "frozen":
        return
    run(CMAKE, "--build", BUILD, "--target", "noisy_timing")
    records = []
    for arm in (BASE, "refined-" + best["arm"]):
        label = "refinement-" + arm
        tool("timing", label, dll(arm))
        records.extend(read(ROOT / "timing" / (label + ".csv")))
    save("timing.csv", records)


def summarize():
    check_baseline()
    best=json.loads((REPORT/"selection.json").read_text())
    if best["arm"]=="frozen":return
    tag="refined-"+best["arm"]
    backbones = [dict(arm=arm, onnx_sha256=sha(model), frozen_graph_sha256=shared_backbone_digest(model))
                 for arm, model in ((BASE, MODEL), (tag, Path(best["model"])))]
    if backbones[1]["onnx_sha256"] != best["model_sha256"] or len({r["frozen_graph_sha256"] for r in backbones}) != 1:
        raise ValueError("Locked checkpoint or shared backbone changed")
    save("backbone.csv", backbones)
    baseline, candidate = [native_table(read(REPORT/(arm+"-native.csv")), arm, FINAL) for arm in (BASE, tag)]
    def summary(db,mode,seeds,modes):
        row = paired_metrics(baseline, candidate, db, mode, seeds, modes)
        return dict(db=db, condition=mode, baseline_pct=row["baseline_pct"], candidate_pct=row["candidate_pct"],
                    gain_pp=row["gain_pp"], baseline_failures=row["base_fail"],
                    candidate_failures=row["candidate_fail"], pairs_per_arm=row["pairs_per_arm"])
    results=[]
    for db in (*DBS,"macro"):
        results.extend([summary(db,"primary",FINAL,NOISE),summary(db,"clean",[0],["clean"])])
        results.extend(summary(db,m,FINAL,[m]) for m in NOISE)
    seeds=[dict(seed=seed,**summary("macro","primary",[seed],NOISE)) for seed in FINAL]
    save("summary.csv",results);save("seed-results.csv",seeds)
    overall=next(r for r in results if (r["db"],r["condition"])==("macro","primary"))
    delta=[-r["gain_pp"] for r in results if r["db"] in DBS and r["condition"]=="clean"]
    wins=sum(r["gain_pp"]>0 for r in seeds)
    # Verify the bytes behind mixed caches and identical inputs covered by each DLL.
    train_seeds=set()
    for db in DBS:
        for v in range(12,24):
            train_seeds.update(r["pixel_seed"] for r in read(ORIGINAL/"features"/db/f"5119-draw{v}.csv"))
    seen=set(train_seeds)
    for s in DEV:
        seen.update(r["pixel_seed"] for r in read(ROOT/f"manifest-{s}.csv"))
    audited=[]
    for s in FINAL:
        manifest=ROOT/f"manifest-{s}.csv"
        raw=read(manifest)
        if len(raw)!=1440:raise ValueError(manifest)
        lookup={(r["database"],r["condition"],int(r["finger"]),int(r["shot"])):r for r in raw}
        unique={r["pixel_seed"] for r in raw if r["condition"]!="mixed"}
        if len(lookup)!=1440 or len(unique)!=1200 or seen.intersection(unique):raise ValueError("Input seed overlap")
        seen.update(unique)
        for (db,m,finger,shot),r in lookup.items():
            if sha(Path(r["path"]))!=r["tiff_sha256"]:raise ValueError("Changed TIFF")
            if m=="mixed":
                source=NOISE[(finger-101+shot-1+s)%5]
                if lookup[db,source,finger,shot]["tiff_sha256"]!=r["tiff_sha256"]:raise ValueError("Mixed input mismatch")
        digest=sha(manifest)
        for artifact in read(REPORT/"artifacts.csv"):
            for db in DBS:
                for m in NOISE[:-1]:
                    marker=ROOT/"cache"/artifact["arm"]/f"{db}_{m}_{s}.bin.id"
                    if marker.read_text().split()!=[artifact["dll_sha256"],artifact["runtime_sha256"],digest]:
                        raise ValueError("DLL, runtime or input cache mismatch")
        audited.append(dict(seed=s,verified_files=len(raw),manifest_sha256=digest))
    save("test-inputs.csv",audited)
    decision=dict(candidate=tag,passes=overall["gain_pp"]>=.20 and wins>=4 and clean_guard(delta),
                  gain_pp=overall["gain_pp"],positive_seeds=wins,clean_delta_pp=delta,
                  failed_pairs=[overall["baseline_failures"],overall["candidate_failures"]],
                  primary_pairs_per_arm=overall["pairs_per_arm"])
    (REPORT/"decision.json").write_text(json.dumps(decision,indent=2)+"\n")
    score_distributions(tag)
    summarize_image_roles(tag)
    print(json.dumps(decision),flush=True)


if __name__=="__main__":
    stages={"prepare":prepare,"select":lock,"final":final,"report":summarize,"background":background_followup,
            "timing":timing}
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=stages)
    stages[parser.parse_args().stage]()
