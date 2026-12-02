"""Controlled projection-layer continuation with the sensor-hard-gate inference inputs."""
import argparse
import csv
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

from analysis import DBS, NOISE, ROOT, comparison_row, file_for, native_table, paired_metrics, read
from id_report import shared_backbone_digest
from id_study import DEV, clean_guard
from publish import embedded_model_hash
from sensor_study import build
from study_cache import cached_tool, fvc2002_inputs
from workflow import BUILD, CMAKE, capture, dll, run, sha, tool

WORK = ROOT/"gate-finetune"
REPORT = Path("log/gate-finetune")
BASE = "sensor-hard-gate"
BASE_MODEL = Path(json.loads(Path("log/sensor-positive/selection.json").read_text())["model"])
SEEDS = (10501, 10513, 10529, 10531, 10559)
VIEWS = ("draw24", "draw25", "draw26")
ARMS = ("ordinary", "gate")
BANKS = WORK/"banks"


def save(name, rows, report_dir=REPORT):
    target = report_dir/name
    temp = target.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(target)


def baseline():
    previous = next(r for r in read(Path("log/sensor-positive/artifacts.csv")) if r["arm"] == BASE)
    if (sha(dll(BASE)) != previous["dll_sha256"] or embedded_model_hash(dll(BASE), BASE_MODEL) != previous["model_sha256"]
            or sha(dll(BASE).parent/"onnxruntime.dll") != previous["runtime_sha256"]):
        raise ValueError("Baseline package changed")


def prepare():
    baseline()
    targets = ["noisy_id_features", "noisy_id_train"]
    targets.extend("noisy_"+t for t in ("capture","compare") if not (BUILD/f"noisy_{t}.exe").is_file())
    run(CMAKE, "--build", BUILD, "--target", *targets, "--parallel", 3)
    graph = WORK/"backbone.onnx"
    cached_tool("id_features", ["tap"], [BASE_MODEL], [graph],
                lambda stage: tool("id_features", "tap", BASE_MODEL, stage/graph.name))
    originals = Path("log/noisy-kisa/originals.csv")
    raw = read(originals)
    if len(raw) != 240 or any(sha(Path(r["path"])) != r["tiff_sha256"] for r in raw):
        raise ValueError("Original TIFFs changed")
    def extract(cell):
        arm, db, seed, mode = cell
        folder = BANKS/arm/db
        outputs = [folder/f"{seed}-{mode}.{ext}" for ext in ("f32", "csv")]
        if mode.startswith("draw"):
            sources = [originals, *(Path(r["path"]) for r in raw if r["database"] == db)]
        else:
            sources = fvc2002_inputs(mode, seed)
        cached_tool("id_features", [arm, db, seed, mode], [graph, *sources], outputs,
                    lambda stage: tool("id_features", "trial", graph, stage, arm, db, seed, mode))
    cells = [("ordinary",db,5119,v) for db in DBS for v in VIEWS]
    cells += [("gate",DBS[1],5119,v) for v in VIEWS] + [("gate",DBS[1],0,"clean")]
    cells += [("gate",DBS[1],s,m) for s in DEV for m in NOISE[:-1]]
    with ThreadPoolExecutor(2) as workers:
        list(workers.map(extract, cells))


def model(arm):
    return BASE_MODEL if arm == BASE else WORK/arm/"model.onnx"


def bank_inputs(arm, train):
    files = []
    for db in DBS:
        bank = BANKS/"gate" if arm == "gate" and db == DBS[1] else ROOT/"id-study/features"
        dev = [(0,"clean")] + [(s,m) for s in DEV for m in NOISE[:-1]]
        for s,m in dev:
            files.append(bank/db/f"{s}-{m}.f32")
        if train:
            for view in VIEWS:
                folder = BANKS/arm/db if db == DBS[1] else BANKS/"ordinary"/db
                files.extend(folder/f"5119-{view}.{ext}" for ext in ("csv","f32"))
    return files


def select():
    baseline()
    # These native baseline banks were also used in the previous study.
    for db,seed,mode in [(d,0,"clean") for d in DBS] + [(DBS[1],s,"g40") for s in DEV]:
        capture(BASE,BASE,db,mode,seed)
    tool("id_train","verify-continuation",BASE_MODEL,BANKS,BASE,REPORT/"baseline-feature-parity.csv")
    recipes = []
    used = set()
    for db in DBS:
        for v in VIEWS:
            recipe = BANKS/"ordinary"/db/f"5119-{v}.csv"
            rows = read(recipe)
            keys = {r["pixel_seed"] for r in rows}
            if len(rows) != 80 or len(keys) != 80 or keys & used:
                raise ValueError("Training noise reused")
            used.update(keys)
            if db == DBS[1] and sha(recipe) != sha(BANKS/"gate"/db/recipe.name):
                raise ValueError("Training TIFF corruption differs between arms")
            recipes.append(dict(db=db,view=v,recipes_sha256=sha(recipe),observations=len(rows)))
    save("training-inputs.csv", recipes)
    inputs = sorted(set(bank_inputs("ordinary", True) + bank_inputs("gate", True)))
    results, grid, training = [], [], []
    backbone = shared_backbone_digest(BASE_MODEL)
    previous = {(r["db"],int(r["seed"]),r["mode"]): r for r in read(Path("log/sensor-positive/development.csv"))
                if r["tag"] == BASE}
    for arm in (BASE, *ARMS):
        folder = WORK/arm
        if arm in ARMS:
            outputs = [folder/n for n in ("model.onnx","batches.csv","training.csv")]
            cached_tool("id_train", ["continue-gate",arm,20], [BASE_MODEL,*inputs], outputs,
                        lambda stage: tool("id_train","continue-gate",BASE_MODEL,BANKS,arm,stage,20))
            if shared_backbone_digest(model(arm)) != backbone:
                raise ValueError("A frozen backbone parameter changed")
            training.append(dict(arm=arm,steps=20,role_observations=len(read(folder/"batches.csv")),
                                 model_sha256=sha(model(arm)),frozen_backbone_sha256=backbone,
                                 batches_sha256=sha(folder/"batches.csv")))
        path = folder/"development.csv"
        cached_tool("id_train", ["score-continuation"], [model(arm),*bank_inputs("gate",False)], [path],
                    lambda stage: tool("id_train","score-continuation",model(arm),BANKS,stage/path.name))
        rows = read(path)
        index = {(r["db"],int(r["seed"]),r["mode"]):r for r in rows}
        if len(rows) != len(previous) or index.keys() != previous.keys():
            raise ValueError("Development cells differ from baseline")
        if arm == BASE:
            for key, r in index.items():
                if abs(float(r["eer"])-float(previous[key]["eer"])) > 0.0005:
                    raise ValueError(f"Baseline development parity failed at {key}")
            clean = {d:float(index[d,0,"clean"]["eer"]) for d in DBS}
        delta = [100*(float(index[d,0,"clean"]["eer"])-clean[d]) for d in DBS]
        grid.append(dict(arm=arm, primary_pct=mean(100*float(r["eer"]) for r in rows if r["mode"]!="clean"),
                         clean_pct=mean(100*float(index[d,0,"clean"]["eer"]) for d in DBS),
                         clean_mean_delta_pp=mean(delta), clean_max_delta_pp=max(delta), eligible=clean_guard(delta),
                         fvc2002_g40_pct=mean(100*float(index[DBS[1],s,"g40"]["eer"]) for s in DEV)))
        results.extend(dict(arm=arm,**r) for r in rows)
    batch = WORK/"ordinary/batches.csv"
    schedule = read(batch)
    if sha(batch) != sha(WORK/"gate/batches.csv") or len(schedule) != 720:
        raise ValueError("The two native training schedules differ")
    coverage = Counter((r["db"],int(r["role"]),int(r["finger"]),int(r["shot"])) for r in schedule)
    if any(coverage[d,role,finger,shot] != 1 for d in DBS for role in range(3)
           for finger in range(101,111) for shot in range(1,9)):
        raise ValueError("Unbalanced per-role exposure")
    triplets = {}
    for r in schedule:
        key = r["db"],r["step"],r["batch_i"]
        role = int(r["role"])
        if int(r["view"]) != 24 + role:
            raise ValueError("Unexpected training noise view")
        triplets.setdefault(key,{})[role] = r["finger"],r["shot"]
    for group in triplets.values():
        a,p,n = (group[i] for i in range(3))
        if a[0] != p[0] or a == p or a[0] == n[0]:
            raise ValueError("Incorrect genuine/impostor training pair")
    save("development.csv",results)
    save("development-grid.csv",grid)
    save("training-audit.csv",training)
    def rank(r):
        return (not r["eligible"], r["primary_pct"] if r["eligible"] else r["clean_mean_delta_pp"], ARMS.index(r["arm"]))
    best = min(grid[1:], key=rank)
    lock = dict(**best, model_sha256=sha(model(best["arm"])), batch_sha256=sha(batch), final_seeds=list(SEEDS))
    record = REPORT/"selection.json"
    if record.exists() and json.loads(record.read_text()) != lock:
        raise ValueError("Existing development selection differs")
    record.write_text(json.dumps(lock,indent=2)+"\n")
    print(json.dumps(grid), flush=True)


def selected():
    lock = json.loads((REPORT/"selection.json").read_text())
    arm = lock["arm"]
    if arm not in ARMS or lock["final_seeds"] != list(SEEDS) or sha(model(arm)) != lock["model_sha256"]:
        raise ValueError("Locked candidate or evaluation seeds changed")
    return lock, f"ft-{arm}-gate"


def input_audit(seeds=SEEDS, extra_recipes=()):
    seen = set()
    paths = [p for p in ROOT.glob("manifest*.csv") if p.name not in {f"manifest-{s}.csv" for s in seeds}]
    paths += list((ROOT/"id-study/features").glob("*/5119-draw*.csv")) + list((BANKS/"ordinary").glob("*/5119-draw*.csv"))
    for path in [*paths,*extra_recipes]:
        seen.update(r["pixel_seed"] for r in read(path))
    audits = []
    for seed in seeds:
        path = ROOT/f"manifest-{seed}.csv"
        rows = read(path)
        index = {(r["database"],int(r["finger"]),int(r["shot"]),r["condition"]):r for r in rows}
        unique = {r["pixel_seed"] for r in rows if r["condition"] != "mixed"}
        if len(rows) != 1440 or len(index) != 1440 or len(unique) != 1200 or unique & seen:
            raise ValueError(f"Unexpected input coverage or seed reuse for {seed}")
        seen.update(unique)
        for (db,finger,shot,mode),r in index.items():
            if sha(Path(r["path"])) != r["tiff_sha256"]:
                raise ValueError(f"Changed input {r['path']}")
            if mode == "mixed":
                source = NOISE[(finger-101+shot-1+seed)%5]
                if index[db,finger,shot,source]["tiff_sha256"] != r["tiff_sha256"]:
                    raise ValueError("Mixed folder differs from captured TIFF")
        audits.append(dict(seed=seed,files=len(rows),independent_noise_images=len(unique),manifest_sha256=sha(path)))
    return audits


def native_cell(arm, db, seed, mode, prefix="ft-check-", shared_extraction=False):
    if mode != "mixed":
        if shared_extraction:
            tool("capture", "shared-extraction", dll(arm), ROOT/"cache"/arm, mode, seed, db)
        else:
            capture(arm,arm,db,mode,seed)
    tag = prefix+arm
    tool("compare",tag,dll(arm),db,mode,seed,arm)
    row = comparison_row(read(file_for(tag,db,mode,seed)),mode,mode)
    if (row["db"],int(row["seed"]),row["condition"]) != (db,seed,mode):
        raise ValueError("Unexpected input cell in KISA results")
    return dict(arm=arm,**row)


def package():
    baseline()
    lock, candidate = selected()
    checkpoint = model(lock["arm"])
    verify_package(lock["arm"],candidate,checkpoint,REPORT,"ft-check-")


def verify_package(arm, candidate, checkpoint, report_dir, prefix):
    if not dll(candidate).is_file():
        build(candidate,checkpoint,True)
    artifacts = [dict(arm=a,dll_sha256=sha(dll(a)),model_sha256=embedded_model_hash(dll(a),m),
                      runtime_sha256=sha(dll(a).parent/"onnxruntime.dll")) for a,m in ((BASE,BASE_MODEL),(candidate,checkpoint))]
    if artifacts[0]["runtime_sha256"] != artifacts[1]["runtime_sha256"]:
        raise ValueError("Different ONNX runtimes")
    save("artifacts.csv",artifacts,report_dir)
    expected = {(r["db"],int(r["seed"]),r["mode"]):r for r in read(report_dir/"development.csv") if r["arm"]==arm}
    def verify(cell):
        db,seed,mode = cell
        r = native_cell(candidate,db,seed,mode,prefix)
        actual = 100*float(r["eer"])
        predicted = 100*float(expected[db,seed,mode]["eer"])
        if abs(actual-predicted) > .05 or int(r["fail"]) or int(r["asymmetry"]):
            raise ValueError(f"DLL development parity failed for {db} {seed} {mode}")
        return dict(db=db,seed=seed,mode=mode,dll_eer_pct=actual,development_pct=predicted,difference_pp=actual-predicted)
    with ThreadPoolExecutor(2) as pool:
        parity = list(pool.map(verify, [(d,0,"clean") for d in DBS]))
        parity.extend(pool.map(verify, [(DBS[1],s,"g40") for s in DEV]))
    save("native-parity.csv",parity,report_dir)
    tool("id_train","verify-continuation",checkpoint,BANKS,candidate,report_dir/"candidate-feature-parity.csv")


def final():
    package()
    lock, candidate = selected()
    evaluate_pair(candidate,SEEDS,REPORT,"ft-check-")
    report()


def evaluate_pair(candidate, seeds, report_dir, prefix, extra_recipes=(), baseline_arm=BASE, workers=2,
                  shared_extraction=False):
    for seed in seeds:
        tool("capture","id-images",seed,0)
    audits = input_audit(seeds,extra_recipes)
    save("test-inputs.csv",audits,report_dir)
    for arm in (candidate,baseline_arm):
        def score(cell):
            return native_cell(arm,*cell,prefix=prefix,shared_extraction=shared_extraction)
        with ThreadPoolExecutor(workers) as pool:
            rows = list(pool.map(score, [(db,0,"clean") for db in DBS]))
            for seed in seeds:
                rows.extend(pool.map(score, [(db,seed,m) for db in DBS for m in NOISE[:-1]]))
                rows.extend(pool.map(score, [(db,seed,"mixed") for db in DBS]))
                print("KISA complete",arm,seed,flush=True)
        native_table(rows,arm,seeds)
        save(arm+"-native.csv",rows,report_dir)
    if input_audit(seeds,extra_recipes) != audits:
        raise ValueError("Evaluation TIFFs changed during measurement")


def report():
    lock, candidate = selected()
    paired_report(candidate,lock["eligible"],SEEDS,REPORT,"ft-check-")


def paired_report(candidate, eligible, final_seeds, report_dir, prefix, baseline_arm=BASE, shared_extraction=False):
    arms = (baseline_arm,candidate)
    tables = [native_table(read(report_dir/(arm+"-native.csv")),arm,final_seeds) for arm in arms]
    # Check both arms against the same ordered list of distinct captures.
    keys = [(i,j) for i in range(80) for j in range(i+1,80)]
    audited = []
    for arm, table in zip(arms, tables):
        for (db,seed,mode), row in table.items():
            path = file_for(prefix+arm,db,mode,seed,"pairs")
            pairs = [r for r in read(path) if r["enroll_role"]==r["attempt_role"]==mode]
            if [(int(r["i"]),int(r["j"])) for r in pairs] != keys:
                raise ValueError(f"Unexpected DLL pair list: {path}")
            threshold = round(1000*float(row["threshold"]))
            rejects = accepts = failed = asymmetric = 0
            for (i,j), r in zip(keys,pairs):
                score = int(r["forward"])
                genuine = i//8 == j//8
                rejects += genuine and score < threshold
                accepts += not genuine and score >= threshold
                failed += score < 0
                asymmetric += score != int(r["reverse"])
            if (abs((rejects/280+accepts/2880)/2-float(row["eer"])) > 1e-10
                    or failed != int(row["fail"]) or asymmetric != int(row["asymmetry"])):
                raise ValueError(f"Native scores and aggregate differ: {path}")
            audited.append(dict(arm=arm,db=db,seed=seed,mode=mode,pairs=len(keys),threshold_milli=threshold,
                                false_rejects=rejects,false_accepts=accepts,fail=failed,asymmetric=asymmetric))
    save("pair-audit.csv",audited,report_dir)
    for asset in read(report_dir/"artifacts.csv"):
        for audit in read(report_dir/"test-inputs.csv"):
            for db in DBS:
                for mode in NOISE[:-1]:
                    marker = ROOT/"cache"/asset["arm"]/f"{db}_{mode}_{audit['seed']}.bin.id"
                    identity = [asset["dll_sha256"],asset["runtime_sha256"],audit["manifest_sha256"]]
                    actual = marker.read_text().split()
                    if actual != identity and not (shared_extraction and actual == [*identity, "shared-extraction-v1"]):
                        raise ValueError(f"Incorrect template provenance: {marker}")
    totals = []
    for db in (*DBS,"macro"):
        totals.append(paired_metrics(*tables,db,"primary",final_seeds,NOISE))
        totals.append(paired_metrics(*tables,db,"clean",[0],["clean"]))
        totals.extend(paired_metrics(*tables,db,m,final_seeds,[m]) for m in NOISE)
    seeds = [dict(seed=s,**paired_metrics(*tables,"macro","primary",[s],NOISE)) for s in final_seeds]
    primary = next(r for r in totals if (r["db"],r["condition"]) == ("macro","primary"))
    guard = clean_guard([-r["gain_pp"] for r in totals if r["db"] in DBS and r["condition"]=="clean"])
    wins = sum(r["gain_pp"]>0 for r in seeds)
    decision = dict(candidate=candidate, passes=eligible and guard and wins>=4 and primary["gain_pp"]>=.20,
                    clean_guard=guard, wins=wins, **primary)
    save("summary.csv",totals,report_dir)
    save("seeds.csv",seeds,report_dir)
    (report_dir/"decision.json").write_text(json.dumps(decision,indent=2)+"\n")
    print(json.dumps(decision),flush=True)


if __name__ == "__main__":
    stages = {"prepare":prepare, "select":select, "final":final, "report":report}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=stages)
    stages[parser.parse_args().stage]()
