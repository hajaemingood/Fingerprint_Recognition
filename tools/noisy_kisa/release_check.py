"""Create portable GUI input lists and check the ID-B GUI's exported clean scores."""
import argparse
import csv
from decimal import Decimal
from hashlib import sha256
from itertools import combinations
from pathlib import Path
import re

from analysis import DBS


def filenames(db):
    directory = Path("data/fvc", db)
    files = sorted(p.name for p in directory.glob("*.tif"))
    expected = [f"{finger}_{shot}.tif" for finger in range(101, 111) for shot in range(1, 9)]
    if files != expected:
        raise ValueError(f"Unexpected set of original TIFFs in {directory}")
    return files


def pair_lists(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for db in DBS:
        with (directory / f"{db}.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            out = csv.writer(stream)
            out.writerow(["#fingerprint_demo", 1])
            out.writerow(["#database", Path("data/fvc", db).resolve()])
            out.writerow(["enroll", "attempt", "relation"])
            for a, b in combinations(filenames(db), 2):
                out.writerow([a, b, "genuine" if a.split("_")[0] == b.split("_")[0] else "impostor"])


def score_digest(scores):
    """Hash sorted file pairs and their integer KISA scores, including any failed calls (-1)."""
    digest = sha256()
    for (a, b), score in sorted(scores.items()):
        digest.update(f"{a},{b},{score}\n".encode("ascii"))
    return digest.hexdigest()


def gui_results(report, db):
    html = report.read_text(encoding="utf-8-sig")
    # The GUI writes its own static table with one <td> per field. Other tables have no TIFF pairs.
    scores = {}
    for row in re.findall(r"<tr>(.*?)</tr>", html, re.DOTALL):
        cells = re.findall(r"<td>(.*?)</td>", row, re.DOTALL)
        if len(cells) != 9 or not cells[1].endswith(".tif") or not cells[2].endswith(".tif"):
            continue
        a, b, relation, value = cells[1:5]
        if (a, b) in scores or relation != ("같은 손가락" if a.split("_")[0] == b.split("_")[0] else "다른 손가락"):
            raise ValueError(f"Duplicate or mislabeled comparison: {a}, {b}")
        if value != "—" and not re.fullmatch(r"(?:0\.\d{3}|1\.000)", value):
            raise ValueError(f"Invalid KISA score for {a}, {b}: {value}")
        scores[a, b] = -1 if value == "—" else int(Decimal(value) * 1000)
    if set(scores) != set(combinations(filenames(db), 2)):
        raise ValueError("Expected all 3,160 comparisons, in the directions from the generated list")
    eer = re.search(r"<h3>등오류율 · EER</h3><div class=value>([\d.]+)%</div>", html)
    if not eer:
        raise ValueError("Export recognition metrics and individual comparisons in the GUI report")
    return scores, eer.group(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("pairs").add_argument("directory", type=Path)
    verify = commands.add_parser("check")
    verify.add_argument("db", choices=DBS)
    verify.add_argument("report", type=Path)
    args = parser.parse_args()
    if args.command == "pairs":
        pair_lists(args.directory)
    else:
        with Path("log/id-b-release/verification.csv").open(encoding="utf-8", newline="") as stream:
            expected = next(row for row in csv.DictReader(stream) if row["db"] == args.db)
        scores, eer = gui_results(args.report, args.db)
        if score_digest(scores) != expected["score_sha256"] or eer != expected["gui_eer_pct"]:
            raise SystemExit(f"{args.db}: GUI scores or EER differ from the promoted release")
        print(f"{args.db}: {len(scores)} scores match, EER {eer}%")
