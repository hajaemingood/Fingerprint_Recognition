"""Train and compare projection updates on two complementary FVC2002 ID splits."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby
from pathlib import Path
from statistics import mean

from analysis import DBS, ROOT, read
from gate_finetune import save
from publish import embedded_model_hash
from study_cache import cached_tool
from workflow import BUILD, CMAKE, ONNX, dll, run, sha, tool


BASE_SHA = "a2b34f4d8c588288fb4b6579ca35db18b988cea88b26372d7e60bef11f817ffb"
SEEDS = (13513, 13523)
WORK = ROOT / "fvc2002-clean-tuning"
REPORT = Path("log/fvc2002-clean-tuning")


def main(native=False):
    if sha(ONNX) != BASE_SHA:
        raise ValueError("The expected pre-FVC TexMinu checkpoint is required")
    run(CMAKE, "--build", BUILD, "--target", "noisy_id_train", "noisy_id_features",
        "noisy_mask_swap", "noisy_capture", "--parallel", 3)
    WORK.mkdir(parents=True, exist_ok=True)
    REPORT.mkdir(parents=True, exist_ok=True)
    for seed in SEEDS:
        tool("capture", "id-images", seed, 0)
    graph = WORK / "gated-backbone.onnx"
    if not graph.is_file():
        gated = WORK / "gated.onnx"
        tool("mask_swap", "gate", ONNX, gated)
        tool("id_features", "tap", gated, graph)

    banks = WORK / "banks"
    jobs = [(db, 0, ("clean",)) for db in DBS]
    jobs.extend((DBS[1], seed, ("g40", "mixed")) for seed in SEEDS)

    def extract(job):
        db, seed, modes = job
        tool("id_features", "trial", graph, banks / db, "gate" if db == DBS[1] else "ordinary",
             db, seed, *modes)

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(extract, jobs))
    exports = WORK / "models"
    cells = (exports / "export-replay.csv") if native else (REPORT / "cells.csv")
    if native:
        checkpoints = [exports / f"hard-fold-{fold}.onnx" for fold in range(2)]
        cached_tool("id_train", ["tune-clean-fvc2002", "export"], [ONNX, *sorted(banks.glob("*/*.f32"))],
                    [cells, *checkpoints],
                    lambda stage: tool("id_train", "tune-clean-fvc2002", ONNX, banks, stage / cells.name, stage))
    else:
        tool("id_train", "tune-clean-fvc2002", ONNX, banks, cells)
    rows = read(cells)
    if len(rows) != 2 * 3 * 7 or any(
        (int(row["genuine"]), int(row["impostor"])) !=
        ((140, 640) if row["database"] == DBS[1] else (280, 2880)) for row in rows
    ):
        raise ValueError("Unexpected evaluation coverage")
    if native:
        if rows != read(REPORT / "cells.csv"):
            raise ValueError("Export replay changed the previous feature scores")
        verify_native(rows, exports, jobs)
        return
    summarize(rows, "summary.csv")


def summarize(rows, filename):
    def group(row):
        return row["database"], row["condition"], row["arm"]

    summary = []
    for (database, condition, arm), entries in groupby(sorted(rows, key=group), key=group):
        entries = list(entries)
        summary.append(dict(database=database, condition=condition, arm=arm, cells=len(entries),
                            mean_eer_pct=mean(float(row["eer_pct"]) for row in entries),
                            fixed_fn=sum(int(row["fixed_fn"]) for row in entries),
                            fixed_fp=sum(int(row["fixed_fp"]) for row in entries)))
    save(filename, summary, REPORT)


def verify_native(feature_rows, exports, jobs):
    tags = ("clean-tuning-frozen", "clean-tuning-hard-0", "clean-tuning-hard-1")
    models = (ONNX, *(exports / f"hard-fold-{fold}.onnx" for fold in range(2)))
    artifacts = []
    for tag, original in zip(tags, models):
        model = exports / f"{tag}-gate.onnx"
        cached_tool("mask_swap", ["gate"], [original], [model],
                    lambda stage: tool("mask_swap", "gate", original, stage / model.name))
        run("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
            "tools/noisy_kisa/build-candidate.ps1", "-Name", tag, "-Model", model,
            "-Filter", "coherence", "-Center", "-Sensor")
        path = dll(tag)
        artifacts.append(dict(arm=tag, dll_sha256=sha(path),
                              model_sha256=embedded_model_hash(path, model),
                              runtime_sha256=sha(path.parent / "onnxruntime.dll")))
    if len({row["runtime_sha256"] for row in artifacts}) != 1:
        raise ValueError("The three DLL packages must use the same ONNX Runtime")
    save("dll-artifacts.csv", artifacts, REPORT)
    work = WORK / "dll-cells"
    work.mkdir(exist_ok=True)
    feature = {(row["fold"], row["database"], row["seed"], row["condition"], row["arm"]): row
               for row in feature_rows}

    def measure(cell):
        fold, db, seed, mode = cell
        path = work / f"{fold}-{db}-{seed}-{mode}.csv"
        tool("mask_swap", "clean-tuning-dll", dll(tags[0]), dll(tags[fold + 1]),
             seed, mode, path, fold, db)
        native = read(path)
        if len(native) != 2 or any(row["failed"] != "0" or row["asymmetric"] != "0" for row in native):
            raise ValueError(f"Invalid native cell {cell}")
        rows = []
        for row in native:
            arm = ("frozen", "hard")[int(row["arm"])]
            expected = feature[str(fold), db, str(seed), mode, arm]
            eer = 100 * float(row["eer"])
            rows.append(dict(fold=fold, held_ids=expected["held_ids"], database=db, condition=mode,
                             seed=seed, arm=arm, genuine=row["genuine"], impostor=row["impostor"],
                             eer_pct=eer, threshold=row["threshold"], fixed_fn=row["fixed_fn"],
                             fixed_fp=row["fixed_fp"], failed=row["failed"], asymmetric=row["asymmetric"],
                             feature_eer_pct=expected["eer_pct"],
                             eer_delta_pp=eer - float(expected["eer_pct"])))
        print(f"KISA DLL evaluation complete {fold} {db} {seed} {mode}", flush=True)
        return rows

    cells = [(fold, db, seed, mode) for fold in range(2) for db, seed, modes in jobs for mode in modes]
    with ThreadPoolExecutor(4) as pool:
        rows = [row for batch in pool.map(measure, cells) for row in batch]
    save("dll-cells.csv", rows, REPORT)
    summarize(rows, "dll-summary.csv")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true", help="Export the hard-pair folds and verify actual DLLs")
    main(parser.parse_args().native)
