"""Run at the repository root on the Windows C++17 research machine."""
import argparse
import csv
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

from analysis import DBS, NOISE, file_for, read
from workflow import BUILD, CMAKE, ROOT, TORCH, build_candidate, capture, dll, run, sha, tool

WORK = ROOT / "id-study"
REPORT = Path("log/id-specialization")
BASE = "trained"
MODEL = ROOT / "training/4-independent.onnx"
DEV = (6121, 6127)
FINAL = (7307, 7321, 7331, 7349, 7351)
AUX = 6803
STRESS = ("g30", "compound")


def save(name, rows):
    rows = list(rows)
    with (REPORT / name).open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def populations(fn):
    with ThreadPoolExecutor(max_workers=3) as workers:
        list(workers.map(fn, DBS))


def images(seed, stress=False):
    if not (ROOT / f"manifest-{seed}.csv").is_file():
        tool("capture", "id-images", seed, int(stress))


def prepare():
    WORK.mkdir(parents=True, exist_ok=True)
    REPORT.mkdir(parents=True, exist_ok=True)
    if sha(dll(BASE)) != "6807bd4fec7c37bd35685eea534031996437ab848fcd16aab5c318bbaac18c7b" or sha(MODEL) != "662946f8cd8852e13f2085e1604f29896f933d7739de5d1bcd9904b861a55873":
        raise ValueError("Starting DLL/model differs from the registered baseline")
    originals = read(Path("log/noisy-kisa/originals.csv"))
    if len(originals) != 240:
        raise ValueError("Expected 240 source images")
    for r in originals:
        if sha(Path(r["path"])) != r["tiff_sha256"]:
            raise ValueError(r["path"])
    run(CMAKE, "-S", ".", "-B", BUILD, "-G", "MinGW Makefiles", "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_CXX_COMPILER=C:/msys64/ucrt64/bin/g++.exe",
        "-DCMAKE_MAKE_PROGRAM=C:/msys64/ucrt64/bin/mingw32-make.exe", "-DFINGERPRINT_BUILD_RESEARCH=ON",
        "-DFINGERPRINT_BUILD_GUI=OFF", "-DBUILD_TESTING=OFF", f"-DFINGERPRINT_TORCH_NATIVE_DIR={TORCH.resolve()}")
    run(CMAKE, "--build", BUILD, "--parallel", "3", "--target", "noisy_capture", "noisy_id_features", "noisy_id_train", "noisy_compare")
    tool("id_features", "graph")
    for seed in (*DEV, AUX):
        images(seed)
    def extract(db):
        tool("id_features", db, 0, "clean")
        tool("id_features", db, 5119, *(f"draw{i}" for i in range(18)))
        for seed in (*DEV, AUX):
            tool("id_features", db, seed, *NOISE[:-1])
    populations(extract)


def train_run(label, fold, steps, alpha, export=False):
    path = WORK / (label + ".csv")
    if not path.exists() or export and not (WORK / (label + ".onnx")).exists():
        tool("id_train", label, fold, steps, alpha, int(export))
    return read(path)


def clean_guard(delta):
    return mean(delta) <= .20 + 1e-10 and max(delta) <= .50 + 1e-10


def develop():
    tool("id_train","verify")
    records = []
    schedule_hashes = set()
    for label, alpha in (("a", 0), ("b005", .05), ("b020", .2)):
        records.extend(train_run(label, 4, 80, alpha))
        schedule_hashes.add(sha(WORK / (label+"-batches.csv")))
    if len(schedule_hashes) != 1:
        raise ValueError("A/B training draw order differs")
    save("development.csv", records)
    controls = {r["db"]:100*float(r["eer"]) for r in records if r["steps"]=="0" and r["mode"]=="clean"}
    grid = []
    for alpha in (0., .05, .2):
        for steps in (20,40,80):
            cells = [r for r in records if float(r["alpha"])==alpha and int(r["steps"])==steps]
            noisy = [r for r in cells if r["mode"] in NOISE]
            assert len(noisy)==36
            delta = [100*float(r["eer"])-controls[r["db"]] for r in cells if r["mode"]=="clean"]
            grid.append(dict(arm="id-a" if alpha==0 else "id-b", alpha=alpha, steps=steps,
                             development_eer_pct=mean(100*float(r["eer"]) for r in noisy),
                             clean_delta_pp=mean(delta), worst_clean_delta_pp=max(delta), eligible=clean_guard(delta)))
    save("development-grid.csv",grid)
    def rank(r):
        return (not r["eligible"],r["development_eer_pct"],r["alpha"],r["steps"])
    best={tag:min((r for r in grid if r["arm"]==tag),key=rank) for tag in ("id-a","id-b")}
    choice=min(best.values(),key=rank)
    locked=dict(selected=choice, arms=best, schedule_sha256=next(iter(schedule_hashes)))
    destination=REPORT/"selection.json"
    if destination.exists() and json.loads(destination.read_text())!=locked:
        raise ValueError("Development selection differs from the locked record")
    destination.write_text(json.dumps(locked,indent=2)+"\n")
    print("Development choice",choice,flush=True)
    from publish import embedded_model_hash
    artifacts=[]
    for tag,row in best.items():
        scores=train_run(tag,4,row["steps"],row["alpha"],True)
        before={(r["db"],r["seed"],r["mode"]):r["eer"] for r in records if float(r["alpha"])==row["alpha"] and int(r["steps"])==row["steps"]}
        for r in scores:
            if int(r["steps"])==row["steps"] and before[r["db"],r["seed"],r["mode"]]!=r["eer"]:
                raise ValueError("Checkpoint replay changed a development score")
        model=WORK/(tag+".onnx")
        if not dll(tag).exists():build_candidate(tag,"median","center",.22,model)
        artifacts.append(dict(arm=tag,dll=dll(tag).as_posix(),dll_sha256=sha(dll(tag)),
                              embedded_onnx_sha256=embedded_model_hash(dll(tag),model),
                              runtime_sha256=sha(dll(tag).parent/"onnxruntime.dll")))
    save("artifacts.csv",artifacts)


def selection():
    return json.loads((REPORT/"selection.json").read_text())


def aux():
    choice=selection()["selected"]
    results=[]
    old=read(Path("log/noisy-kisa/held-artifacts.csv"))
    for fold in range(4):
        digest=next(r["onnx_sha256"] for r in old if r["tag"]==f"held-fixed-{fold}-independent")
        if sha(ROOT/"training"/f"{fold}-independent.onnx") != digest:
            raise ValueError("Auxiliary initialization differs from the original six-capture checkpoint")
        results.extend(train_run(f"aux-{fold}",fold,choice["steps"],choice["alpha"]))
    save("held-capture.csv",results)


def sampled_native(tag, db, seed, mode):
    if mode!="mixed":capture(tag,tag,db,mode,seed)
    score_tag="id-reference" if tag==BASE else tag
    tool("compare",score_tag,dll(tag),db,mode,seed,tag)
    scores=read(file_for(score_tag,db,mode,seed))
    cell=next(r for r in scores if r["split"]=="all" and r["scorer"]=="DLL" and r["enroll_condition"]==r["attempt_condition"])
    if (int(cell["genuine"]),int(cell["impostor"]))!=(280,2880):
        raise ValueError("Native denominator differs from registered pair list")
    return dict(arm=tag,**cell)


def parity():
    locked=selection()
    development=read(REPORT/"development.csv")
    rows=[]
    for tag in (BASE,"id-a","id-b"):
        for db in DBS:
            for seed,mode in ([(0,"clean"),(DEV[0],"g40")] if db==DBS[1] else [(0,"clean")]):
                result=sampled_native(tag,db,seed,mode)
                control=locked["arms"].get(tag,dict(alpha=0,steps=0))
                offline=next(r for r in development if (r["db"],r["mode"],int(r["seed"]),int(r["steps"]),float(r["alpha"]))==
                             (db,mode,seed,control["steps"],control["alpha"]))
                rows.append(dict(arm=tag,db=db,seed=seed,mode=mode,native_eer_pct=100*float(result["eer"]),
                                 development_eer_pct=100*float(offline["eer"]),difference_pp=100*(float(result["eer"])-float(offline["eer"]))))
    save("native-parity.csv",rows)
    if max(abs(r["difference_pp"]) for r in rows)>.05:
        raise ValueError("Inspect inference/export parity before interpreting results")


def final():
    chosen=selection()["selected"]["arm"]
    rows=[]
    # Creation and access to the five test seeds begins after the development decision is locked.
    with ThreadPoolExecutor(max_workers=2) as workers:
        for future in [workers.submit(images,seed,True) for seed in FINAL]:
            future.result()
    def database(db):
        cells=[sampled_native(tag,db,0,"clean") for tag in (BASE,chosen)]
        for seed in FINAL:
            for tag in (BASE,chosen):
                for mode in (*NOISE,*STRESS):
                    cells.append(sampled_native(tag,db,seed,mode))
                print("Final DLL",tag,db,seed,flush=True)
        return cells
    with ThreadPoolExecutor(max_workers=3) as workers:
        for cells in workers.map(database,DBS):rows.extend(cells)
    save("native-final.csv",rows)


def main():
    from id_report import make_report
    stages=dict(prepare=prepare,develop=develop,aux=aux,parity=parity,final=final,report=make_report)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=[*stages,"all"],default="all",nargs="?")
    stage=parser.parse_args().stage
    if stage=="all":
        for action in stages.values():action()
    else:stages[stage]()


if __name__=="__main__":main()
