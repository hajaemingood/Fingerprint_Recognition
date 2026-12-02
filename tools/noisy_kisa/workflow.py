"""Windows research entry point. Run at the repository root with the standard Python library."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

from analysis import DBS, NOISE, REPORT, ROOT, development, file_for, read, training_selection, verify, write

BUILD=ROOT/"research"
CMAKE=Path("build/dependencies/cmake/bin/cmake.exe")
BASE=ROOT/"dll/baseline/IndustryAlgorithm.dll"
ONNX=Path("models/release/deepprint_texminu_512.onnx")
PROFILE=Path("tools/noisy_kisa")
POSE=("rotate","shift","bright","contrast","flip")
FINAL=(3301,3307)
TORCH=Path("experiments/dependencies/torch-native/runtimes/win-x64/native")


def run(*args):
    for attempt in range(6):
        try:
            subprocess.run([str(arg) for arg in args],check=True)
            return
        except PermissionError as error:
            if getattr(error,"winerror",None) not in (32,33) or attempt==5:raise
            time.sleep(2**attempt)


def tool(name,*args):
    run(BUILD/f"noisy_{name}.exe",*args)


def sha(path):
    digest=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1048576),b""):
            digest.update(chunk)
    return digest.hexdigest()


def dll(tag):
    return BASE if tag=="baseline" else ROOT/"dll"/tag/"IndustryAlgorithm.dll"


def build_candidate(name,filter_tag="baseline",center_tag="baseline",weight=.22,model=ONNX):
    cmd=["powershell","-NoProfile","-ExecutionPolicy","Bypass","-File",PROFILE/"build-candidate.ps1",
         "-Name",name,"-Filter","bilateral" if filter_tag=="baseline" else filter_tag,"-Weight",str(weight),"-Model",model]
    if center_tag=="center":cmd.append("-Center")
    run(*cmd)


def prepare():
    if not (TORCH/"LibTorchSharp.dll").exists():run(CMAKE,"-P","tools/deepprint/prepare_training.cmake")
    run(CMAKE,"-S",".","-B",BUILD,"-G","MinGW Makefiles","-DCMAKE_BUILD_TYPE=Release","-DFINGERPRINT_BUILD_RESEARCH=ON",
        "-DCMAKE_CXX_COMPILER=C:/msys64/ucrt64/bin/g++.exe","-DCMAKE_MAKE_PROGRAM=C:/msys64/ucrt64/bin/mingw32-make.exe",
        "-DFINGERPRINT_BUILD_GUI=OFF","-DBUILD_TESTING=OFF",f"-DFINGERPRINT_TORCH_NATIVE_DIR={TORCH.resolve()}")
    run(CMAKE,"--build",BUILD,"--parallel","3","--target","augment_fvc",*("noisy_"+x for x in ("legacy","capture","compare","held","exhaustive","map_model","map_study","fold_train","metric_check","compatibility","fold_choices","timing")))
    shutil.copyfile("dist/onnxruntime.dll",BUILD/"onnxruntime.dll")
    tool("metric_check")
    if not (ROOT/"manifest.csv").exists():tool("capture","images")
    from audit import audit
    audit()
    if not (ROOT/"map.onnx").exists():tool("map_model",ONNX,"experiments/dependencies/best_model.pyt",ROOT/"map.onnx")


def capture(tag,source,db,mode,seed):
    tool("capture",dll(tag),ROOT/"cache"/source,mode,seed,db)


def score(tag,db,mode,seed,source=None):
    tool("compare",tag,dll(tag),db,mode,seed,source or tag)


def baseline():
    if sha(BASE) != "dc28157c92dda32d418feec442f20944a7a929c573dd03e38f69041e40f3c872":
        raise ValueError("Historical baseline DLL SHA-256 mismatch")
    for seed in (0,2203,1103)+FINAL:
        for mode in (("clean",)+POSE if seed==0 else NOISE[:-1]):
            for db in DBS:
                capture("baseline","baseline",db,mode,seed)
                score("baseline",db,mode,seed)
        if seed:
            for db in DBS:score("baseline",db,"mixed",seed)
    verify()


def ablations():
    for name,db in (("median",DBS[1]),("none",DBS[1]),("center",DBS[2])):
        if not dll(name).exists():build_candidate(name,name if name!="center" else "baseline",name if name=="center" else "baseline")
        for seed in (0,2203)+FINAL:
            for mode in (("clean",)+POSE if seed==0 else NOISE[:-1]):
                capture(name,name,db,mode,seed)
                score(name,db,mode,seed)
            if seed:score(name,db,"mixed",seed)
    for db in DBS[:2]:
        capture("center","center",db,"clean",0);score("center",db,"clean",0)
    verify()
    for db in DBS:tool("map_study",db)


def fixed():
    decision=json.loads((REPORT/"fixed-selection.json").read_text())
    choice=decision["fixed"]
    if not dll("fixed").exists():build_candidate("fixed",choice["filter"],choice["center"],choice["texture_weight"])
    if not dll("weight").exists():build_candidate("weight",weight=decision["weight_only"])
    for seed in (0,)+FINAL:
        for mode in (("clean",)+POSE if not seed else NOISE[:-1]):
            for db in DBS:
                capture("fixed","fixed",db,mode,seed)
                score("fixed",db,mode,seed)
        if seed:
            for db in DBS:score("fixed",db,"mixed",seed)


def weight_scores():
    for seed in (0,)+FINAL:
        for mode in (("clean",)+POSE if not seed else NOISE):
            for db in DBS:
                score("weight",db,mode,seed,"baseline")


def geometry():
    decision=json.loads((REPORT/"development-selection.json").read_text())
    if not decision["geometry_weight"]:return
    if decision["geometry_weight"]!=.15:raise RuntimeError("Set the candidate DLL to the locked development fusion weight")
    if not dll("geometry").exists():
        run("powershell","-NoProfile","-ExecutionPolicy","Bypass","-File",PROFILE/"build-candidate.ps1",
            "-Name","geometry","-Geometry","-Model",ROOT/"map.onnx")
    for seed in (0,)+FINAL:
        for mode in (("clean",) if seed==0 else NOISE[:-1]):
            for db in DBS:
                capture("geometry","geometry",db,mode,seed)
                score("geometry",db,mode,seed)
        if seed:
            for db in DBS:score("geometry",db,"mixed",seed)
        else:tool("compatibility")


def legacy():
    # The repo's historical TIFF manifests are generated locally and are all reproducible.
    root=Path("experiments/augmentation")
    exe=BUILD/"augment_fvc.exe"
    for name,args in (("fvc-robustness-verify",("--robustness",)),
                      ("fvc-high-noise-seed42",("42","20","30","40")),("fvc-high-noise-seed43",("43","20","30","40"))):
        if not (root/name/"manifest.csv").exists():run(exe,"data/fvc",root/name,*args)
    tool("legacy")


def train():
    tool("fold_choices")
    tool("fold_train","validation")
    training_selection()
    tool("fold_train","outer")
    selection=json.loads((REPORT/"training-selection.json").read_text())
    if selection["family"]=="fixed" and selection["fixed"]!="frozen":tool("fold_train","package",selection["fixed"])


def held():
    selection=json.loads((REPORT/"training-selection.json").read_text())
    fold_settings=read(REPORT/"fold-feature-choice.csv")
    local=read(REPORT/"training-inner-folds.csv")
    inventory=[]
    jobs=[]
    for feature_set in ("baseline","fixed"):
        arm=selection[feature_set]
        # Even a rejected training hypothesis has a native held-capture control.
        if arm=="frozen" and feature_set=="baseline":arm="independent"
        targets={(fold,arm) for fold in range(4) if arm!="frozen"}
        targets.update((int(r["fold"]),r["arm"]) for r in local if r["feature_set"]==feature_set
                       and r["fold_selected"]=="True" and r["arm"]!="frozen")
        for fold,arm in sorted(targets):
            name=f"held-{feature_set}-{fold}-{arm}"
            model=ROOT/"training"/f"{fold}-{arm}.onnx"
            if not dll(name).exists():
                rule={r["db"]:r for r in fold_settings if int(r["fold"])==fold}
                kw={"filter_tag":rule[DBS[1]]["tag"],"center_tag":rule[DBS[2]]["tag"],"weight":rule[DBS[0]]["texture_weight"]} if feature_set=="fixed" else {}
                build_candidate(name,model=model,**kw)
            inventory.append(dict(tag=name,dll_sha256=sha(dll(name)),onnx_sha256=sha(model)))
            out=ROOT/"training"/"native"/f"{fold}-{arm}-{feature_set}.csv"
            if not out.exists():jobs.append((dll(name),fold,arm,feature_set))
    with ThreadPoolExecutor(max_workers=2) as workers:
        futures=[workers.submit(tool,"held",*job) for job in jobs]
        for future in futures:future.result()
    write("held-artifacts.csv",inventory)


def exhaustive():
    decision=REPORT/"decision.json"
    tags=["baseline","fixed"]
    if decision.exists() and json.loads(decision.read_text())["adopted"]=="trained":tags.append("trained")
    for tag in tags:
        for db in DBS:tool("exhaustive",tag,dll(tag),db)


def report():
    from summarize import diagnostics,final_tables
    from render_cases import render
    from publish import publish
    from audit import audit,final_audit
    audit()
    diagnostics()
    final_tables()
    final_audit()
    render()
    publish()


def timing():
    tags=["baseline","center","none","median","weight","geometry","fixed"]
    if (REPORT/"decision.json").exists() and json.loads((REPORT/"decision.json").read_text())["adopted"]=="trained":
        tags.extend(["trained-only","trained"])
    rows=[]
    for tag in tags:
        if not dll(tag).exists():continue
        tool("timing",tag,dll(tag))
        rows+=read(ROOT/"timing"/f"{tag}.csv")
    write("timing.csv",rows)


def status():
    for tag in ("baseline","median","none","center","fixed","geometry","trained","trained-only"):
        folder=ROOT/"cache"/tag
        complete=len(list(folder.glob("*.bin.id")))
        pending=[p.name for p in folder.glob("*.bin.tmp")]
        print(f"{tag}: {complete} cached DB folders; writing {', '.join(pending) or '-'}")
    print("Legacy training banks:",len(list((ROOT/"legacy").glob("*.f32.id"))),"/ 54")
    for s in ("validation","outer"):
        audit=ROOT/"training"/f"{s}-batches.csv"
        print(f"{s} fold/arm runs:",len(read(audit)) if audit.exists() else 0,"/ 16")
    for tag in ("baseline","fixed","trained"):
        for db in DBS:
            result=ROOT/"exhaustive"/tag/db
            print(tag,db,len(list(result.glob("*.hist"))),"/ 40 exhaustive shards")


def deploy():
    from decision import grade
    result=grade()
    if result["adopted"]!="trained":
        return
    arm=result["training_arm"]
    tool("fold_train","deploy",arm)
    settings=json.loads((REPORT/"fixed-selection.json").read_text())["fixed"]
    kwargs={"filter_tag":settings["filter"],"center_tag":settings["center"],"weight":settings["texture_weight"]} if result["training_family"]=="fixed" else {}
    model=ROOT/"training"/f"4-{arm}.onnx"
    if not dll("trained").exists():build_candidate("trained",model=model,**kwargs)
    if not dll("trained-only").exists():build_candidate("trained-only",model=model)
    if not (ROOT/"manifest-4409.csv").exists():tool("capture","deploy-images")
    def capture_database(tag,seeds,db):
        for seed in seeds:
            clean_modes=("clean",) if tag=="trained-only" else ("clean",)+POSE
            for mode in (clean_modes if not seed else NOISE[:-1]):
                capture(tag,tag,db,mode,seed);score(tag,db,mode,seed)
            if seed:score(tag,db,"mixed",seed)
    for tag,seeds in (("baseline",(4409,)),("fixed",(4409,)),("trained",(0,3301,3307,4409)),("trained-only",(0,3301,3307))):
        with ThreadPoolExecutor(max_workers=3) as workers:
            futures=[workers.submit(capture_database,tag,seeds,db) for db in DBS]
            for future in futures:future.result()
    collect_fresh()


def collect_fresh():
    rows=[]
    for tag in ("baseline","fixed","trained"):
        for db in DBS:
            for mode in NOISE:
                rows.extend(dict(arm=tag,**r) for r in read(file_for(tag,db,mode,4409)) if r["split"]=="all" and
                            r["scorer"]=="DLL" and r["enroll_condition"]==r["attempt_condition"])
    write("seen-capture-new-noise.csv",rows)


def main():
    stages=dict(prepare=prepare,baseline=baseline,ablations=ablations,legacy=legacy,selection=development,
                fixed=fixed,weight=weight_scores,geometry=geometry,train=train,held=held,deploy=deploy,exhaustive=exhaustive,timing=timing,report=report)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=(*stages,"all","status"))
    stage=parser.parse_args().stage
    if stage=="all":
        for fn in stages.values():fn()
    elif stage=="status":status()
    else:stages[stage]()


if __name__=="__main__":main()
