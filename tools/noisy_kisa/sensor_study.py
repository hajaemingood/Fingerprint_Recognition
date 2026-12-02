"""Reproduce the sensor-weight and difficult-positive study from the ID-B refinement artifacts."""
import argparse
import csv
import ctypes
import json
import struct
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

from analysis import DBS, NOISE, ROOT, comparison_row, file_for, native_table, paired_metrics, read
from id_report import shared_backbone_digest
from id_study import DEV, clean_guard
from publish import embedded_model_hash
from study_cache import cached_tool, fvc2002_inputs, train_refinement
from workflow import BUILD, CMAKE, PROFILE, capture, dll, run, sha, tool

REPORT = Path("log/sensor-positive")
WORK = ROOT / "sensor-positive"
PREVIOUS = ROOT / "refinement"
BASE = "refined-hard"
BASE_HASH = "74c22bf82816dab53cd5f5623f1094d10338bcbe4257be6f695096c6d1519363"
MODELS = {"hard": PREVIOUS/"selected-hard-80.onnx", "positive": PREVIOUS/"sensor-positive-80.onnx"}
SEEDS = (9403,9413,9431,9461,9473)


def save(name, rows, fieldnames=None):
    path = REPORT / name
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=fieldnames if fieldnames is not None else rows[0])
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def build(tag, model, sensor):
    cmd = ["powershell","-NoProfile","-ExecutionPolicy","Bypass","-File",PROFILE/"build-candidate.ps1",
           "-Name",tag,"-Model",model,"-Center","-Filter","coherence" if tag.endswith("-gate") else "median","-Weight","0.22"]
    run(*cmd, *(["-Sensor"] if sensor else []))


def baseline():
    if sha(dll(BASE)) != BASE_HASH or sha(MODELS["hard"]) != "4bc9ca58c1d8e541ca84641bf320d62a8880891454fb31a15517c53d1fb4a29c":
        raise ValueError("Unexpected refined-hard release")
    for r in read(Path("log/noisy-kisa/originals.csv")):
        if sha(Path(r["path"])) != r["tiff_sha256"]:
            raise ValueError("Changed original TIFF")


def prepare():
    baseline()
    WORK.mkdir(exist_ok=True)
    run(CMAKE,"-S",".","-B",BUILD)
    run(CMAKE,"--build",BUILD,"--parallel","3","--target","noisy_id_train","noisy_compare","noisy_mask_swap","noisy_capture")
    train_refinement(MODELS["positive"].stem, 5, 80, True, False, DEV)
    if shared_backbone_digest(MODELS["hard"]) != shared_backbone_digest(MODELS["positive"]):
        raise ValueError("Different convolutional backbones")
    for method, model in MODELS.items():
        for sensor in (0,1):
            tool("id_train","sensor-score",model,PREVIOUS/f"dev-{method}-{sensor}.csv",sensor)
    build("sensor-hard",MODELS["hard"],True)
    inputs = [MODELS["hard"], *fvc2002_inputs("clean", 0)]
    for seed in DEV:
        capture(BASE,BASE,DBS[1],"g40",seed)
        inputs.extend(fvc2002_inputs("g40", seed))
        bank = ROOT/"cache"/BASE/f"{DBS[1]}_g40_{seed}.bin"
        inputs.extend([bank, bank.with_suffix(".bin.id")])
    cached_tool("mask_swap", ["diagnostic"], inputs, [WORK/"mask-swap.csv"],
                lambda stage: tool("mask_swap", "diagnostic", MODELS["hard"], stage))


def audit_training():
    old = read(PREVIOUS/"hard-batches.csv")
    new = read(PREVIOUS/"sensor-positive-80-batches.csv")
    if len(old) != len(new) or len(old) != 2880:
        raise ValueError("Incomplete matched schedules")
    def exposures(rows):
        return Counter((r["db"],r["role"],r["view"],r["finger"],r["shot"]) for r in rows)
    if exposures(old) != exposures(new):
        raise ValueError("Unequal image or corruption exposure")
    changed = 0
    for a,b in zip(old,new):
        if a == b:
            continue
        if a["db"]!=DBS[1] or a["role"]!="1" or any(a[k]!=b[k] for k in a if k!="shot"):
            raise ValueError("Mining changed an anchor, negative or identity")
        changed += 1
    for pos in range(0,len(new),12):
        for i in range(4):
            a,p,n = (new[pos+i+role*4] for role in range(3))
            if a["finger"]!=p["finger"] or a["shot"]==p["shot"] or a["finger"]==n["finger"]:
                raise ValueError("Invalid mined triplet")
    if not changed:
        raise ValueError("No mined positives")
    save("training-audit.csv",[dict(roles=len(new),fvc2002_positive_slots=320,changed_positive_shots=changed,
                                    old_schedule=sha(PREVIOUS/"hard-batches.csv"),
                                    new_schedule=sha(PREVIOUS/"sensor-positive-80-batches.csv"))])


def candidate_tag(method, sensor):
    return ("sensor-" + method) if sensor else (BASE if method == "hard" else "positive-only")


def orientation():
    def gated_graph(method):
        model = MODELS[method]
        graph = WORK/(sha(model)+"-gate.onnx")
        cached_tool("mask_swap", ["gate"], [model], [graph],
                    lambda stage: tool("mask_swap", "gate", model, stage/graph.name))
        return graph
    graphs = {"hard": gated_graph("hard")}
    def probe(method,mode,seed):
        graph = graphs[method]
        path = WORK/f"{graph.stem.removesuffix('-gate')}-{mode}-{seed}.csv"
        cached_tool("mask_swap", ["score-gate", mode, seed], [graph, *fvc2002_inputs(mode, seed)], [path],
                    lambda stage: tool("mask_swap", "score-gate", graph, mode, seed, stage/path.name))
        row=read(path)[0]
        ordinary=next(r for r in read(PREVIOUS/f"dev-{method}-0.csv") if
                      (r["db"],r["mode"],int(r["seed"]))==(DBS[1],mode,seed))
        return dict(method=method,**row,gain_pp=100*(float(ordinary["eer"])-float(row["eer"])))
    pilot=[probe("hard","clean",0)]
    with ThreadPoolExecutor(2) as pool:
        pilot.extend(pool.map(lambda s:probe("hard","g40",s),DEV))
    if pilot[0]["gain_pp"]>=-.50 and all(r["gain_pp"]>0 for r in pilot[1:]):
        graphs["positive"] = gated_graph("positive")
        results=[]
        for method in MODELS:
            results.append(probe(method,"clean",0))
            with ThreadPoolExecutor(2) as pool:
                results.extend(pool.map(lambda sm:probe(method,sm[1],sm[0]),[(s,m) for s in DEV for m in NOISE]))
        return results
    return pilot


def select():
    baseline()
    audit_training()
    mask = read(WORK/"mask-swap.csv")
    if {(int(r["seed"]),r["arm"]) for r in mask}!={(s,a) for s in DEV for a in ("ordinary","own-mask","clean-mask")}:
        raise ValueError("Incomplete mask intervention")
    save("mask-swap.csv",mask)
    mask_scores={(int(r["seed"]),r["arm"]):100*float(r["eer"]) for r in mask}
    orient_rows = []
    if all(mask_scores[s,"own-mask"]-mask_scores[s,"clean-mask"]>=.50 for s in DEV):
        orient_rows = orientation()
    save("orientation-development.csv", orient_rows,
         ("method", "db", "seed", "mode", "genuine", "impostor", "eer", "threshold", "fn", "fp",
          "gate_fraction", "gain_pp"))
    expected={(d,s,m) for d in DBS for s in DEV for m in NOISE}|{(d,0,"clean") for d in DBS}
    all_rows,grid=[],[]
    reference_clean={}
    include_orientation = len(orient_rows) == len(MODELS) * (1 + len(DEV) * len(NOISE))
    for method,model in MODELS.items():
        for sensor,use_gate in [(s,g) for g in range(1+int(include_orientation)) for s in (0,1)]:
            tag=candidate_tag(method,sensor)+("-gate" if use_gate else "")
            rows=read(PREVIOUS/f"dev-{method}-{sensor}.csv")
            if use_gate:
                gated={(r["seed"],r["mode"]):r for r in orient_rows if r["method"]==method}
                for row in rows:
                    if row["db"]==DBS[1]:
                        changed=gated[row["seed"],row["mode"]]
                        row.update({k:changed[k] for k in ("eer","threshold","fn","fp")})
            if len(rows)!=len(expected) or {(r["db"],int(r["seed"]),r["mode"]) for r in rows}!=expected:
                raise ValueError("Missing development cells")
            clean={r["db"]:100*float(r["eer"]) for r in rows if r["mode"]=="clean"}
            if tag==BASE: reference_clean=clean
            tests=[r for r in rows if r["mode"]!="clean"]
            g40=[r for r in tests if r["mode"]=="g40" and r["db"]==DBS[1]]
            grid.append(dict(tag=tag,method=method,sensor=sensor,orientation=use_gate,primary=mean(100*float(r["eer"]) for r in tests),
                             clean=mean(clean.values()),fvc2002_g40=mean(100*float(r["eer"]) for r in g40),
                             fn_g40=sum(int(r["fn"]) for r in g40),fp_g40=sum(int(r["fp"]) for r in g40),
                             eligible=clean_guard([clean[d]-reference_clean[d] for d in DBS])))
            all_rows.extend(dict(tag=tag,**r) for r in rows)
    save("development.csv",all_rows)
    save("development-grid.csv",grid)
    def preference(r):
        return r["primary"], int(r["method"]=="positive")+r["sensor"]+r["orientation"]
    best=min((r for r in grid if r["eligible"]),key=preference)
    model=MODELS[best["method"]]
    if best["orientation"]: model=WORK/(sha(model)+"-gate.onnx")
    locked=dict(**best,model=model.as_posix(),model_sha256=sha(model),seeds=SEEDS)
    path=REPORT/"selection.json"
    data=json.dumps(locked,indent=2)+"\n"
    if path.exists() and path.read_text()!=data: raise ValueError("Existing locked candidate differs")
    path.write_text(data)
    print(data,flush=True)


def evaluate(arm):
    def by_database(db):
        rows=[]
        conditions=[(0,"clean")]+[(s,m) for s in SEEDS for m in NOISE]
        for seed,mode in conditions:
            if mode!="mixed": capture(arm,arm,db,mode,seed)
            tag="sensor-final-"+arm
            tool("compare",tag,dll(arm),db,mode,seed,arm)
            results=read(file_for(tag,db,mode,seed))
            row = comparison_row(results, mode, mode)
            rows.append(dict(arm=arm,**row))
            if mode=="mixed":print("Native",arm,db,seed,flush=True)
        return rows
    with ThreadPoolExecutor(3) as workers:
        rows=[r for block in workers.map(by_database,DBS) for r in block]
    save(arm+"-native.csv",rows)


def verify_development(candidate):
    offline=read(REPORT/"development.csv")
    cells=[(db,0,"clean") for db in DBS]+[(DBS[1],s,"g40") for s in DEV]
    def compare_cell(cell):
        db,s,m=cell
        capture(candidate,candidate,db,m,s)
        name="sensor-development-"+candidate
        tool("compare",name,dll(candidate),db,m,s,candidate)
        row = comparison_row(read(file_for(name,db,m,s)), m, m)
        expected=next(r for r in offline if (r["tag"],r["db"],int(r["seed"]),r["mode"])==(candidate,db,s,m))
        difference=100*(float(row["eer"])-float(expected["eer"]))
        if abs(difference)>.05 or int(row["asymmetry"]) or int(row["fail"]):
            raise ValueError("Candidate DLL failed development parity")
        return dict(db=db,seed=s,mode=m,dll_eer=100*float(row["eer"]),offline_eer=100*float(expected["eer"]),
                    difference_pp=difference,fail=row["fail"],asymmetric=row["asymmetry"])
    # Create clean templates first. The comparer also reports clean/noisy comparisons.
    with ThreadPoolExecutor(2) as pool:
        clean=list(pool.map(compare_cell,cells[:3]))
        noisy=list(pool.map(compare_cell,cells[3:]))
    save("native-parity.csv",clean+noisy)


def compatibility(tag):
    """Exercise actual DLL exports with v1, v3, mixed, cross-sensor and corrupt headers."""
    def reader(arm,db):
        with (ROOT/"cache"/arm/f"{db}_clean_0.bin").open("rb") as f:
            records=[]
            for i in range(80):
                if struct.unpack("<II",f.read(8))!=(101+i//8,1+i%8):raise ValueError("Unexpected image order")
                roles=[]
                for _ in range(2):
                    size,ms=struct.unpack("<id",f.read(12))
                    if size!=2056:raise ValueError("Unexpected template size")
                    roles.append(f.read(size))
                records.append(roles)
        return records
    def export(arm):
        fn=ctypes.CDLL(str(dll(arm).resolve())).KISA_Compare
        fn.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.POINTER(ctypes.c_double),ctypes.POINTER(ctypes.c_int),ctypes.c_char_p]
        fn.restype=ctypes.c_int
        return fn
    def compare(fn,a,b):
        score=ctypes.c_double();error=ctypes.c_int();msg=ctypes.create_string_buffer(256)
        ok=fn(a,b,ctypes.byref(score),ctypes.byref(error),msg)
        return round(1000*score.value) if ok==1 and error.value==0 else -1
    base_fn,new_fn=export(BASE),export(tag)
    native=[reader(tag,db) for db in DBS]
    old=[reader(BASE,db) for db in DBS]
    rows=[]
    for d,db in enumerate(DBS):
        mismatch=0
        for i,x in enumerate(native[d]):
            for role,record in enumerate(x):
                if record[:8]!=b"DPTM"+bytes([3,d+1,0,2]):raise ValueError("Incorrect sensor metadata")
                same_extractor=tag=="sensor-hard" or (tag=="sensor-hard-gate" and d!=1)
                if same_extractor and record[8:]!=old[d][i][role][8:]:
                    raise ValueError("Sensor weighting changed the extracted features")
            for j in range(i+1,80):
                a,b=old[d][i][0],native[d][j][1]
                legacy=b"DPTM\x01\x00\x00\x02"+b[8:]
                expected=compare(base_fn,a,legacy)
                if min(expected,compare(new_fn,a,b))<0:raise ValueError("Unexpected v1 rejection")
                mismatch+=compare(new_fn,a,b)!=expected or compare(new_fn,b,a)!=expected
                mismatch+=compare(new_fn,a,legacy)!=expected
        a,b=native[d][0][0],native[(d+1)%3][1][1]
        legacy_header=b"DPTM\x01\x00\x00\x02"
        want=compare(base_fn,legacy_header+a[8:],legacy_header+b[8:])
        if compare(new_fn,a,b)!=want or compare(new_fn,b,a)!=want:raise ValueError("Cross-sensor fallback failed")
        for version,sensor in ((3,0),(3,4),(4,1)):
            if compare(new_fn,a[:4]+bytes([version,sensor])+a[6:],b)!=-1:raise ValueError("Accepted corrupt header")
        if mismatch or compare(base_fn,a,b)!=-1:raise ValueError("Template compatibility failed")
        rows.append(dict(arm=tag,db=db,templates=160,bytes=2056,v1_v3_pairs=3160,legacy_score_mismatches=mismatch,
                         cross_sensor_fallback="passed",malformed_rejected=3))
    save("compatibility.csv",rows)


def final():
    baseline()
    best=json.loads((REPORT/"selection.json").read_text())
    model=Path(best["model"])
    if sha(model)!=best["model_sha256"] or list(SEEDS)!=best["seeds"]:
        raise ValueError("Locked model or seeds changed")
    candidate=best["tag"]
    if candidate==BASE:
        raise ValueError("No development improvement")
    if not dll(candidate).is_file():
        build(candidate,model,best["sensor"])
    artifacts=[]
    for arm,onnx in ((BASE,MODELS["hard"]),(candidate,model)):
        artifacts.append(dict(arm=arm,dll_sha256=sha(dll(arm)),model_sha256=embedded_model_hash(dll(arm),onnx),
                              runtime_sha256=sha(dll(arm).parent/"onnxruntime.dll")))
    if len({r["runtime_sha256"] for r in artifacts})!=1:raise ValueError("Different runtimes")
    save("artifacts.csv",artifacts)
    verify_development(candidate)
    for seed in SEEDS: tool("capture","id-images",seed,0)
    for arm in (candidate,BASE): evaluate(arm)
    if best["sensor"]: compatibility(candidate)


def report():
    selection=json.loads((REPORT/"selection.json").read_text())
    candidate=selection["tag"]
    tables={arm:native_table(read(REPORT/(arm+"-native.csv")), arm, SEEDS)
            for arm in (BASE,candidate)}
    expected = tables[BASE].keys()
    def paired(db,condition,seeds,modes):
        return paired_metrics(tables[BASE], tables[candidate], db, condition, seeds, modes)
    totals=[]
    for db in (*DBS,"macro"):
        totals.extend([paired(db,"primary",SEEDS,NOISE),paired(db,"clean",[0],["clean"])])
        totals.extend(paired(db,m,SEEDS,[m]) for m in NOISE)
    seeds=[dict(seed=s,**paired("macro","primary",[s],NOISE)) for s in SEEDS]
    save("summary.csv",totals)
    save("seeds.csv",seeds)
    primary=paired("macro","primary",SEEDS,NOISE)
    wins=sum(r["gain_pp"]>0 for r in seeds)
    guard=clean_guard([-r["gain_pp"] for r in totals if r["db"] in DBS and r["condition"]=="clean"])
    decision=dict(candidate=candidate,gain_pp=primary["gain_pp"],wins=wins,clean_guard=guard,
                  passes=primary["gain_pp"]>=.20 and wins>=4 and guard,primary=primary)
    audits=[]
    prior=set()
    for path in [ROOT/f"manifest-{s}.csv" for s in (*DEV,7307,7321,7331,7349,7351,8303,8311,8329,8353,8363)]:
        prior.update(r["pixel_seed"] for r in read(path))
    for db in DBS:
        for i in range(12,24):
            prior.update(r["pixel_seed"] for r in read(ROOT/"id-study/features"/db/f"5119-draw{i}.csv"))
    for seed in SEEDS:
        path=ROOT/f"manifest-{seed}.csv"
        manifest=read(path)
        digest=sha(path)
        lookup={(r["database"],int(r["finger"]),int(r["shot"]),r["condition"]):r for r in manifest}
        unique={r["pixel_seed"] for r in manifest if r["condition"]!="mixed"}
        if len(lookup)!=1440 or len(unique)!=1200 or prior.intersection(unique):raise ValueError("Input overlap")
        prior.update(unique)
        for (db,f,shot,m),r in lookup.items():
            if sha(Path(r["path"]))!=r["tiff_sha256"]:raise ValueError("Changed TIFF")
            if m=="mixed" and lookup[db,f,shot,NOISE[(f-101+shot-1+seed)%5]]["tiff_sha256"]!=r["tiff_sha256"]:
                raise ValueError("Mixed folder differs from cached input")
        for asset in read(REPORT/"artifacts.csv"):
            for db in DBS:
                for m in NOISE[:-1]:
                    marker=ROOT/"cache"/asset["arm"]/f"{db}_{m}_{seed}.bin.id"
                    if marker.read_text().split()!=[asset["dll_sha256"],asset["runtime_sha256"],digest]:
                        raise ValueError("Template provenance mismatch")
        audits.append(dict(seed=seed,files=len(manifest),manifest_sha256=digest))
    save("test-inputs.csv",audits)
    branch_parity=[]
    ablations=[]
    for arm in (BASE,candidate):
        mismatches=0
        for db,s,m in sorted(expected):
            tagged=arm==candidate and selection["sensor"] and db==DBS[0]
            weight=".500000" if tagged else ".220000"
            native=tables[arm][db,s,m]
            rows=read(file_for("sensor-final-"+arm,db,m,s))
            other = comparison_row(rows, m, m, "0"+weight)
            mismatches+=any(native[k]!=other[k] for k in ("eer","threshold","genuine","impostor","fail"))
            for sensor in (0,1):
                scorer="0.500000" if sensor and db==DBS[0] else "0.220000"
                value = comparison_row(rows, m, m, scorer)
                ablations.append(dict(extractor=arm,sensor_weight=sensor,db=db,seed=s,mode=m,
                                      eer_pct=100*float(value["eer"])))
        branch_parity.append(dict(arm=arm,checked_cells=len(expected),metric_mismatches=mismatches))
    save("branch-parity.csv",branch_parity)
    if any(r["metric_mismatches"] for r in branch_parity):raise ValueError("Native sensor scoring mismatch")
    save("weight-ablation.csv",ablations)
    strong_errors=[]
    for s in SEEDS:
        for arm,table in tables.items():
            native=table[DBS[1],s,"g40"]
            threshold=round(1000*float(native["threshold"]))
            rows=read(file_for("sensor-final-"+arm,DBS[1],"g40",s,"pairs"))
            pairs=[r for r in rows if r["enroll_role"]==r["attempt_role"]=="g40"]
            if len(pairs)!=3160:raise ValueError("Missing strong-noise pairs")
            fn=fp=0
            for r in pairs:
                genuine=int(r["i"])//8==int(r["j"])//8
                accepted=int(r["forward"])>=threshold
                fn+=genuine and not accepted
                fp+=not genuine and accepted
            if abs((fn/280+fp/2880)/2-float(native["eer"]))>1e-9:
                raise ValueError("False accepts and rejects differ from native EER")
            strong_errors.append(dict(arm=arm,seed=s,threshold=threshold/1000,genuine_pairs=280,
                                      impostor_pairs=2880,false_rejects=fn,false_accepts=fp))
    save("strong-errors.csv",strong_errors)
    (REPORT/"decision.json").write_text(json.dumps(decision,indent=2)+"\n")
    print(json.dumps(decision),flush=True)


def timing():
    tag=json.loads((REPORT/"selection.json").read_text())["tag"]
    run(CMAKE,"--build",BUILD,"--target","noisy_timing")
    rows=[]
    for arm in (BASE,tag):
        name="sensor-study-"+arm
        tool("timing",name,dll(arm))
        rows.extend(read(ROOT/"timing"/(name+".csv")))
    save("timing.csv",rows)


if __name__=="__main__":
    stages={"prepare":prepare,"select":select,"final":final,"report":report,"timing":timing}
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=stages)
    stages[parser.parse_args().stage]()
