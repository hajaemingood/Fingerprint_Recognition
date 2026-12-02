"""Screen FVC2002 coherence and Gaussian exposure, then verify one KISA DLL."""
import argparse
import json
import shutil
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
from statistics import mean

import gate_finetune as trial
from analysis import DBS, NOISE, ROOT, file_for, native_table, read
from id_report import shared_backbone_digest
from id_study import clean_guard
from publish import embedded_model_hash
from study_cache import cached_tool, fvc2002_inputs
from workflow import BUILD, CMAKE, dll, run, sha, tool

WORK = ROOT / "coherence-exposure"
REPORT = Path("log/coherence-exposure")
BASE = "ft-ordinary-gate"
MODEL = trial.model("ordinary")
DB = DBS[1]
GATES = ("0.18", "0.14", "0.22")
EXPOSURES = (0, 8, 20)
TRAIN_SEEDS = (13001, 13003, 13007)
FINAL_SEEDS = (13217, 13219, 13229, 13241, 13249)
DEV_CELLS = [(0, "clean"), *product(trial.DEV, NOISE[:-1])]
PREFIX = "coherence-exposure-"


def save(name, rows):
    trial.save(name, rows, REPORT)


def lock(name, value):
    path = REPORT / name
    if path.exists() and json.loads(path.read_text()) != value:
        raise ValueError(f"Registered selection changed: {path}")
    path.write_text(json.dumps(value, indent=2) + "\n")


def extract(graph, folder, threshold, seed, mode, inputs):
    arm = "gate:" + threshold
    outputs = [folder / f"{seed}-{mode}{ext}" for ext in (".f32", ".csv")]
    cached_tool("id_features", [arm, seed, mode], [graph, *inputs], outputs,
                lambda stage: tool("id_features", "trial", graph, stage, arm, DB, seed, mode))


def check_baseline():
    artifact = next(r for r in read(trial.REPORT / "artifacts.csv") if r["arm"] == BASE)
    if (sha(dll(BASE)) != artifact["dll_sha256"] or
            embedded_model_hash(dll(BASE), MODEL) != artifact["model_sha256"] or
            sha(dll(BASE).parent / "onnxruntime.dll") != artifact["runtime_sha256"]):
        raise ValueError("Presentation reference does not match its measured experimental DLL")
    if shared_backbone_digest(MODEL) != shared_backbone_digest(trial.BASE_MODEL):
        raise ValueError("Presentation and cached development backbones differ")


def graph_path():
    graph = trial.WORK / "backbone.onnx"
    receipt = json.loads(graph.with_name(graph.name + ".cache.json").read_text())
    if (receipt["outputs"][graph.name] != sha(graph) or
            receipt["identity"]["sources"][trial.BASE_MODEL.as_posix()] != sha(trial.BASE_MODEL)):
        raise ValueError("Development backbone receipt does not match its source")
    return graph


def development_banks(threshold):
    folder = WORK / "banks" / threshold
    target = folder / "gate" / DB
    target.mkdir(parents=True, exist_ok=True)
    source = (trial.BANKS / "gate" / DB if threshold == GATES[0]
              else WORK / "screen" / threshold / DB)
    for seed, mode in DEV_CELLS:
        name = f"{seed}-{mode}.f32"
        shutil.copyfile(source / name, target / name)
    return folder


def inputs_for_score(banks):
    return [
        (banks / "gate" if db == DB else ROOT / "id-study/features") / db / f"{s}-{m}.f32"
        for db in DBS for s, m in DEV_CELLS
    ]


def score(model, banks, output):
    cached_tool("id_train", ["score-continuation"], [model, *inputs_for_score(banks)], [output],
                lambda stage: tool("id_train", "score-continuation", model, banks, stage / output.name))
    rows = read(output)
    index = {(r["db"], int(r["seed"]), r["mode"]): 100 * float(r["eer"]) for r in rows}
    keys = {(db, seed, mode) for db in DBS
            for seed, mode in [*DEV_CELLS, *((s, "mixed") for s in trial.DEV)]}
    if len(rows) != len(keys) or index.keys() != keys:
        raise ValueError("Invalid development coverage")
    return index


def average(index, databases, modes):
    return mean(v for (db, _, mode), v in index.items() if db in databases and mode in modes)


def screen():
    check_baseline()
    graph = graph_path()
    def extract_cell(cell):
        threshold, (seed, mode) = cell
        extract(graph, WORK / "screen" / threshold / DB, threshold, seed, mode, fvc2002_inputs(mode, seed))

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(extract_cell, product(GATES[1:], DEV_CELLS)))
    grid, detail = [], []
    for threshold in GATES:
        banks = development_banks(threshold)
        index = score(MODEL, banks, WORK / "screen" / threshold / "development.csv")
        if threshold == GATES[0]:
            baseline = index
        if any(v != baseline[k] for k, v in index.items() if k[0] != DB):
            raise ValueError("Coherence screen changed another DB")
        conditions = {mode: average(index, (DB,), (mode,)) for mode in ("clean", *NOISE)}
        other = tuple(m for m in NOISE if m != "g40")
        clean_delta = conditions["clean"] - baseline[DB, 0, "clean"]
        other_delta = average(index, (DB,), other) - average(baseline, (DB,), other)
        g40_gain = average(baseline, (DB,), ("g40",)) - conditions["g40"]
        eligible = threshold == GATES[0] or (
            clean_guard([0, clean_delta, 0]) and other_delta <= 0 and g40_gain > 0)
        grid.append(dict(threshold=threshold, eligible=eligible, g40_gain_pp=g40_gain,
                         other_noise_delta_pp=other_delta, clean_delta_pp=clean_delta,
                         **{f"{m}_pct": v for m, v in conditions.items()}))
        detail.extend(dict(threshold=threshold, db=db, seed=seed, mode=mode, eer_pct=eer)
                      for (db, seed, mode), eer in index.items())
    best = max((r for r in grid if r["eligible"]), key=lambda r: r["g40_gain_pp"])
    save("coherence-development.csv", detail)
    save("coherence-grid.csv", grid)
    lock("coherence-selection.json", best)
    print("Coherence selection:", json.dumps(best), flush=True)


def training_banks(threshold):
    banks = WORK / "banks" / threshold
    graph = graph_path()
    originals = fvc2002_inputs("clean", 0)
    exposures = WORK / "exposures" / threshold
    gated = banks / "gate" / DB
    cells = [(exposures, s, m) for s, m in product(TRAIN_SEEDS, ("train-g5", "train-g40"))]
    for view in trial.VIEWS:
        stem = "5119-" + view
        if threshold == GATES[0]:
            for ext in (".csv", ".f32"):
                name = stem + ext
                shutil.copyfile(trial.BANKS / "gate" / DB / name, gated / name)
        else:
            cells.append((gated, 5119, view))
        for db in (DBS[0], DBS[2]):
            dest = banks / "ordinary" / db
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(trial.BANKS / "ordinary" / db / (stem + ".f32"), dest / (stem + ".f32"))
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda c: extract(graph, c[0], threshold, c[1], c[2], originals), cells))
    recipes = sorted(exposures.glob("*.csv"))
    previous = list(ROOT.glob("manifest*.csv")) + list(trial.BANKS.glob("ordinary/*/*.csv"))
    previous += list((ROOT / "gaussian-mining/strong").glob("*.csv"))
    seen = {r["pixel_seed"] for p in previous for r in read(p)}
    audits = []
    for path in recipes:
        rows = read(path)
        keys = {r["pixel_seed"] for r in rows}
        strength = path.stem.split("g")[-1]
        if (len(rows) != 80 or len(keys) != 80 or keys & seen or
                {(r["kind"], r["strength"]) for r in rows} != {("0", strength)}):
            raise ValueError(f"Invalid training noise in {path}")
        seen.update(keys)
        audits.append(dict(file=path.name, images=len(rows), recipe_sha256=sha(path),
                           feature_sha256=sha(path.with_suffix(".f32"))))
    if len(audits) != 6:
        raise ValueError("Expected three weak and three strong training views")
    save("training-inputs.csv", audits)
    return banks, exposures, recipes


def train():
    check_baseline()
    threshold = json.loads((REPORT / "coherence-selection.json").read_text())["threshold"]
    banks, exposures, recipes = training_banks(threshold)
    inputs = inputs_for_score(banks) + sorted(banks.glob("*/*/*-draw*.f32"))
    inputs += [p.with_suffix(".f32") for p in recipes]
    baseline = score(MODEL, WORK / "banks" / GATES[0], WORK / "screen" / GATES[0] / "development.csv")
    grid, details, audits = [], [], []
    backbone = shared_backbone_digest(MODEL)
    for arm in ("coherence-only", *EXPOSURES):
        folder = WORK / "training" / str(arm)
        model = MODEL
        if arm in EXPOSURES:
            outputs = [folder / name for name in ("model.onnx", "training.csv", "batches.csv")]
            cached_tool("id_train", ["gaussian-exposure", arm], [MODEL, *inputs], outputs,
                        lambda stage: tool("id_train", "gaussian-exposure", MODEL, banks, exposures, arm, stage))
            model, _, batch_file = outputs
            if shared_backbone_digest(model) != backbone:
                raise ValueError("A frozen backbone parameter changed")
            schedule = read(batch_file)
            identity = [{k: v for k, v in r.items() if k != "view"} for r in schedule]
            if arm == 0:
                control = schedule
            if (len(schedule) != 720 or len(control) != 720 or
                    identity != [{k: v for k, v in r.items() if k != "view"} for r in control]):
                raise ValueError("Training triplets differed by arm")
            changes = [(a, b) for a, b in zip(control, schedule) if a != b]
            if len(changes) != arm * 3 or any(
                b["db"] != DB or b["batch_i"] != "3" or int(b["view"]) != -TRAIN_SEEDS[int(b["role"])]
                for a, b in changes
            ):
                raise ValueError("A protected training exposure changed")
            counts = Counter(int(r["view"]) for r in schedule if r["db"] == DB)
            if (counts[0], sum(counts[s] for s in TRAIN_SEEDS), sum(counts[-s] for s in TRAIN_SEEDS)) != (60, 60, arm*3):
                raise ValueError("Wrong clean, weak or strong exposure counts")
            audits.append(dict(arm=arm, clean_triplets=20, weak_triplets=20, mixed_triplets=40-arm,
                               strong_triplets=arm, batch_sha256=sha(batch_file), backbone_sha256=backbone))
        index = score(model, banks, folder / "development.csv")
        delta = [index[d, 0, "clean"] - baseline[d, 0, "clean"] for d in DBS]
        grid.append(dict(arm=arm, model=str(model.as_posix()), model_sha256=sha(model),
                         primary_pct=average(index, DBS, NOISE), eligible=clean_guard(delta),
                         clean_pct=average(index, DBS, ("clean",)), clean_delta_pp=mean(delta),
                         fvc2002_g40_pct=average(index, (DB,), ("g40",))))
        details.extend(dict(arm=arm, db=db, seed=s, mode=m, eer_pct=eer)
                       for (db, s, m), eer in index.items())
    save("exposure-development.csv", details)
    save("exposure-grid.csv", grid)
    save("batch-audit.csv", audits)
    eligible = [r for r in grid if r["eligible"] and (threshold != GATES[0] or r["arm"] != "coherence-only")]
    if not eligible:
        lock("decision.json", dict(passes=False, reason="No changed development candidate met the clean guard"))
        return
    best = min(eligible, key=lambda r: (r["primary_pct"], r["fvc2002_g40_pct"]))
    lock("selection.json", dict(**best, threshold=threshold, final_seeds=list(FINAL_SEEDS)))
    print("Final selection:", json.dumps(best), flush=True)


def fixed_threshold_errors(candidate):
    tables = {a: native_table(read(REPORT / (a + "-native.csv")), a, FINAL_SEEDS) for a in (BASE, candidate)}
    rows = []
    for seed, mode in [(0, "clean"), *product(FINAL_SEEDS, NOISE)]:
        key = DB, seed, mode
        common = round(1000 * float(tables[BASE][key]["threshold"]))
        for arm, table in tables.items():
            pairs = [r for r in read(file_for(PREFIX + arm, DB, mode, seed, "pairs"))
                     if r["enroll_role"] == r["attempt_role"] == mode]
            counts = Counter()
            for pair in pairs:
                own = int(pair["i"]) // 8 == int(pair["j"]) // 8
                accepted = int(pair["forward"]) >= common
                counts["fn"] += own and not accepted
                counts["fp"] += not own and accepted
            rows.append(dict(arm=arm, seed=seed, mode=mode, threshold_milli=common,
                             eer_pct=100 * float(table[key]["eer"]), genuine=280, impostor=2880,
                             false_rejects=counts["fn"], false_accepts=counts["fp"]))
    save("fvc2002-fixed-threshold.csv", rows)


def final():
    check_baseline()
    if not (REPORT / "selection.json").exists():
        return
    selection = json.loads((REPORT / "selection.json").read_text())
    model = Path(selection["model"])
    if sha(model) != selection["model_sha256"] or selection["final_seeds"] != list(FINAL_SEEDS):
        raise ValueError("Registered final model or seeds changed")
    arm = selection["arm"]
    candidate = "coherence-" + selection["threshold"].replace(".", "") + "-exposure-" + str(arm) + "-gate"
    if not dll(candidate).exists():
        run("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "tools/noisy_kisa/build-candidate.ps1",
            "-Name", candidate, "-Model", model, "-Center", "-Sensor", "-Filter", "coherence",
            "-CoherenceThreshold", selection["threshold"])
    assets = [dict(arm=tag, dll_sha256=sha(dll(tag)), model_sha256=embedded_model_hash(dll(tag), path),
                   runtime_sha256=sha(dll(tag).parent / "onnxruntime.dll"))
              for tag, path in ((BASE, MODEL), (candidate, model))]
    if assets[0]["runtime_sha256"] != assets[1]["runtime_sha256"]:
        raise ValueError("ONNX Runtime versions differ")
    lock("final-package.json", dict(assets=assets, threshold=selection["threshold"]))
    save("artifacts.csv", assets)
    recipes = tuple((WORK / "exposures" / selection["threshold"]).glob("*.csv"))
    run(CMAKE, "--build", BUILD, "--target", "noisy_capture", "--parallel", 3)
    trial.evaluate_pair(candidate, FINAL_SEEDS, REPORT, PREFIX, recipes, baseline_arm=BASE, workers=4,
                        shared_extraction=True)
    trial.paired_report(candidate, selection["eligible"], FINAL_SEEDS, REPORT, PREFIX, baseline_arm=BASE,
                        shared_extraction=True)
    fixed_threshold_errors(candidate)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("screen", "train", "final", "all"))
    stage = parser.parse_args().stage
    REPORT.mkdir(parents=True, exist_ok=True)
    if stage in ("screen", "train", "all"):
        run(CMAKE, "--build", BUILD, "--target", "noisy_id_features", "noisy_id_train", "--parallel", 3)
    if stage in ("screen", "all"):
        screen()
    if stage in ("train", "all"):
        train()
    if stage in ("final", "all"):
        final()
