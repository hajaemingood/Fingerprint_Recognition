"""Evaluate conditional FVC2002 median filtering on IDs excluded from development."""
import argparse
import json
import math
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

from analysis import DBS, ROOT, file_for, read
from gate_finetune import input_audit as trial_audit, save as write
from publish import embedded_model_hash
from study_cache import cached_tool, fvc2002_inputs
from workflow import BUILD, CMAKE, ONNX, dll, run, sha, tool

DB = DBS[1]
REPORT = Path("log/fvc2002-held-gate")
WORK = ROOT / "held-median"
BASE = "coherence-exposure-ft-ordinary-gate"
DEV = (13217, 13219, 13229, 13241, 13249)
TEST = (13411, 13417)
FULL = (13513, 13523, 13537, 13553, 13567)
WEAK = ("g5", "g20")
BASE_SHA = "a2b34f4d8c588288fb4b6579ca35db18b988cea88b26372d7e60bef11f817ffb"


def save(name, rows):
    write(name, rows, REPORT)


def pairs(mode, seed):
    rows = read(file_for(BASE, DB, mode, seed, "pairs"))
    subset = [r for r in rows if r["enroll_role"] == r["attempt_role"] == mode]
    index = {(int(r["i"]), int(r["j"])): r for r in subset}
    if len(subset) != 3160 or index.keys() != {(i, j) for i in range(80) for j in range(i+1, 80)}:
        raise ValueError("Incomplete diagnostic pairs")
    development = {(i, j): r for (i, j), r in index.items() if j < 32}
    counts = [Counter(int(r["forward"]) for (i, j), r in development.items() if (i//8 == j//8) == same)
              for same in (True, False)]
    n_own, n_other = (sum(c.values()) for c in counts)
    best = .5, 1001
    own = other = 0
    for t in sorted(counts[0].keys() | counts[1].keys(), reverse=True):
        own += counts[0][t]
        other += counts[1][t]
        f, n = other/n_other, (n_own-own)/n_own
        current = (f+n)/2, t
        if f == n:
            return t, development
        if f > n:
            return (current if current[0] < best[0] else best)[1], development
        best = current
    raise ValueError("No development EER crossing")


def dev_file(seed, mode):
    return (f"gate-area-{seed}.csv" if mode in ("clean", "g40")
            else f"residual-{mode}-{seed}.csv")


def freeze():
    cells = [(0, "clean"), *((s, m) for s in DEV for m in (*WEAK, "g40"))]
    banks = {}
    for seed, mode in cells:
        path = REPORT / dev_file(seed, mode)
        if not path.is_file() or "median_residual" not in read(path)[0]:
            tool("mask_swap", "gate-area", seed, mode, path)
        bank = read(path)
        if len(bank) != 80 or [int(r["index"]) for r in bank] != list(range(80)):
            raise ValueError(f"Incomplete diagnostic image measurements: {path}")
        banks[seed, mode] = bank[:32]
    weak_max = max(float(r["median_residual"]) for (_, m), rows in banks.items() if m != "g40" for r in rows)
    strong_min = min(float(r["median_residual"]) for (_, m), rows in banks.items() if m == "g40" for r in rows)
    if weak_max >= strong_min:
        raise ValueError("Development clean/weak and strong residuals overlap")
    cutoff = (weak_max + strong_min) / 2
    clean_t, clean = pairs("clean", 0)
    observations = []
    for seed in DEV:
        noisy_t, noisy = pairs("g40", seed)
        for (i, j), a in clean.items():
            if i >= 32 or i // 8 != j // 8 or int(a["forward"]) < clean_t:
                continue
            b = noisy[i, j]
            gate_delta = mean(float(banks[seed, "g40"][k]["gate_fraction"])
                              - float(banks[0, "clean"][k]["gate_fraction"]) for k in (i, j))
            observations.append(dict(seed=seed, finger=101+i//8, enroll_shot=1+i%8, attempt_shot=1+j%8,
                                     clean_score=a["forward"], noisy_score=b["forward"],
                                     clean_threshold=clean_t, noisy_threshold=noisy_t,
                                     group="lost" if int(b["forward"]) < noisy_t else "retained",
                                     texture_delta=float(b["texture"])-float(a["texture"]),
                                     minutiae_delta=float(b["minutiae"])-float(a["minutiae"]),
                                     gate_fraction_delta=gate_delta))
    save("genuine-diagnosis.csv", observations)
    summary = []
    for group in ("lost", "retained"):
        rows = [r for r in observations if r["group"] == group]
        summary.append(dict(group=group, pair_seed_observations=len(rows), **{
            k: mean(r[k] for r in rows) for k in ("texture_delta", "minutiae_delta", "gate_fraction_delta")}))
    save("diagnosis-summary.csv", summary)
    if sha(ONNX) != BASE_SHA:
        raise ValueError("Pretrained checkpoint mismatch")
    record = dict(cutoff=cutoff, development_weak_max=weak_max, development_strong_min=strong_min,
                  development_ids=list(range(101,105)), held_id_splits=[list(range(105,108)), list(range(108,111))],
                  development_seeds=list(DEV), held_seeds=list(TEST), checkpoint_sha256=BASE_SHA,
                  conditions=["clean", *WEAK, "g40"])
    path = REPORT / "selection.json"
    if path.exists() and json.loads(path.read_text()) != record:
        raise ValueError("Frozen held evaluation selection changed")
    path.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record), flush=True)


def evaluate():
    selection = json.loads((REPORT / "selection.json").read_text())
    cutoff = selection["cutoff"]
    if sha(ONNX) != selection["checkpoint_sha256"] or not math.isfinite(cutoff):
        raise ValueError("Invalid held evaluation configuration")
    graph = WORK / "pretrained-gate.onnx"
    cached_tool("mask_swap", ["gate"], [ONNX], [graph],
                lambda stage: tool("mask_swap", "gate", ONNX, stage / graph.name))
    all_seeds = set()
    for seed in TEST:
        tool("capture", "id-images", seed, 0)
        manifest = ROOT / f"manifest-{seed}.csv"
        for row in read(manifest):
            if row["condition"] != "mixed":
                key = row["pixel_seed"]
                if key in all_seeds:
                    raise ValueError("Repeated held pixel seed")
                all_seeds.add(key)
    historical = [ROOT / f"manifest-{seed}.csv" for seed in DEV]
    if any(row["pixel_seed"] in all_seeds for path in historical for row in read(path)):
        raise ValueError("Held noise overlaps diagnostic noise")
    cells = [(0, "clean"), *((s, m) for s in TEST for m in (*WEAK, "g40"))]
    def measure(cell):
        seed, mode = cell
        path = WORK / f"{seed}-{mode}.csv"
        inputs = fvc2002_inputs(mode, seed)
        if seed:
            expected = {r["path"]:r["tiff_sha256"] for r in read(inputs[0])
                        if r["database"] == DB and r["condition"] == mode}
        else:
            expected = {r["path"]:r["tiff_sha256"] for r in read(inputs[0]) if r["database"] == DB}
        indexed = {Path(p): digest for p, digest in expected.items()}
        if len(indexed) != 80 or any(sha(p) != indexed[p] for p in inputs[1:]):
            raise ValueError("Input TIFF hash mismatch")
        options = ["held-median", seed, mode, cutoff]
        cached_tool("mask_swap", options, [graph, *inputs], [path],
                    lambda stage: tool("mask_swap", "held-median", graph, seed, mode, cutoff, stage / path.name))
        rows = read(path)
        if len(rows) != 4:
            raise ValueError("Missing held comparison")
        print(f"Held complete {seed} {mode}", flush=True)
        return rows
    with ThreadPoolExecutor(4) as pool:
        rows = [r for batch in pool.map(measure, cells) for r in batch]
    save("held-cells.csv", rows)
    summary = []
    for mode in selection["conditions"]:
        arms = [[r for r in rows if r["mode"] == mode and int(r["arm"]) == arm] for arm in (0, 1)]
        a, b = [mean(100 * float(r["eer"]) for r in arm) for arm in arms]
        row = dict(mode=mode, baseline_pct=a, candidate_pct=b, gain_pp=a-b,
                   triggered=sum(int(r["triggered"]) for r in arms[1]))
        for name, arm in zip(("baseline", "candidate"), arms):
            for metric in ("fixed_fn", "fixed_fp"):
                row[name+"_"+metric] = sum(int(r[metric]) for r in arm)
        summary.append(row)
    save("held-summary.csv", summary)
    strong = [r for r in rows if r["mode"] == "g40"]
    split_wins = 0
    for split in ("0", "1"):
        a, b = [mean(float(r["eer"]) for r in strong if r["split"] == split and r["arm"] == str(arm))
                for arm in (0, 1)]
        split_wins += b < a
    decision = dict(qualifies_for_dll=split_wins == 2 and all(r["gain_pp"] >= -1e-10 for r in summary[:-1]),
                    strong_split_wins=split_wins, strong_mean_gain_pp=summary[-1]["gain_pp"])
    (REPORT / "decision.json").write_text(json.dumps(decision, indent=2) + "\n")
    print(json.dumps(decision), flush=True)


def verify_dll():
    decision = json.loads((REPORT / "decision.json").read_text())
    if not decision["qualifies_for_dll"]:
        print("Held candidate did not qualify for native verification", flush=True)
        return
    selection = json.loads((REPORT / "selection.json").read_text())
    graph = WORK / "pretrained-gate.onnx"
    tags = ("held-median-baseline", "held-median-candidate")
    assets = []
    for arm, tag in enumerate(tags):
        if not dll(tag).is_file():
            args = ["-MedianCutoff", str(selection["cutoff"])] if arm else []
            run("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                "tools/noisy_kisa/build-candidate.ps1", "-Name", tag, "-Model", graph,
                "-Filter", "coherence", "-Center", "-Sensor", *args)
        path = dll(tag)
        assets.append(dict(arm=tag, dll_sha256=sha(path), graph_sha256=embedded_model_hash(path, graph),
                           runtime_sha256=sha(path.parent / "onnxruntime.dll")))
    if len({r["runtime_sha256"] for r in assets}) != 1:
        raise ValueError("Native runtime differs between arms")
    save("dll-artifacts.csv", assets)
    expected = {(r["seed"], r["mode"], r["split"], r["arm"]): r for r in read(REPORT / "held-cells.csv")}
    cells = [(0, "clean"), *((s, m) for s in TEST for m in (*WEAK, "g40"))]
    binaries = [p for tag in tags for p in (dll(tag), dll(tag).parent / "onnxruntime.dll")]

    def measure(cell):
        seed, mode = cell
        path = WORK / f"native-{seed}-{mode}.csv"
        args = [dll(tag) for tag in tags]
        cached_tool("mask_swap", ["held-median-dll", seed, mode], [*binaries, *fvc2002_inputs(mode, seed)],
                    [path], lambda stage: tool("mask_swap", "held-median-dll", *args, seed, mode, stage / path.name))
        rows = read(path)
        if len(rows) != 4:
            raise ValueError("Missing native cells")
        fields = ("genuine", "impostor", "eer", "threshold", "fixed_fn", "fixed_fp")
        for r in rows:
            key = r["seed"], r["mode"], r["split"], r["arm"]
            if any(r[k] != expected[key][k] for k in fields) or r["failed"] != "0" or r["asymmetric"] != "0":
                raise ValueError(f"Native comparison differs from development at {key}")
        print(f"Native held complete {seed} {mode}", flush=True)
        return rows

    with ThreadPoolExecutor(4) as pool:
        rows = [r for batch in pool.map(measure, cells) for r in batch]
    save("dll-cells.csv", rows)


def check_presentation(full=False, variant=None):
    selection = json.loads((REPORT / "selection.json").read_text())
    graph = Path("models/release/deepprint_ft_ordinary_gate.onnx")
    baseline = Path("dist/IndustryAlgorithm.dll")
    tag = f"held-median-{variant}" if variant else "held-median-presentation-candidate"
    if variant or not dll(tag).is_file():
        switches = {"ridge-guard": ["-MedianRidgeGuard"],
                    "directional": ["-DirectionalDenoising"],
                    "mask-support": ["-MaskSpatialSupport"]}
        median_args = [] if variant == "mask-support" else ["-MedianCutoff", str(selection["cutoff"])]
        run("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
            "tools/noisy_kisa/build-candidate.ps1", "-Name", tag, "-Model", graph, "-Filter", "coherence",
            "-Center", "-Sensor", *median_args, *switches.get(variant, []))
    binaries = (baseline, dll(tag))
    assets = [
        dict(arm=arm, dll_sha256=sha(path), model_sha256=embedded_model_hash(path, graph),
             runtime_sha256=sha(path.parent / "onnxruntime.dll"))
        for arm, path in zip(("presentation", tag), binaries)
    ]
    if len({r["runtime_sha256"] for r in assets}) != 1:
        raise ValueError("Presentation runtime differs between arms")
    label = variant or ("full-presentation" if full else "presentation")
    if full:
        if not variant and assets != read(REPORT / "presentation-artifacts.csv"):
            raise ValueError("The locked presentation or candidate package changed")
        expected_inputs = read(REPORT / "full-presentation-inputs.csv") if variant else None
        for seed in FULL:
            tool("capture", "id-images", seed, 0)
        inputs = trial_audit(FULL)
        if expected_inputs is not None and [{k: str(v) for k, v in row.items()} for row in inputs] != expected_inputs:
            raise ValueError("Candidate inputs differ from the previous full presentation evaluation")
        save(f"{label}-inputs.csv", inputs)
        if variant:
            save(f"{label}-artifacts.csv", assets)
    else:
        save("presentation-artifacts.csv", assets)
    cells = ([(0, "clean"), *((s, m) for s in FULL for m in ("g40", "mixed"))]
             if full else [(0, "clean"), *((s, "g40") for s in TEST)])

    def measure(cell):
        seed, mode = cell
        path = WORK / f"{label}-{seed}-{mode}.csv"
        inputs = [p for binary in binaries for p in (binary, binary.parent / "onnxruntime.dll")]
        action = "full-median-dll" if full else "held-median-dll"
        cached_tool("mask_swap", [action, seed, mode], [*inputs, *fvc2002_inputs(mode, seed)],
                    [path], lambda stage: tool("mask_swap", action, *binaries, seed, mode, stage / path.name))
        rows = read(path)
        if len(rows) != (6 if full else 4) or any(r["failed"] != "0" or r["asymmetric"] != "0" for r in rows):
            raise ValueError("Incomplete presentation check")
        print(f"Presentation check complete {seed} {mode}", flush=True)
        return rows

    with ThreadPoolExecutor(4 if full else 3) as pool:
        rows = [r for batch in pool.map(measure, cells) for r in batch]
    if full:
        save(f"{label}-cells.csv", rows)
        summary = []
        for mode in ("clean", "g40", "mixed"):
            for split, group in (("2", "all"), ("0", "105-107"), ("1", "108-110")):
                a, b = ([r for r in rows if r["mode"] == mode and r["split"] == split and r["arm"] == arm]
                        for arm in ("0", "1"))
                base, candidate = (mean(100 * float(r["eer"]) for r in arm) for arm in (a, b))
                summary.append(dict(condition=mode, group=group, baseline_pct=base, candidate_pct=candidate,
                                    gain_pp=base-candidate, seed_wins=sum(float(y["eer"]) < float(x["eer"]) for x,y in zip(a,b)),
                                    seeds=len(a), genuine=sum(int(r["genuine"]) for r in a),
                                    impostor=sum(int(r["impostor"]) for r in a),
                                    baseline_fixed_fn=sum(int(r["fixed_fn"]) for r in a),
                                    baseline_fixed_fp=sum(int(r["fixed_fp"]) for r in a),
                                    candidate_fixed_fn=sum(int(r["fixed_fn"]) for r in b),
                                    candidate_fixed_fp=sum(int(r["fixed_fp"]) for r in b)))
        save(f"{label}-summary.csv", summary)
    else:
        save("presentation-cells.csv", rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    variants = ("ridge-guard", "directional", "mask-support")
    parser.add_argument("stage", choices=("freeze", "evaluate", "native", "presentation", "full-presentation", *variants, "all"))
    stage = parser.parse_args().stage
    REPORT.mkdir(exist_ok=True, parents=True)
    run(CMAKE, "--build", BUILD, "--target", "noisy_mask_swap", "--parallel", 3)
    if stage in variants:
        run(CMAKE, "--build", BUILD, "--target", "noisy_capture", "--parallel", 3)
    if stage in ("freeze", "all"):
        freeze()
    if stage in ("evaluate", "all"):
        evaluate()
    if stage in ("native", "all"):
        verify_dll()
    if stage in ("presentation", "full-presentation", *variants):
        check_presentation(full=stage != "presentation", variant=stage if stage in variants else None)
