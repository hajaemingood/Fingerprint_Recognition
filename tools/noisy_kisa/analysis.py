"""Summarize the native CSVs. All EER values are computed by the C++ scorers."""
import argparse
import csv
import itertools
import json
import struct
from pathlib import Path
from statistics import mean

ROOT = Path("experiments/noisy-kisa")
REPORT = Path("log/noisy-kisa")
DBS = ("FVC2000_DB3_B", "FVC2002_DB2_B", "FVC2004_DB1_B")
NOISE = ("g5", "g20", "g40", "impulse", "speckle", "mixed")
WEIGHTS = (0, .22, .5, .78, 1)
SPLIT = Path("log/weight-tuning-20261124-164133/dll-verification/split.csv")


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write(name, rows):
    rows = list(rows)
    if not rows:
        raise ValueError("Empty table " + name)
    path = REPORT / name
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def file_for(tag, db, mode, seed, extension="csv"):
    return ROOT / "scores" / tag / f"{db}_{mode}_{seed}.{extension}"


def comparison_row(rows, enroll, attempt, scorer="DLL"):
    matches = [r for r in rows if r["split"] == "all" and r["scorer"] == scorer
               and (r["enroll_condition"], r["attempt_condition"]) == (enroll, attempt)]
    if len(matches) != 1:
        raise ValueError(f"Expected one {scorer} row for {enroll}/{attempt}, found {len(matches)}")
    row = matches[0]
    if (int(row["genuine"]), int(row["impostor"])) != (280, 2880):
        raise ValueError(f"Incomplete comparison for {row['db']}, {row['seed']}, {enroll}/{attempt}")
    return row


def native_table(rows, arm, seeds):
    expected = {(db, seed, mode) for db in DBS for seed in seeds for mode in NOISE}
    expected.update((db, 0, "clean") for db in DBS)
    table = {}
    for row in rows:
        mode = row["condition"]
        key = row["db"], int(row["seed"]), mode
        if key in table or row["arm"] != arm:
            raise ValueError(f"Duplicate or mislabeled result for {arm} {key}")
        table[key] = comparison_row([row], mode, mode)
    if table.keys() != expected:
        raise ValueError(f"Unexpected native cells for {arm}: {table.keys() ^ expected}")
    return table


def paired_metrics(baseline, candidate, db, condition, seeds, modes):
    # Every cell has the same pair counts. Give each requested DB, seed and mode equal weight.
    keys = list(itertools.product(DBS if db == "macro" else [db], seeds, modes))
    a, b = [mean(100 * float(table[k]["eer"]) for k in keys) for table in (baseline, candidate)]
    return dict(db=db, condition=condition, baseline_pct=a, candidate_pct=b, gain_pp=a-b,
                pairs_per_arm=3160 * len(keys), base_fail=sum(int(baseline[k]["fail"]) for k in keys),
                candidate_fail=sum(int(candidate[k]["fail"]) for k in keys),
                asymmetric=sum(int(table[k]["asymmetry"]) for k in keys for table in (baseline, candidate)))


def verify():
    old = next(Path("log/fvc2004-roi-deployment-20261125").rglob("pairs.csv"))
    old_rows = read(old)
    assert len(old_rows) == 9480
    native = {}
    for db in DBS:
        pairs = read(file_for("baseline", db, "clean", 0, "pairs"))
        assert len(pairs) == 3160
        native[db] = {(int(r["i"]), int(r["j"])): int(r["forward"]) for r in pairs}
    def index(path):
        finger, shot = map(int, Path(path).stem.split("_"))
        return (finger - 101) * 8 + shot - 1
    result = []
    for db in DBS:
        keys = set()
        mismatch = 0
        for row in old_rows:
            if row["database"] != db:
                continue
            key = tuple(sorted((index(row["enrolled"]), index(row["probe"]))))
            assert key not in keys
            keys.add(key)
            mismatch += native[db][key] != round(1000 * float(row["score"]))
        assert len(keys) == 3160
        current = next(r for r in read(file_for("baseline",db,"clean",0)) if r["scorer"]=="DLL" and r["split"]=="all")
        port = next(r for r in read(Path("log/cpp-port-verification/native-parity.csv")) if r["database"]==db)
        assert abs(float(current["eer"])-float(port["eer"]))<1e-11
        result.append(dict(db=db,identical_pair_keys=len(keys),score_differences_vs_nov25_dll=mismatch,
                           current_eer_pct=100*float(current["eer"]),release_reference_eer_pct=100*float(port["eer"])))
    write("pair-parity.csv", result)
    def templates(tag,db):
        raw=(ROOT/"cache"/tag/f"{db}_clean_0.bin").read_bytes()
        pos=0
        for _ in range(80):
            pos+=8
            for role in range(2):
                n=struct.unpack_from("<i",raw,pos)[0]
                pos+=12
                yield raw[pos:pos+n]
                pos+=n
        assert pos==len(raw)
    parity=[]
    for db in DBS[:2]:
        if not file_for("center",db,"clean",0,"pairs").exists():continue
        a=read(file_for("baseline",db,"clean",0,"pairs"));b=read(file_for("center",db,"clean",0,"pairs"))
        assert len(a)==len(b)==3160
        pairs_changed=sum((x["forward"],x["reverse"])!=(y["forward"],y["reverse"]) for x,y in zip(a,b))
        bytes_changed=sum(x!=y for x,y in zip(templates("baseline",db),templates("center",db)))
        parity.append(dict(db=db,images=80,role_templates=160,changed_templates=bytes_changed,pairs=3160,changed_pair_scores=pairs_changed))
    if parity:write("center-unaffected.csv",parity)


def development(features_only=False):
    cache = {}
    geometries = []
    for db in DBS:
        if not features_only:
            geometries.extend(r for r in read(ROOT/"geometry"/db/"scores.csv") if r["split"]=="development")
        tags = ["baseline"] + (["none", "median"] if db==DBS[1] else ["center"] if db==DBS[2] else [])
        for tag in tags:
            for mode in ("clean",) + NOISE:
                rows = read(file_for(tag, db, mode, 0 if mode=="clean" else 2203))
                for r in rows:
                    if r["enroll_condition"]==r["attempt_condition"] and r["split"]=="development":
                        cache[tag, db, mode, r["scorer"]] = 100 * float(r["eer"])
    def metrics(tags, weight):
        def get(i, mode):
            return cache[tags[i],DBS[i],mode,f"{weight:.6f}"]
        clean = [get(i,"clean") for i in range(3)]
        noisy = [get(i,mode) for i in range(3) for mode in NOISE]
        return clean, mean(noisy), max(noisy)
    original, reference, _ = metrics(["baseline"]*3,.22)
    table = []
    for filter_tag, center_tag, weight in itertools.product(("baseline","none","median"),("baseline","center"),WEIGHTS):
        tags = ["baseline",filter_tag,center_tag]
        clean, robust, worst = metrics(tags,weight)
        deltas = [x-y for x,y in zip(clean,original)]
        table.append(dict(filter=filter_tag, center=center_tag, texture_weight=weight,
                          primary_pct=robust, gain_pp=reference-robust, worst_pct=worst,
                          clean_macro_loss_pp=mean(deltas), clean_max_loss_pp=max(deltas),
                          eligible=reference-robust>=.10 and mean(deltas)<=.20 and max(deltas)<=.50))
    write("development-grid.csv", table)
    def best(rows):
        eligible = [r for r in rows if r["eligible"]]
        return min(eligible, key=lambda r:(r["primary_pct"],int(r["filter"]!="baseline")+int(r["center"]!="baseline"),abs(.22-r["texture_weight"]))) if eligible else None
    winner = best(table) or next(r for r in table if (r["filter"],r["center"],r["texture_weight"])==("baseline","baseline",.22))
    weights = [r for r in table if (r["filter"],r["center"])==("baseline","baseline")]
    weight = min(weights,key=lambda r:(r["primary_pct"],abs(.22-r["texture_weight"])))["texture_weight"]
    feature_decision = dict(fixed=winner,weight_only=weight)
    feature_path=REPORT/"fixed-selection.json"
    if feature_path.exists() and json.loads(feature_path.read_text(encoding="utf8"))!=feature_decision:
        raise RuntimeError("Development feature decision changed.")
    feature_path.write_text(json.dumps(feature_decision,indent=2)+"\n",encoding="utf8")
    write("feature-choice.csv", [dict(db=db,tag=tag,texture_weight=winner["texture_weight"])
                                 for db,tag in zip(DBS,("baseline",winner["filter"],winner["center"]))])
    if features_only:
        print(feature_decision,flush=True)
        return
    geo = []
    for weight_geo in ("0","0.05","0.15","0.3","1"):
        cells = [r for r in geometries if r["weight"]==weight_geo]
        assert len(cells)==21
        noisy = [100*float(r["eer"]) for r in cells if r["condition"]!="clean"]
        clean = [100*float(r["eer"]) for r in cells if r["condition"]=="clean"]
        geo.append(dict(geometry_weight=weight_geo,primary_pct=mean(noisy),clean_macro_pct=mean(clean),
                        clean_max_loss_pp=max(x-100*float(next(r["eer"] for r in geometries if r["db"]==db and r["weight"]=="0" and r["condition"]=="clean")) for x,db in zip(clean,DBS)),
                        coverage=mean(float(r["coverage"]) for r in cells)))
    write("geometry-selection.csv",geo)
    geo_ref=geo[0]
    geo_eligible=[r for r in geo[1:-1] if geo_ref["primary_pct"]-r["primary_pct"]>=.1 and r["clean_max_loss_pp"]<=.5 and r["clean_macro_pct"]-geo_ref["clean_macro_pct"]<=.2]
    selected=dict(fixed=winner,weight_only=weight,geometry_weight=float(min(geo_eligible,key=lambda r:r["primary_pct"])["geometry_weight"]) if geo_eligible else 0.)
    dest=REPORT/"development-selection.json"
    if dest.exists() and json.loads(dest.read_text(encoding="utf8"))!=selected:
        raise RuntimeError("Development decision changed. Review run identity before replacing it.")
    dest.write_text(json.dumps(selected,indent=2)+"\n",encoding="utf8")
    print(json.dumps(selected),flush=True)


def training_selection():
    scores=read(ROOT/"training"/"validation-scores.csv")
    arms=("frozen","original","old","independent")
    by={}
    for feature_set in ("baseline","fixed"):
        for arm,fold in itertools.product(arms,range(4)):
            rows=[r for r in scores if r["arm"]==arm and int(r["fold"])==fold and r["feature_set"]==feature_set]
            assert len(rows)==21
            by[feature_set,arm,fold]=(mean(100*float(r["eer"]) for r in rows if r["condition"]!="clean"),
                               [100*float(next(r["eer"] for r in rows if r["condition"]=="clean" and r["db"]==db)) for db in DBS])
    result=[]
    local=[]
    for feature_set,arm in itertools.product(("baseline","fixed"),arms):
        folds=[by[feature_set,arm,f][0] for f in range(4)]
        delta=[mean(by[feature_set,arm,f][1][i]-by[feature_set,"frozen",f][1][i] for f in range(4)) for i in range(3)]
        vs_original=sum(by[feature_set,arm,f][0]<by[feature_set,"original",f][0] for f in range(4))
        gain=mean(by[feature_set,"frozen",f][0]-by[feature_set,arm,f][0] for f in range(4))
        for f in range(4):
            clean=[a-b for a,b in zip(by[feature_set,arm,f][1],by[feature_set,"frozen",f][1])]
            local.append(dict(feature_set=feature_set,fold=f,arm=arm,primary_pct=folds[f],
                eligible=by[feature_set,"frozen",f][0]-folds[f]>=.10 and mean(clean)<=.20 and max(clean)<=.50))
        result.append(dict(feature_set=feature_set,arm=arm,primary_pct=mean(folds),gain_pp=gain,fold_wins_vs_original=vs_original,
                           clean_macro_loss_pp=mean(delta),clean_max_loss_pp=max(delta),
                           eligible=gain>=.1 and mean(delta)<=.2 and max(delta)<=.5 and (arm=="original" or vs_original>=2)))
    write("training-selection.csv",result)
    for r in local:
        candidates=[x for x in local if x["fold"]==r["fold"] and x["feature_set"]==r["feature_set"] and x["eligible"]]
        best=min(candidates,key=lambda x:x["primary_pct"])["arm"] if candidates else "frozen"
        r["fold_selected"]=r["arm"]==best
    write("training-inner-folds.csv",local)
    selected={}
    for features in ("baseline","fixed"):
        eligible=[r for r in result if r["eligible"] and r["feature_set"]==features]
        selected[features]=min(eligible,key=lambda r:r["primary_pct"])["arm"] if eligible else "frozen"
    finalists=[r for r in result if r["arm"]==selected[r["feature_set"]]]
    # For equal scores retain a frozen candidate, then the simpler input path.
    selected["family"]=min(finalists,key=lambda r:(r["primary_pct"],r["arm"]!="frozen",r["feature_set"]!="baseline"))["feature_set"]
    dest=REPORT/"training-selection.json"
    dest.write_text(json.dumps(selected,indent=2)+"\n",encoding="utf8")
    print(selected)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("stage",choices=("verify","features","development","training"))
    args=parser.parse_args()
    {"verify":verify,"features":lambda:development(True),"development":development,"training":training_selection}[args.stage]()
