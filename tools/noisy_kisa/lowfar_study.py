"""Evaluate FVC2002 alignment, minutiae fusion and texture width at FAR <= 0.1%."""
from collections import Counter
from itertools import combinations
from pathlib import Path

from analysis import DBS, ROOT, SPLIT, file_for, read
from gate_finetune import save
from local_verification import metrics


DB = DBS[1]
WORK = ROOT / "lowfar-study"
REPORT = Path("log/fvc2002-lowfar")
PAIRS = set(combinations(range(80), 2))


def load_native(tag):
    rows = read(file_for("lowfar-" + tag, DB, "clean", 0, "pairs"))
    if any(r["forward"] != r["reverse"] or int(r["forward"]) < 0 for r in rows):
        raise ValueError("Invalid native comparison")
    return {(int(r["i"]), int(r["j"])): int(r["forward"]) for r in rows}


def threshold(scores):
    impostors = sorted((s for s, genuine in scores if not genuine), reverse=True)
    return impostors[len(impostors) // 1000] + 1


def summarize(scores, cutoff):
    g = sum(label for _, label in scores)
    n = len(scores) - g
    tp = sum(label and s >= cutoff for s, label in scores)
    fp = sum(not label and s >= cutoff for s, label in scores)
    eer, _, _ = metrics(scores)
    return dict(genuine=g, impostor=n, accepted_genuine=tp, accepted_impostor=fp,
                tar_pct=100*tp/g, far_pct=100*fp/n, eer_pct=eer)


def main():
    REPORT.mkdir(parents=True, exist_ok=True)
    splits = {int(r["finger"])-101: r["split"] for r in read(SPLIT) if r["database"] == DB}
    candidates = {arm: load_native(arm) for arm in ("release", "center", "center-roll")}
    baseline = candidates["release"]
    points = read(WORK / "minutiae.csv")
    for weight in (.05, .15, .30):
        fused = {}
        for row in points:
            pair = int(row["i"]), int(row["j"])
            s = baseline[pair]
            fused[pair] = (round((1-weight)*s + 1000*weight*float(row["local"]))
                           if int(row["valid"]) else s)
        candidates[f"fusion-{weight}"] = fused
    for row in read(WORK / "width.csv"):
        arm = "texture-" + row["width"]
        candidates.setdefault(arm, {})[int(row["i"]), int(row["j"])] = round(1000*float(row["texture"]))
    results = []
    for arm, pair_scores in candidates.items():
        if set(pair_scores) != PAIRS:
            raise ValueError(f"Incomplete score set for {arm}")
        groups = {"development": [], "confirmation": [], "all": []}
        for (i,j), score in pair_scores.items():
            record = score, i//8 == j//8
            groups["all"].append(record)
            if splits[i//8] == splits[j//8]:
                groups[splits[i//8]].append(record)
        cutoff = threshold(groups["development"])
        for group, scores in groups.items():
            t = threshold(scores) if group == "all" else cutoff
            results.append(dict(arm=arm, group=group, threshold=t/1000, **summarize(scores,t)))
    save("operating-points.csv", results, REPORT)
    development = {r["arm"]:r for r in results if r["group"] == "development"}
    for arms in (("center", "center-roll"), tuple(a for a in candidates if a.startswith("fusion-"))):
        best = min(arms, key=lambda a: (-development[a]["tar_pct"], development[a]["eer_pct"]))
        print("Development selection:", best)
    for tag in ("fusion-0.05", "fusion-0.15", "fusion-0.3"):
        counts=Counter()
        for (i,j),s in baseline.items():
            before=s>=768
            after=candidates[tag][i,j]>=768
            counts[i//8==j//8,before,after]+=1
        print(tag,"at 0.768: impostors corrected",counts[False,True,False],
              "new false accepts",counts[False,False,True],"new false rejects",counts[True,True,False])


if __name__ == "__main__":
    main()
