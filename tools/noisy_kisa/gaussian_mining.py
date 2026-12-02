"""FVC2002 repeated strong-Gaussian impostor mining, with a matched exposure control."""
import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

import gate_finetune as trial
from analysis import DBS, ROOT, comparison_row, file_for, read
from id_report import shared_backbone_digest
from id_study import DEV, clean_guard
from publish import embedded_model_hash
from study_cache import cached_tool, fvc2002_inputs
from workflow import BUILD, CMAKE, dll, run, sha, tool

REPORT = Path("log/gaussian-mining")
WORK = ROOT/"gaussian-mining"
DB = DBS[1]
SEEDS = (12101,12113,12119,12143,12157)
TRAIN = (11801,11813,11827)
PREFIX = "gaussian-check-"
MINED = "gaussian-mined-gate"
CONTROL = "gaussian-exposure-gate"


def save(name, rows):
    trial.save(name,rows,REPORT)


def strong_inputs():
    return [WORK/"strong"/f"{s}-train-g40{ext}" for s in TRAIN for ext in (".csv",".f32")]


def scores(arm, seed, mode):
    pairs = read(file_for(PREFIX+arm,DB,mode,seed,"pairs"))
    rows = [r for r in pairs if r["enroll_role"]==r["attempt_role"]==mode]
    index = {(int(r["i"]),int(r["j"])):int(r["forward"]) for r in rows}
    if len(rows)!=3160 or set(index)!={(i,j) for i in range(80) for j in range(i+1,80)}:
        raise ValueError("Incomplete KISA pair list")
    return index


def diagnose():
    trial.baseline()
    clean_row=trial.native_cell(trial.BASE,DB,0,"clean",PREFIX)
    clean_cutoff=round(1000*float(clean_row["threshold"]))
    clean = scores(trial.BASE,0,"clean")
    observations = []
    for seed in DEV:
        row = trial.native_cell(trial.BASE,DB,seed,"g40",PREFIX)
        cutoff = round(1000*float(row["threshold"]))
        observations.append((cutoff,scores(trial.BASE,seed,"g40")))
    repeated = []
    counts = Counter()
    for (i,j),original in clean.items():
        if i//8 == j//8:
            continue
        flags = [bank[i,j]>=t for t,bank in observations]
        for s,flag in zip(DEV,flags):
            counts[s] += flag
        if all(flags):
            counts["both"] += 1
            if all(bank[i,j]>original for _,bank in observations):
                repeated.append(dict(i=i,j=j,clean=original,clean_rejected=int(original<clean_cutoff),first=observations[0][1][i,j],
                                     second=observations[1][1][i,j]))
    save("diagnosis.csv",[dict(impostors=2880,seed1=DEV[0],seed2=DEV[1],first_false_accepts=counts[DEV[0]],
                               second_false_accepts=counts[DEV[1]],first_threshold=observations[0][0],
                               second_threshold=observations[1][0],both_false_accept=counts["both"],
                               both_false_accept_and_above_clean=len(repeated),clean_threshold=clean_cutoff,
                               rejected_on_clean_among_repeated=sum(r["clean_rejected"] for r in repeated))])
    if repeated:
        save("development-repeated-pairs.csv",repeated)


def prepare():
    trial.baseline()
    run(CMAKE,"--build",BUILD,"--target","noisy_id_features","noisy_id_train","--parallel",2)
    diagnose()
    graph = trial.WORK/"backbone.onnx"
    receipt = json.loads(graph.with_name(graph.name+".cache.json").read_text())
    if receipt["outputs"][graph.name] != sha(graph) or receipt["identity"]["sources"].get(trial.BASE_MODEL.as_posix()) != sha(trial.BASE_MODEL):
        raise ValueError("Tapped backbone differs from the verified continuation graph")
    def extract(s):
        stem = f"{s}-train-g40"
        out = [WORK/"strong"/(stem+ext) for ext in (".f32",".csv")]
        cached_tool("id_features",["gate",DB,s,"train-g40"],[graph,*fvc2002_inputs("clean",0)],out,
                    lambda stage: tool("id_features","trial",graph,stage,"gate",DB,s,"train-g40"))
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(extract,TRAIN))


def audit_schedule():
    folders = [WORK/a for a in ("exposure","mined")]
    schedules = [read(d/"batches.csv") for d in folders]
    if any(len(rows)!=720 for rows in schedules) or sha(folders[0]/"priorities.csv")!=sha(folders[1]/"priorities.csv"):
        raise ValueError("Incomplete schedule or mismatched frozen mining scores")
    def exposure(rows):
        return Counter((r["db"],r["role"],r["finger"],r["shot"],r["view"]) for r in rows)
    if exposure(schedules[0])!=exposure(schedules[1]):
        raise ValueError("Image/noise exposure changed between arms")
    coverage=Counter((r["db"],int(r["role"]),int(r["finger"]),int(r["shot"])) for r in schedules[0])
    if any(coverage[d,k,f,s]!=1 for d in DBS for k in range(3) for f in range(101,111) for s in range(1,9)):
        raise ValueError("Unbalanced per-role capture exposure")
    changed = 0
    for a,b in zip(*schedules):
        if a!=b:
            if not (a["db"]==DB and a["role"]=="2" and int(a["batch_i"])%2==0
                    and all(a[k]==b[k] for k in ("db","role","step","fold","batch_i","view"))):
                raise ValueError("Changed an uncontrolled training slot")
            changed += 1
    raw = read(folders[0]/"priorities.csv")
    priority = {(int(r["anchor"]),int(r["negative"])):r for r in raw}
    if len(priority)!=5760:
        raise ValueError("Missing directed training impostor scores")
    audits=[]
    for arm,rows in zip(("exposure","mined"),schedules):
        groups={}
        for r in rows:
            slot=int(r["batch_i"]); role=int(r["role"])
            strong=r["db"]==DB and slot%2==0
            if int(r["view"])!=(TRAIN[role] if strong else 24+role):
                raise ValueError("Wrong training noise")
            groups.setdefault((r["db"],r["step"],slot),{})[role]=(int(r["finger"])-101)*8+int(r["shot"])-1
        chosen=[]
        for (db,_,slot),roles in groups.items():
            a,p,n=(roles[k] for k in range(3))
            if a==p or a//8!=p//8 or a//8==n//8:
                raise ValueError("Incorrect training classes")
            if db==DB and slot%2==0:
                chosen.append(priority[a,n])
        if len(chosen)!=40:
            raise ValueError("Incomplete strong-noise schedule")
        audits.append(dict(arm=arm,role_observations=len(rows),strong_triplets=len(chosen),
                           changed_negative_assignments=changed if arm=="mined" else 0,
                           repeated_false_accepts=sum(int(r["repeated"]) for r in chosen),
                           mean_lower_noisy_score=mean(min(int(r["first"]),int(r["second"]))/1000 for r in chosen),
                           first_threshold=chosen[0]["t1"],second_threshold=chosen[0]["t2"],
                           batches_sha256=sha(WORK/arm/"batches.csv")))
    save("batch-audit.csv",audits)


def train():
    trial.baseline()
    receipts=[]
    pixel_seeds=set()
    for seed in TRAIN:
        files=WORK/"strong"/f"{seed}-train-g40.csv"
        rows=read(files)
        keys={r["pixel_seed"] for r in rows}
        if (len(keys)!=80 or keys & pixel_seeds or {(r["kind"],r["strength"]) for r in rows}!={("0","40")}
                or [(int(r["finger"]),int(r["shot"])) for r in rows]!=[(f,s) for f in range(101,111) for s in range(1,9)]):
            raise ValueError("Strong training views differ from the registered design")
        pixel_seeds.update(keys)
        receipts.append(dict(seed=seed,images=len(rows),recipe_sha256=sha(files),bank_sha256=sha(files.with_suffix(".f32"))))
    other = list(ROOT.glob("manifest*.csv")) + list(trial.BANKS.glob("ordinary/*/5119-draw*.csv"))
    other += list((ROOT/"id-study/features").glob("*/5119-draw*.csv"))
    if any(pixel_seeds.intersection(r["pixel_seed"] for r in read(p)) for p in other):
        raise ValueError("Training noise overlaps previous training or evaluation")
    save("training-inputs.csv",receipts)
    inputs=sorted(set(trial.bank_inputs("gate",True)+trial.bank_inputs("ordinary",True)+strong_inputs()))
    details, grid = [], []
    backbone=shared_backbone_digest(trial.BASE_MODEL)
    for arm in (trial.BASE,"exposure","mined"):
        folder=WORK/arm
        model=trial.BASE_MODEL
        if arm!=trial.BASE:
            outputs=[folder/n for n in ("model.onnx","training.csv","batches.csv","priorities.csv")]
            cached_tool("id_train",["gaussian-negative",arm],[trial.BASE_MODEL,*inputs],outputs,
                        lambda stage: tool("id_train","gaussian-negative",trial.BASE_MODEL,trial.BANKS,WORK/"strong",arm,stage))
            model=outputs[0]
            if shared_backbone_digest(model)!=backbone:
                raise ValueError("Frozen backbone changed")
        path=folder/"development.csv"
        cached_tool("id_train",["score-continuation"],[model,*trial.bank_inputs("gate",False)],[path],
                    lambda stage: tool("id_train","score-continuation",model,trial.BANKS,stage/path.name))
        rows=read(path)
        index={(r["db"],int(r["seed"]),r["mode"]):r for r in rows}
        if len(index)!=39 or len(index)!=len(rows):
            raise ValueError("Incomplete development cells")
        clean=[100*float(index[d,0,"clean"]["eer"]) for d in DBS]
        if arm==trial.BASE:
            previous={(r["db"],int(r["seed"]),r["mode"]):r for r in read(trial.REPORT/"development.csv") if r["arm"]==arm}
            if index.keys()!=previous.keys() or any(index[k]["eer"]!=previous[k]["eer"] for k in index):
                raise ValueError("Frozen development metrics changed")
            reference=clean
        strong=[index[DB,s,"g40"] for s in DEV]
        grid.append(dict(arm=arm,model_sha256=sha(model),primary_pct=mean(100*float(r["eer"]) for r in rows if r["mode"]!="clean"),
                         clean_pct=mean(clean),eligible=clean_guard([a-b for a,b in zip(clean,reference)]),
                         g40_pct=mean(100*float(r["eer"]) for r in strong),g40_fn=sum(int(r["fn"]) for r in strong),
                         g40_fp=sum(int(r["fp"]) for r in strong)))
        details.extend(dict(arm=arm,**r) for r in rows)
    audit_schedule()
    save("development.csv",details)
    save("development-grid.csv",grid)
    lock=dict(**grid[-1],control_sha256=grid[1]["model_sha256"],final_seeds=list(SEEDS))
    dest=REPORT/"selection.json"
    if dest.exists() and json.loads(dest.read_text())!=lock:
        raise ValueError("Locked candidate changed")
    dest.write_text(json.dumps(lock,indent=2)+"\n")
    print(json.dumps(grid),flush=True)


def locked():
    lock=json.loads((REPORT/"selection.json").read_text())
    if (lock["arm"]!="mined" or lock["final_seeds"]!=list(SEEDS) or
            lock["model_sha256"]!=sha(WORK/"mined/model.onnx") or lock["control_sha256"]!=sha(WORK/"exposure/model.onnx")):
        raise ValueError("Frozen experiment package differs from selection")
    return lock


def package():
    trial.baseline()
    locked()
    # The native builder uses one build tree. Package both arms sequentially.
    control_model=WORK/"exposure/model.onnx"
    if not dll(CONTROL).is_file():
        trial.build(CONTROL,control_model,True)
    runtime=sha(dll(CONTROL).parent/"onnxruntime.dll")
    if runtime!=sha(dll(trial.BASE).parent/"onnxruntime.dll"):
        raise ValueError("Exposure control runtime differs")
    save("control-artifact.csv",[dict(arm=CONTROL,dll_sha256=sha(dll(CONTROL)),
                                       model_sha256=embedded_model_hash(dll(CONTROL),control_model),runtime_sha256=runtime)])
    trial.verify_package("mined",MINED,WORK/"mined/model.onnx",REPORT,PREFIX)


def measure_control():
    dev={(r["mode"],int(r["seed"])):r for r in read(REPORT/"development.csv") if r["arm"]=="exposure" and r["db"]==DB}
    cells=[(0,"clean")]+[(s,"g40") for s in DEV]
    results=[]
    for seed,mode in cells:
        r=trial.native_cell(CONTROL,DB,seed,mode,PREFIX)
        delta=100*(float(r["eer"])-float(dev[mode,seed]["eer"]))
        if abs(delta)>.05 or int(r["fail"]) or int(r["asymmetry"]):
            raise ValueError("Exposure control failed native parity")
        results.append(dict(mode=mode,seed=seed,native_pct=100*float(r["eer"]),difference_pp=delta))
    save("control-parity.csv",results)
    final=[trial.native_cell(CONTROL,DB,0,"clean",PREFIX)]
    for seed in SEEDS:
        tool("capture","id-images",seed,0)
        final.append(trial.native_cell(CONTROL,DB,seed,"g40",PREFIX))
    save("control-target-native.csv",final)


def final():
    package()
    with ThreadPoolExecutor(2) as pool:
        control=pool.submit(measure_control)
        trial.evaluate_pair(MINED,SEEDS,REPORT,PREFIX,strong_inputs()[::2])
        control.result()
    report()


def report():
    lock=locked()
    trial.paired_report(MINED,lock["eligible"],SEEDS,REPORT,PREFIX)
    rows=[]
    control_asset=read(REPORT/"control-artifact.csv")[0]
    for seed in (0,*SEEDS):
        mode="g40" if seed else "clean"
        source=ROOT/(f"manifest-{seed}.csv" if seed else "manifest.csv")
        marker=ROOT/"cache"/CONTROL/f"{DB}_{mode}_{seed}.bin.id"
        if marker.read_text().split()!=[control_asset["dll_sha256"],control_asset["runtime_sha256"],sha(source)]:
            raise ValueError("Exposure control template provenance mismatch")
        banks={a:scores(a,seed,mode) for a in (trial.BASE,CONTROL,MINED)}
        metrics={a:comparison_row(read(file_for(PREFIX+a,DB,mode,seed)),mode,mode) for a in banks}
        common=round(1000*float(metrics[trial.BASE]["threshold"]))
        for arm,bank in banks.items():
            metric=metrics[arm]
            own=round(1000*float(metric["threshold"]))
            def errors(t):
                fn=sum(i//8==j//8 and score<t for (i,j),score in bank.items())
                fp=sum(i//8!=j//8 and score>=t for (i,j),score in bank.items())
                return fn,fp
            fn,fp=errors(own)
            fixed_fn,fixed_fp=errors(common)
            if abs((fn/280+fp/2880)/2-float(metric["eer"]))>1e-10:
                raise ValueError("Target EER does not match raw scores")
            old=banks[CONTROL]
            corrected=sum(old[k]>=common>v for k,v in bank.items() if k[0]//8!=k[1]//8)
            introduced=sum(v>=common>old[k] for k,v in bank.items() if k[0]//8!=k[1]//8)
            rows.append(dict(arm=arm,seed=seed,mode=mode,eer_pct=100*float(metric["eer"]),
                             own_threshold=own,own_fn=fn,own_fp=fp,base_threshold=common,fixed_fn=fixed_fn,fixed_fp=fixed_fp,
                             control_false_accepts_corrected=corrected,control_false_accepts_introduced=introduced,
                             fail=metric["fail"],asymmetric=metric["asymmetry"]))
    save("target-errors.csv",rows)
    control={r["seed"]:r["eer_pct"] for r in rows if r["mode"]=="g40" and r["arm"]==CONTROL}
    summary=[]
    for arm in (trial.BASE,CONTROL,MINED):
        values=[r for r in rows if r["mode"]=="g40" and r["arm"]==arm]
        summary.append(dict(arm=arm,eer_pct=mean(r["eer_pct"] for r in values),
                            gain_vs_control_pp=mean(control[r["seed"]]-r["eer_pct"] for r in values),
                            seed_wins_vs_control=sum(r["eer_pct"]<control[r["seed"]] for r in values),
                            genuine=1400,impostor=14400,**{k:sum(r[k] for r in values)
                            for k in ("own_fn","own_fp","fixed_fn","fixed_fp","control_false_accepts_corrected",
                                      "control_false_accepts_introduced")}))
    save("target-summary.csv",summary)


if __name__=="__main__":
    stages={"prepare":prepare,"train":train,"final":final,"report":report}
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=stages)
    stages[parser.parse_args().stage]()
