"""Audit local support and test a second decision on borderline FVC2002 pairs."""
from statistics import median

from analysis import SPLIT, file_for, read
from gate_finetune import save
from lowfar_study import DB, PAIRS, REPORT, WORK, load_native, threshold


def load_evidence(mode):
    rows = read(WORK / f"{mode}-evidence.csv")
    if mode == "clean":
        scores = load_native("release")
    else:
        native = read(file_for("lowfar-release", DB, mode, 10501, "pairs"))
        native = [r for r in native if r["enroll_role"] == r["attempt_role"] == mode]
        if any(r["forward"] != r["reverse"] or int(r["forward"]) < 0 for r in native):
            raise ValueError("Invalid native score")
        scores = {(int(r["i"]), int(r["j"])): int(r["forward"]) for r in native}
    if len(rows) != len(PAIRS) or set(scores) != PAIRS:
        raise ValueError("Incomplete native or skeleton scores")
    previous = {(int(r["i"]), int(r["j"])): float(r["local"])
                for r in read(WORK / "minutiae.csv")} if mode == "clean" else {}
    splits = {int(r["finger"])-101: r["split"] for r in read(SPLIT) if r["database"] == DB}
    result = []
    for r in rows:
        i,j = int(r["i"]),int(r["j"])
        local = float(r["local"])
        if previous and abs(local - previous[i,j]) > 1e-10:
            raise ValueError("Diagnostics changed the original matcher")
        group = splits[i//8] if splits[i//8] == splits[j//8] else "cross"
        pairs = (int(r["pairs_ab"]) + int(r["pairs_ba"])) / 2
        typed = (int(r["typed_ab"]) + int(r["typed_ba"])) / 2
        result.append(dict(image_a=f"{101+i//8}_{1+i%8}", image_b=f"{101+j//8}_{1+j%8}",
                           group=group, genuine=i//8 == j//8, score=scores[i,j],
                           pairs=pairs, typed=typed,
                           overlap=(float(r["overlap_ab"]) + float(r["overlap_ba"]))/2,
                           local=local, typed_score=local*typed/pairs if pairs and int(r["valid"]) else 0))
    return result


def main():
    clean = load_evidence("clean")
    dev = [r for r in clean if r["group"] == "development"]
    held = [r for r in clean if r["group"] == "confirmation"]
    cut = threshold([(r["score"],r["genuine"]) for r in dev])
    missed = [r for r in held if r["genuine"] and r["score"] < cut]
    accepted = [r for r in held if r["genuine"] and r["score"] >= cut]
    impostors = sorted((r for r in held if not r["genuine"]),key=lambda r:-r["score"])[:len(missed)]
    summary = []
    for label, rows in (("missed", missed), ("accepted", accepted), ("highest_impostors", impostors)):
        summary.append(dict(group=label, count=len(rows),
                            **{key:median(r[key] for r in rows) for key in ("overlap","pairs","typed","local")}))
    save("minutiae-diagnosis.csv",summary,REPORT)
    save("missed-pair-evidence.csv",missed,REPORT)

    # Retain the release cutoff and only reconsider scores within 50 thousandths below it.
    borderline = lambda r: cut-50 <= r["score"] < cut
    negatives = [r for r in dev if not r["genuine"] and borderline(r)]
    rules = {key:max(r[key] for r in negatives) for key in ("local","typed_score")}
    noisy = [r for r in load_evidence("g5") if r["group"] == "confirmation"]
    trials = []
    for group,rows in (("clean-dev",dev),("clean-held",held),("clean-all",clean),("g5-10501-held",noisy)):
        genuine = sum(r["genuine"] for r in rows)
        impostor = len(rows)-genuine
        for key in ("baseline",*rules):
            added = [] if key == "baseline" else [r for r in rows if borderline(r) and r[key] > rules[key]]
            passed = [r for r in rows if r["score"] >= cut] + added
            tp = sum(r["genuine"] for r in passed)
            fp = len(passed)-tp
            trials.append(dict(group=group,method=key,threshold=cut/1000,
                               rescue_above=rules.get(key,""),genuine_accepted=tp,impostor_accepted=fp,
                               tar_pct=100*tp/genuine,far_pct=100*fp/impostor,
                               recovered=sum(r["genuine"] for r in added)))
    save("minutiae-rescue.csv",trials,REPORT)


if __name__ == "__main__":
    main()
