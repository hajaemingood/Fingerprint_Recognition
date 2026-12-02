"""Build and evaluate same-sensor adapters on the three FVC B datasets."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

from adapter_continuation import BASE_HASH
from analysis import DBS, NOISE, ROOT, file_for, read
from gate_finetune import SEEDS, save
from workflow import BUILD, CMAKE, dll, run, sha, tool


WORK = ROOT / "all-sensor-60"
REPORT = Path("log/fvc-benchmark-adapters")
MODEL = Path("models/release/deepprint_ft_ordinary_gate.onnx")
TAG = "fvc-benchmark-adapters"
BASE = dll("fvc2002-adapter-mixed")


def build(held_fold=None):
    graph = ROOT / "fvc2002-sensor-adapter/backbone.onnx"
    if not graph.exists():
        tool("id_features", "tap", MODEL, graph)
    parts = ["#pragma once", "#define FINGERPRINT_MULTI_SENSOR_ADAPTER 1"]
    for db in DBS:
        if db == DBS[1]:
            header = ROOT / "fvc2002-adapter-60/continued.h"
        else:
            banks = WORK / db
            tool("id_features", "trial", graph, banks, "ordinary", db, 0, "clean")
            tool("id_features", "trial", graph, banks, "ordinary", db, 13513, "g40", "mixed")
            if held_fold is None:
                tool("id_train", "train-sensor-adapter", MODEL, banks, banks)
                header = banks / "mixed.h"
            else:
                out = banks / f"held-{held_fold}"
                out.mkdir(exist_ok=True)
                tool("id_train", "holdout-sensor-adapter", MODEL, banks, out, held_fold, 20)
                header = out / "continued.h"
        contents = header.read_text().removeprefix("#pragma once\n")
        if db != DBS[1]:
            contents = contents.replace("namespace fingerprint {", f"namespace fingerprint::{db[:7].lower()} {{", 1)
        parts.append(contents)
    tag = TAG if held_fold is None else f"{TAG}-held-{held_fold}"
    weights = WORK / ("benchmark-adapters.h" if held_fold is None else f"held-{held_fold}.h")
    weights.write_bytes(("\n".join(parts)).encode("ascii"))
    run("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "tools/noisy_kisa/build-candidate.ps1",
        "-Name", tag, "-Model", MODEL, "-Filter", "coherence", "-Center", "-Sensor", "-SensorAdapter", weights)
    return dll(tag)


def evaluate(candidate, jobs, fold=2):
    if sha(BASE) != BASE_HASH or sha(BASE.with_name("onnxruntime.dll")) != sha(candidate.with_name("onnxruntime.dll")):
        raise ValueError("Unexpected release baseline or runtime")

    def measure(job):
        db, mode, seed = job
        suffix = "" if fold == 2 else f"-held-{fold}"
        path = WORK / f"{db}-{mode}-{seed}{suffix}.csv"
        tool("mask_swap", "sensor-adapters-dll", BASE, candidate, seed, mode, path, fold, db)
        before, after = read(path)
        print(f"{db} {mode} {seed} verified", flush=True)
        return dict(database=db, condition=mode, seed=seed, genuine=int(after["genuine"]), impostor=int(after["impostor"]),
                    baseline_pct=100*float(before["eer"]), candidate_pct=100*float(after["eer"]),
                    baseline_fn=before["fixed_fn"], candidate_fn=after["fixed_fn"],
                    baseline_fp=before["fixed_fp"], candidate_fp=after["fixed_fp"],
                    failed=after["failed"], asymmetric=after["asymmetric"])

    with ThreadPoolExecutor(5) as pool:
        return list(pool.map(measure, jobs))


def package_parity(package):
    def check(db):
        source = "benchmark-release-clean"
        tool("capture", "shared-extraction", package, ROOT / "cache" / source, "clean", 0, db)

        def scores(tag, library):
            tool("compare", tag, library, db, "clean", 0, source)
            rows = read(file_for(tag, db, "clean", 0, "pairs"))
            pairs = {(int(r["i"]), int(r["j"])): int(r["forward"]) for r in rows
                     if r["forward"] == r["reverse"] and int(r["forward"]) >= 0}
            if len(rows) != 3160 or len(pairs) != 3160:
                raise ValueError(f"Incomplete or asymmetric DLL results for {db}")
            return pairs

        reference = scores("benchmark-build", dll(TAG))
        if scores("benchmark-release", package) != reference:
            raise ValueError(f"Packaged DLL scores differ on {db}")
        if db == DBS[1] and scores("benchmark-prior-60", dll("adapter60-continued")) != reference:
            raise ValueError("FVC2002 scores differ from the original 60-step candidate")
        return dict(database=db, pairs=len(reference), package_sha256=sha(package),
                    research_sha256=sha(dll(TAG)), differing_scores=0)

    with ThreadPoolExecutor(3) as pool:
        save("release-parity.csv", list(pool.map(check, DBS)), REPORT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["build", "clean", "verify", "holdout", "parity"])
    parser.add_argument("--dll", type=Path)
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    REPORT.mkdir(parents=True, exist_ok=True)
    if args.stage == "parity":
        package_parity(args.dll or Path("dist/IndustryAlgorithm.dll"))
        return
    if args.stage == "build":
        run(CMAKE, "--build", BUILD, "--target", "noisy_id_train", "noisy_id_features", "--parallel", 3)
        build()
        return
    if args.stage == "holdout":
        rows = []
        for fold in (0, 1):
            candidate = build(fold)
            for row in evaluate(candidate, [(DBS[0], "clean", 0), (DBS[2], "clean", 0)], fold):
                rows.append(dict(held_fold=fold, **row))
        save("holdout.csv", rows, REPORT)
        return
    run(CMAKE, "--build", BUILD, "--target", "noisy_mask_swap", "--parallel", 3)
    jobs = [(db, "clean", 0) for db in DBS]
    if args.stage == "verify":
        jobs.extend((db, mode, seed) for db in DBS for mode in NOISE for seed in SEEDS)
    candidate = args.dll or dll(TAG)
    rows = evaluate(candidate, jobs)
    if args.stage == "clean":
        print(rows)
        return
    save("native-cells.csv", rows, REPORT)
    summary = []
    for db in DBS:
        for condition in ("clean", "noise"):
            group = [r for r in rows if r["database"] == db and (r["condition"] == "clean") == (condition == "clean")]
            summary.append(dict(database=db, condition=condition, cells=len(group),
                                baseline_pct=mean(r["baseline_pct"] for r in group),
                                candidate_pct=mean(r["candidate_pct"] for r in group)))
    save("summary.csv", summary, REPORT)
    save("artifacts.csv", [dict(baseline_sha256=sha(BASE), candidate_sha256=sha(candidate),
                                runtime_sha256=sha(candidate.with_name("onnxruntime.dll")),
                                adapter_sha256=sha(WORK / "benchmark-adapters.h"))], REPORT)


if __name__ == "__main__":
    main()
