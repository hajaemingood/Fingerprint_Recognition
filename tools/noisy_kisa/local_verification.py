"""Replay FVC2002 clean scores with near-threshold local ridge verification."""
from itertools import groupby
from math import hypot
from pathlib import Path
from tempfile import TemporaryDirectory

from analysis import DBS, file_for, read
from gate_finetune import save
from workflow import ROOT, tool


DB = DBS[1]
THRESHOLD = 768
BAND = 50
STEP = 12


def ridge_patches(path):
    header, dimensions, maximum, pixels = path.read_bytes().split(b"\n", 3)
    width, height = map(int, dimensions.split())
    if header != b"P5" or maximum != b"255" or len(pixels) != width * height:
        raise ValueError(f"Invalid grayscale image: {path}")
    patches = {}
    for row, top in enumerate(range(1, height - STEP, STEP)):
        for column, left in enumerate(range(1, width - STEP, STEP)):
            xx = yy = xy = 0
            for y in range(top, top + STEP):
                for x in range(left, left + STEP):
                    i = y * width + x
                    gx = pixels[i + 1] - pixels[i - 1]
                    gy = pixels[i + width] - pixels[i - width]
                    xx += gx * gx
                    yy += gy * gy
                    xy += gx * gy
            energy = xx + yy
            direction = hypot(xx - yy, 2 * xy)
            if energy >= 36 * STEP * STEP and direction >= 0.25 * energy:
                patches[row, column] = ((xx - yy) / direction, 2 * xy / direction)
    return patches


def local_agreement(first, second):
    minimum_overlap = max(12, min(len(first), len(second)) // 2)
    best = None
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            total = count = 0
            for (y, x), (a, b) in first.items():
                match = second.get((y + dy, x + dx))
                if match is not None:
                    total += a * match[0] + b * match[1]
                    count += 1
            if count >= minimum_overlap:
                agreement = (1 + total / count) / 2
                best = agreement if best is None else max(best, agreement)
    return best


def metrics(scores):
    genuine = sum(label for _, label in scores)
    impostor = len(scores) - genuine
    false_reject = sum(label and score < THRESHOLD for score, label in scores)
    false_accept = sum(not label and score >= THRESHOLD for score, label in scores)
    accepted_genuine = accepted_impostor = 0
    previous_error = 0.5
    for _, group in groupby(sorted(scores, reverse=True), key=lambda item: item[0]):
        for _, label in group:
            accepted_genuine += label
            accepted_impostor += not label
        fmr = accepted_impostor / impostor
        fnmr = (genuine - accepted_genuine) / genuine
        error = (fmr + fnmr) / 2
        if fmr >= fnmr:
            eer = error if fmr == fnmr else min(error, previous_error)
            return 100 * eer, false_reject, false_accept
        previous_error = error
    raise ValueError("Missing EER crossing")


def main():
    source = Path("data/fvc") / DB
    images = [source / f"{finger}_{shot}.tif" for finger in range(101, 111) for shot in range(1, 9)]
    with TemporaryDirectory(dir=ROOT) as working:
        pgm = Path(working) / "input.pgm"
        patches = []
        for image in images:
            tool("capture", "pgm", image, pgm)
            patches.append(ridge_patches(pgm))

    rows = []
    for row in read(file_for("ft-check-ft-ordinary-gate", DB, "clean", 0, "pairs")):
        i, j, score = (int(row[key]) for key in ("i", "j", "forward"))
        distance = abs(score - THRESHOLD)
        agreement = local_agreement(patches[i], patches[j]) if distance < BAND else None
        adjustment = 0 if agreement is None else round(80 * (agreement - 0.75) * (1 - distance / BAND))
        rows.append(dict(i=i, j=j, genuine=int(i // 8 == j // 8), original=score,
                         local_agreement=agreement, rescored=score + adjustment))
    if len(rows) != 3160:
        raise ValueError("Expected 3,160 baseline pairs")
    baseline_eer, _, _ = metrics([(row["original"], row["genuine"]) for row in rows])
    baseline = read(file_for("ft-check-ft-ordinary-gate", DB, "clean", 0))[0]
    if abs(baseline_eer / 100 - float(baseline["eer"])) > 1e-10:
        raise ValueError("Original scores do not reproduce the published EER")

    report = Path("log/fvc2002-held-gate")
    summary = []
    for name, sample in (
        ("all", rows),
        ("101-105", [row for row in rows if row["i"] < 40 and row["j"] < 40]),
        ("106-110", [row for row in rows if row["i"] >= 40 and row["j"] >= 40]),
    ):
        for arm in ("original", "rescored"):
            eer, fn, fp = metrics([(row[arm], row["genuine"]) for row in sample])
            summary.append(dict(group=name, arm=arm, pairs=len(sample), eer_pct=eer,
                                fixed_fn=fn, fixed_fp=fp,
                                locally_verified=sum(row["local_agreement"] is not None for row in sample)))
    save("local-verification-summary.csv", summary, report)
    save("local-verification-pairs.csv", rows, report)


if __name__ == "__main__":
    main()
