"""Verify the 60-step FVC2002 adapter against the 20-step release DLL."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

from analysis import DBS, NOISE, ROOT, file_for, read
from gate_finetune import SEEDS, save
from lowfar_study import threshold
from workflow import BUILD, CMAKE, dll, run, sha, tool


WORK = ROOT / "fvc2002-adapter-60"
REPORT = Path("log/fvc2002-adapter-60")
BASE_HASH = "581aa2a2adfcced04c6ae90507acea11eaeb4b653ee58e02da759d408d9fe14f"


def report_holdouts():
    rows = []
    for tag, split in (("adapter60-held-control", "confirmation"), ("adapter60-reverse-control", "development")):
        def read_split(name):
            return next(row for row in read(file_for(name, DBS[1], "clean", 0))
                        if row["scorer"] == "DLL" and row["split"] == split)
        base, candidate = read_split("adapter60-baseline"), read_split(tag)
        rows.append(dict(excluded_from_extra_training=split, genuine=candidate["genuine"],
                         impostor=candidate["impostor"], baseline_pct=100*float(base["eer"]),
                         candidate_pct=100*float(candidate["eer"])))
    save("holdout.csv", rows, REPORT)


def main(train=False):
    REPORT.mkdir(parents=True, exist_ok=True)
    baseline = WORK / "baseline/IndustryAlgorithm.dll"
    if not baseline.exists():
        baseline = dll("fvc2002-adapter-mixed")
    if not baseline.exists():
        baseline = Path("dist/IndustryAlgorithm.dll")
    if sha(baseline) != BASE_HASH:
        raise ValueError("Expected the 20-step release binary")
    WORK.mkdir(parents=True, exist_ok=True)
    if train:
        model = Path("models/release/deepprint_ft_ordinary_gate.onnx")
        banks = ROOT / "fvc2002-sensor-adapter/banks"
        run(CMAKE, "--build", BUILD, "--target", "noisy_id_train", "noisy_mask_swap",
            "noisy_capture", "noisy_compare", "--parallel", 4)
        tool("id_train", "continue-sensor-adapter", model, banks, WORK)
        for arm in ("continued", "held-control", "reverse-control"):
            run("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                "tools/noisy_kisa/build-candidate.ps1", "-Name", f"adapter60-{arm}", "-Filter", "coherence",
                "-Center", "-Sensor", "-Model", model, "-SensorAdapter", WORK/f"{arm}.h")
    tool("capture", "shared-extraction", baseline, ROOT/"cache/lowfar-release", "clean", 0, DBS[1])
    candidate = dll("adapter60-continued")
    if sha(baseline.parent / "onnxruntime.dll") != sha(candidate.parent / "onnxruntime.dll"):
        raise ValueError("Runtime hash mismatch")
    clean = []
    for tag, library in (("adapter60-baseline", baseline), ("adapter60-continued", candidate),
                         ("adapter60-held-control", dll("adapter60-held-control")),
                         ("adapter60-reverse-control", dll("adapter60-reverse-control"))):
        tool("compare", tag, library, DBS[1], "clean", 0, "lowfar-release")
        results = read(file_for(tag, DBS[1], "clean", 0))
        pairs = read(file_for(tag, DBS[1], "clean", 0, "pairs"))
        scores = [(int(r["forward"]), int(r["i"])//8 == int(r["j"])//8) for r in pairs]
        if len(scores) != 3160 or any(r["forward"] != r["reverse"] or int(r["forward"]) < 0 for r in pairs):
            raise ValueError("Incomplete clean comparisons")
        cutoff = threshold(scores)
        for r in results:
            if r["scorer"] == "DLL":
                clean.append(dict(tag=tag, split=r["split"], eer_pct=100*float(r["eer"]),
                                  cutoff_all=cutoff/1000,
                                  lowfar_genuine_all=sum(s >= cutoff and genuine for s,genuine in scores),
                                  lowfar_impostor_all=sum(s >= cutoff and not genuine for s,genuine in scores)))
    save("clean.csv", clean, REPORT)
    report_holdouts()

    def evaluate(job):
        db, mode, seed = job
        path = WORK / f"{db}-{mode}-{seed}.csv"
        tool("mask_swap", "clean-tuning-dll", baseline, candidate, seed, mode, path, 2, db)
        a,b = read(path)
        print(f"Verified {db} {mode} {seed}", flush=True)
        return dict(database=db, condition=mode, seed=seed, baseline_pct=100*float(a["eer"]),
                    candidate_pct=100*float(b["eer"]), baseline_fn=a["fixed_fn"], baseline_fp=a["fixed_fp"],
                    candidate_fn=b["fixed_fn"], candidate_fp=b["fixed_fp"],
                    failed=b["failed"], asymmetric=b["asymmetric"])

    jobs = [(db, "clean", 0) for db in DBS]
    jobs.extend((DBS[1], mode, seed) for mode in NOISE for seed in SEEDS)
    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(evaluate, jobs))
    save("native-cells.csv", rows, REPORT)
    summary = []
    for db, mode in dict.fromkeys((r["database"],r["condition"]) for r in rows):
        group = [r for r in rows if (r["database"],r["condition"])==(db,mode)]
        summary.append(dict(database=db, condition=mode, baseline_pct=mean(r["baseline_pct"] for r in group),
                            candidate_pct=mean(r["candidate_pct"] for r in group)))
    save("summary.csv", summary, REPORT)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", action="store_true", help="Train and build both trial DLLs before evaluation")
    main(parser.parse_args().train)
