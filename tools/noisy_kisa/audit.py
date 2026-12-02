"""Check the bytes used by the capture harness and the mixed-folder assignments."""
from collections import Counter,defaultdict
from hashlib import sha256
from pathlib import Path
from itertools import combinations,product
from analysis import DBS,NOISE,ROOT,REPORT,file_for,read,write

def audit():
    path=ROOT/"manifest.csv"
    manifests=[path]
    if (ROOT/"manifest-4409.csv").exists():manifests.append(ROOT/"manifest-4409.csv")
    entries=[r for manifest in manifests for r in read(manifest)]; groups=defaultdict(list); index={}
    for row in entries:
        file=Path(row["path"])
        if sha256(file.read_bytes()).hexdigest()!=row["tiff_sha256"]:
            raise ValueError(f"Modified evaluation image {file}")
        coord=row["database"],int(row["finger"]),int(row["shot"]),int(row["base_seed"])
        key=coord+(row["condition"],)
        if key in index:raise ValueError(f"Duplicate input {key}")
        index[key]=row;groups[coord[0],coord[3],row["condition"]].append(row)
    cells=[]
    for (db,seed,mode),rows in sorted(groups.items()):
        counts=Counter(r["finger"] for r in rows)
        if len(counts)!=10 or set(counts.values())!={8}:raise ValueError("Incomplete folder")
        types=Counter(); per_finger=defaultdict(set)
        if mode=="mixed":
            for r in rows:
                f,s=int(r["finger"]),int(r["shot"])
                n=NOISE[(f-101+s-1+seed)%5]
                source=index[db,f,s,seed,n]
                if source["tiff_sha256"]!=r["tiff_sha256"] or source["pixel_seed"]!=r["pixel_seed"]:
                    raise ValueError("Mixed folder byte mismatch")
                types[n]+=1;per_finger[f].add(n)
            if set(types.values())!={16} or min(map(len,per_finger.values()))!=5:raise ValueError("Unbalanced mixture")
        cells.append(dict(db=db,seed=seed,condition=mode,images=len(rows),ids=len(counts),shots_per_id=8,
                          sha256_matches=len(rows),mixture_min_kinds_per_finger=5 if types else ""))
    write("manifest-audit.csv",cells)
    artifacts=manifests+[ROOT/"legacy"/"manifest.csv"]
    write("augmentation-hashes.csv",[dict(path=p.as_posix(),sha256=sha256(p.read_bytes()).hexdigest()) for p in artifacts if p.exists()])
    print(f"{len(entries)} files and {len(cells)} DB/condition/seed folders verified")

def final_audit():
    checks=[]
    def check(name,observed,expected):
        if observed!=expected:raise RuntimeError(f"{name}: {observed} vs expected {expected}")
        checks.append(dict(check=name,observed=observed,expected=expected))
    inputs={r["path"]:r["sha256"] for r in read(REPORT/"inputs.csv")}
    for p in ("dist/IndustryAlgorithm.dll","dist/onnxruntime.dll","models/release/deepprint_texminu_512.onnx"):
        path=Path(p)
        if path.parent==Path("dist"):
            path=ROOT/"dll/baseline"/path.name
        with path.open("rb") as stream:
            digest=sha256()
            for block in iter(lambda:stream.read(1048576),b""):digest.update(block)
        check(p,digest.hexdigest(),inputs[p])
    native=read(REPORT/"native-eer.csv")
    check("invalid native 80-image pair counts",sum((int(r["genuine"]),int(r["impostor"]))!=(280,2880) for r in native),0)
    historical=read(Path("log/fvc-input-alignment-screen-20261126/evaluation.csv"))
    center=[]
    for tag,label in (("baseline","native_baseline"),("center","alignment")):
        rows=read(file_for(tag,DBS[2],"clean",0))
        for split in ("development","confirmation","all"):
            current=next(r for r in rows if r["split"]==split and r["scorer"]=="DLL")
            old=next(r for r in historical if r["database"]==DBS[2] and r["split"]==split and r["candidate"]==label)
            native_pct=100*float(current["eer"])
            previous_pct=100*float(old["eer"])
            center.append(dict(arm=tag,split=split,previous_eer_pct=previous_pct,dll_eer_pct=native_pct,
                               difference_pp=native_pct-previous_pct,genuine=current["genuine"],impostor=current["impostor"]))
    write("center-reproduction.csv",center)
    parity=read(REPORT/"training-native-parity.csv")
    check("native held and cached EER differences above 1e-8 pp",sum(abs(float(r["difference_pp"]))>1e-8 for r in parity),0)
    if any(r["arm"]=="trained" for r in native):
        deploy=read(ROOT/"training"/"deploy-split.csv")
        check("final training unique original captures",len({(r["db"],r["finger"],r["shot"]) for r in deploy if r["role"]=="train"}),240)
        fresh=read(REPORT/"seen-capture-new-noise.csv")
        check("fresh noise result cells",len(fresh),3*3*6)
        check("invalid fresh noise pair counts",sum((int(r["genuine"]),int(r["impostor"]))!=(280,2880) for r in fresh),0)
    exhaustive=read(REPORT/"exhaustive.csv")
    for r in exhaustive:
        n=int(r["genuine"])+int(r["impostor"])
        expected={"including-derived":818560,"distinct-shot":808960,"same-shot":9600}
        if r["subset"] in expected:
            check(f"{r['arm']} {r['db']} {r['subset']} direction={r['direction']}",n,expected[r["subset"]])
        if r["subset"]=="including-derived" and r["direction"]=="0":
            folder=ROOT/"exhaustive"/r["arm"]/r["db"]
            shards=list(folder.glob("pairs-*.csv"))
            check(f"{r['arm']} {r['db']} raw CSV shards",len(shards),40)
            check(f"{r['arm']} {r['db']} bidirectional CSV rows",sum(p.read_bytes().count(b"\n")-1 for p in shards),818560)
    for stage,genuine,impostor,count in (("validation",10,90,672),("outer",10,180,1344)):
        rows=read(REPORT/f"training-{stage}-scores.csv")
        check(stage+" result cells",len(rows),count)
        check(stage+" invalid held comparison counts",sum((int(r["genuine"]),int(r["impostor"]))!=(genuine,impostor) for r in rows),0)
    split=read(REPORT/"training-validation-split.csv")
    pair_manifest=[]
    for f in range(4):
        for db in DBS:
            rows=[r for r in split if r["arm"]=="original" and r["db"]==db and int(r["fold"])==f]
            check(f"{db} fold={f} roles",dict(Counter(r["role"] for r in rows)),{"train":50,"validation":10,"outer":20})
            check(f"{db} fold={f} inner gallery count",sum(int(r["validation_gallery"]) for r in rows),10)
            outer=[r for r in rows if r["role"]=="outer"]
            gallery=[r for r in rows if r["validation_gallery"]=="1"]
            probe=[r for r in rows if r["role"]=="validation"]
            for stage,pairs in (("validation",product(gallery,probe)),("outer",combinations(outer,2))):
                for a,b in pairs:
                    pair_manifest.append(dict(fold=f,db=db,split=stage,enroll=f"{a['finger']}_{a['shot']}.tif",
                            probe=f"{b['finger']}_{b['shot']}.tif",genuine=int(a["finger"]==b["finger"])))
    write("capture-split-pairs.csv",pair_manifest)
    write("final-checks.csv",checks)

if __name__=="__main__":audit()
