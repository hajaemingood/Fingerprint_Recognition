"""Screen FVC2002-only comparison adapters against the shipped DLL."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

from analysis import DBS, NOISE, ROOT, read
from gate_finetune import SEEDS, input_audit, save
from publish import embedded_model_hash
from workflow import BUILD, CMAKE, dll, run, sha, tool


WORK = ROOT / "fvc2002-sensor-adapter"
REPORT = Path("log/fvc2002-sensor-adapter")
MODEL = Path("models/release/deepprint_ft_ordinary_gate.onnx")
ARCHIVED_BASELINE = WORK / "baseline" / "IndustryAlgorithm.dll"
BASELINE = ARCHIVED_BASELINE if ARCHIVED_BASELINE.is_file() else Path("dist/IndustryAlgorithm.dll")
TARGET = DBS[1]
TRAIN_SEED = 13513


def main():
    locked = read(Path("log/gate-finetune/presentation-verification.csv"))[0]
    if sha(BASELINE) != locked["release_dll_sha256"]:
        raise ValueError("Expected the verified ft-ordinary-gate release DLL")
    embedded_model_hash(BASELINE, MODEL)
    run(CMAKE, "--build", BUILD, "--target", "noisy_id_train", "noisy_id_features",
        "noisy_mask_swap", "noisy_capture", "--parallel", 4)
    WORK.mkdir(parents=True, exist_ok=True)
    REPORT.mkdir(parents=True, exist_ok=True)
    tool("capture", "id-images", TRAIN_SEED, 0)
    graph = WORK / "backbone.onnx"
    if not graph.is_file():
        tool("id_features", "tap", MODEL, graph)
    banks = WORK / "banks"
    tool("id_features", "trial", graph, banks, "gate", TARGET, 0, "clean")
    tool("id_features", "trial", graph, banks, "gate", TARGET, TRAIN_SEED, "g40", "mixed")
    tool("id_train", "train-sensor-adapter", MODEL, banks, WORK)

    tags = {arm: f"fvc2002-adapter-{arm}" for arm in ("clean", "mixed")}
    artifacts = []
    for arm, tag in tags.items():
        coefficients = WORK / f"{arm}.h"
        run("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
            "tools/noisy_kisa/build-candidate.ps1", "-Name", tag, "-Model", MODEL,
            "-Filter", "coherence", "-Center", "-Sensor", "-SensorAdapter", coefficients)
        candidate = dll(tag)
        runtime = sha(candidate.parent / "onnxruntime.dll")
        if runtime != sha(BASELINE.parent / "onnxruntime.dll"):
            raise ValueError("Candidate and release runtime differ")
        artifacts.append(dict(arm=arm, dll_sha256=sha(candidate),
                              model_sha256=embedded_model_hash(candidate, MODEL),
                              coefficients_sha256=sha(coefficients), runtime_sha256=runtime))
    save("artifacts.csv", artifacts, REPORT)

    def measure(job):
        arm, db, seed, mode = job
        path = WORK / f"{arm}-{db}-{seed}-{mode}.csv"
        tool("mask_swap", "clean-tuning-dll", BASELINE, dll(tags[arm]), seed, mode, path, 2, db)
        a, b = read(path)
        print(f"DLL comparison complete {arm} {db} {seed} {mode}", flush=True)
        row = dict(candidate=arm, database=db, seed=seed, condition=mode,
                   baseline_eer_pct=100 * float(a["eer"]), candidate_eer_pct=100 * float(b["eer"]))
        for label, result in (("baseline", a), ("candidate", b)):
            for key in ("fixed_fn", "fixed_fp", "failed", "asymmetric"):
                row[f"{label}_{key}"] = result[key]
        return row

    with ThreadPoolExecutor(4) as pool:
        screen = list(pool.map(measure, [(arm, TARGET, 0, "clean") for arm in tags]))
    save("clean-screen.csv", screen, REPORT)
    best = min(screen, key=lambda row: row["candidate_eer_pct"])
    arm = best["candidate"]
    with ThreadPoolExecutor(4) as pool:
        controls = list(pool.map(measure, [(arm, db, 0, "clean") for db in DBS if db != TARGET]))
    save("control-cells.csv", controls, REPORT)
    if best["candidate_eer_pct"] >= best["baseline_eer_pct"]:
        save("decision.csv", [dict(candidate=arm, clean_improved=False, noise_maintained="not evaluated",
                                   adopted=False)], REPORT)
        return

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda seed: tool("capture", "id-images", seed, 0), SEEDS))
    audited = input_audit(SEEDS)
    published = read(Path("log/gate-finetune/test-inputs.csv"))
    if [{key: str(value) for key, value in row.items()} for row in audited] != published:
        raise ValueError("Noise input hashes differ from the release experiment")
    with ThreadPoolExecutor(6) as pool:
        noise = list(pool.map(measure, [(arm, TARGET, seed, mode) for mode in NOISE for seed in SEEDS]))
    save("noise-cells.csv", noise, REPORT)
    summary = []
    for mode in NOISE:
        rows = [row for row in noise if row["condition"] == mode]
        base = mean(row["baseline_eer_pct"] for row in rows)
        candidate = mean(row["candidate_eer_pct"] for row in rows)
        summary.append(dict(condition=mode, baseline_eer_pct=base, candidate_eer_pct=candidate,
                            maintained=candidate <= base + 1e-10))
    save("noise-summary.csv", summary, REPORT)
    maintained = all(row["maintained"] for row in summary)
    digest = next(row["dll_sha256"] for row in artifacts if row["arm"] == arm)
    deployed = Path("dist/IndustryAlgorithm.dll")
    save("decision.csv", [dict(candidate=arm, clean_improved=True, noise_maintained=maintained,
                               adopted=maintained and deployed.is_file() and sha(deployed) == digest,
                               dll_sha256=digest)], REPORT)


if __name__ == "__main__":
    main()
