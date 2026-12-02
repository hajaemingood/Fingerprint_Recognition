"""Build small handoff tables from observed native scores and the locked development decision."""
from analysis import DBS, NOISE, ROOT, REPORT, SPLIT, file_for, read, write
from collections import defaultdict
from pathlib import Path
from statistics import mean
import hashlib
import json
import struct
import sys

POSE=("rotate","shift","bright","contrast","flip")
ARCH={"baseline":"baseline","center":"center","median":"median","none":"none","weight":"weight","fixed":"fixed"}


def split_ids():
    return {(r["database"],int(r["finger"])):r["split"] for r in read(SPLIT)}


def diagnostics():
    ids=split_ids()
    feature_rows=[]
    failure_examples=[]
    shot_errors=[]
    input_rows=[]
    geometry_rows=[]
    center_rows=[]
    for db in DBS:
        folder=ROOT/"geometry"/db
        meta=read(folder/"images.csv")
        repeater={(r["mode"],r["finger"],r["shot"]):r for r in read(folder/"repeatability.csv")}
        geom=read(folder/"scores.csv")
        geo_pairs=read(folder/"pairs.csv")
        for mode in ("clean",)+NOISE:
            same=read(file_for("baseline",db,mode,0 if mode=="clean" else 2203,"pairs"))
            same=[r for r in same if r["enroll_role"]==r["attempt_role"]]
            branch=[r for r in same if all(ids[db,101+int(r[k])//8]=="development" for k in ("i","j"))]
            for same_finger in (True,False):
                subset=[r for r in branch if (int(r["i"])//8==int(r["j"])//8)==same_finger]
                feature_rows.append(dict(db=db,condition=mode,genuine=int(same_finger),n=len(subset),
                      mean_texture=mean(float(r["texture"]) for r in subset),mean_minutiae=mean(float(r["minutiae"]) for r in subset)))
            if mode!="mixed":
                rows=[r for r in meta if r["mode"]==mode]
                assert len(rows)==80
                center_rows.append(dict(db=db,condition=mode,n=80,mean_drift_px=mean(float(r["center_drift"]) for r in rows),
                                     hit_limit=sum(int(r["clamped"]) for r in rows),skipped=sum(int(r["fallback"]) for r in rows)))
                rows=[r for r in rows if ids[db,int(r["finger"])]=="development"]
                recovered=[repeater[mode,r["finger"],r["shot"]] for r in rows]
                input_rows.append(dict(db=db,condition=mode,n=len(rows),raw_mae_8bit=mean(float(r["raw_mae"]) for r in rows),
                    input_mae_unit=mean(float(r["input_mae"]) for r in rows),mask_changed_frac=mean(float(r["mask_change"]) for r in rows),
                    binary_changed_frac=mean(float(r["binary_change"]) for r in rows),mean_peaks=mean(int(r["peaks"]) for r in rows),
                    repeatable=mean(int(r["repeatable"]) for r in recovered),unmatched_near_edge=mean(int(r["unmatched_near_mask_boundary"]) for r in recovered),
                    mean_peak_confidence=mean(float(r["mean_peak"]) for r in rows),map_extract_ms=mean(float(r["extract_ms"]) for r in rows)))
            for partition in ("development","confirmation"):
                for w in (0,.05,.15,.3,1.):
                    def metric(weight,condition):
                        return next(r for r in geom if float(r["weight"])==weight and r["split"]=="development" and r["condition"]==condition)
                    # Operating thresholds are learned on development only, separately for deep and fusion.
                    threshold=float(metric(w,mode)["threshold"])
                    base_threshold=float(metric(0,mode)["threshold"])
                    counts=[0,0]
                    for r in geo_pairs:
                        if r["mode"]!=mode or ids[db,101+int(r["i"])//8]!=partition: continue
                        genuine=r["genuine"]=="1"; dp=float(r["deep"]); valid=r["valid"]=="1"
                        fusion=(1-w)*dp+w*float(r["geo"]) if valid else dp if w<1 else -1
                        before=(int(dp*1000+.5)>=round(1000*base_threshold))==genuine
                        after=(int(fusion*1000+.5)>=round(1000*threshold))==genuine
                        counts[0]+=after and not before
                        counts[1]+=before and not after
                    row=next(r for r in geom if float(r["weight"])==w and r["split"]==partition and r["condition"]==mode)
                    geometry_rows.append(dict(**row,corrected=counts[0],spoiled=counts[1],decision_threshold=threshold))
            if db==DBS[1] and mode not in ("mixed","clean"):
                clean_pairs=read(file_for("baseline",db,"clean",0,"pairs"))
                clean={ (r["i"],r["j"]):r for r in clean_pairs}
                threshold=round(1000*float(next(r["threshold"] for r in read(file_for("baseline",db,"clean",0)) if r["split"]=="development" and r["scorer"]=="DLL")))
                groups=defaultdict(list)
                per_image=defaultdict(lambda:[0,0,0,0])
                for r in branch:
                    original=clean[r["i"],r["j"]];genuine=int(r["i"])//8==int(r["j"])//8
                    before=(int(original["forward"])>=threshold)==genuine
                    after=(int(r["forward"])>=threshold)==genuine
                    for side in ("i","j"):
                        counts=per_image[int(r[side])]
                        if not after:counts[0 if genuine else 1]+=1
                        if before and not after:counts[2 if genuine else 3]+=1
                    if not before:continue
                    group=("genuine" if genuine else "impostor")+("_stable" if after else "_broken")
                    groups[group].append((abs(int(r["forward"])-int(original["forward"])),r,original))
                for i,c in sorted(per_image.items()):
                    shot_errors.append(dict(db=db,condition=mode,finger=101+i//8,shot=i%8+1,threshold_1000=threshold,
                        noisy_false_reject=c[0],noisy_false_accept=c[1],new_false_reject=c[2],new_false_accept=c[3]))
                for name,examples in sorted(groups.items()):
                    _,r,original=max(examples,key=lambda t:t[0])
                    def image(key):
                        i=int(r[key]);return f"{101+i//8}_{i%8+1}"
                    failure_examples.append(dict(db=db,condition=mode,case=name,group_count=len(examples),i=image("i"),j=image("j"),
                        threshold=threshold,clean=int(original["forward"]),noisy=int(r["forward"]),
                        noisy_texture=r["texture"],noisy_minutiae=r["minutiae"],
                        input_pgm=f"experiments/noisy-kisa/geometry/{db}/{mode}-{image('i')}-input.pgm",
                        mask_pgm=f"experiments/noisy-kisa/geometry/{db}/{mode}-{image('i')}-mask.pgm",
                        binary_pgm=f"experiments/noisy-kisa/geometry/{db}/{mode}-{image('i')}-binary.pgm"))
    write("branch-distributions.csv",feature_rows)
    write("input-diagnostics.csv",input_rows)
    write("center-diagnostics.csv",center_rows)
    write("geometry-scores.csv",geometry_rows)
    write("fvc2002-error-cases.csv",failure_examples)
    write("fvc2002-errors-by-shot.csv",shot_errors)


def bank_failures(tag,db,mode,seed):
    if mode=="mixed":
        modes=NOISE[:-1]
        selected=[bank_failures(tag,db,m,seed) for m in modes]
        return [selected[(i//8+i%8+seed)%5][i] for i in range(80)]
    raw=(ROOT/"cache"/tag/f"{db}_{mode}_{seed}.bin").read_bytes()
    pos=0;out=[]
    for i in range(80):
        finger,shot=struct.unpack_from("<II",raw,pos);pos+=8
        assert i==(finger-101)*8+shot-1
        flags=[]
        for role in range(2):
            size=struct.unpack_from("<i",raw,pos)[0];pos+=12+size
            flags.append(int(size==0))
        out.append(flags)
    assert pos==len(raw)
    return out


def final_tables():
    rows=[];summary=[];seen={};confirmation=[]
    if json.loads((REPORT/"development-selection.json").read_text())["geometry_weight"]>0:ARCH["geometry"]="geometry"
    if json.loads((REPORT/"decision.json").read_text())["adopted"]=="trained":
        ARCH.update({"trained":"trained","trained-only":"trained-only"})
    for arm in ARCH:
        for db in DBS:
            source=arm
            if arm=="center" and db!=DBS[2] or arm in ("median","none") and db!=DBS[1]:
                source="baseline"
            for seed in (0,3301,3307):
                for mode in (("clean",)+POSE if seed==0 else NOISE):
                    if arm in ("geometry","trained-only") and mode in POSE:continue
                    scores=read(file_for(source,db,mode,seed))
                    if arm in ("baseline","fixed") and mode in ("clean",)+NOISE:
                        confirmation.extend(dict(arm=arm,**r) for r in scores if r["split"]=="confirmation" and
                            r["scorer"]=="DLL" and r["enroll_condition"]==r["attempt_condition"])
                    selected=[r for r in scores if r["split"]=="all" and r["scorer"]=="DLL"]
                    assert len(selected)==(1 if mode=="clean" else 3)
                    for r in selected:
                        def failures(role,k):
                            c=r[role];s=0 if c=="clean" else seed
                            tag="baseline" if source=="weight" else source
                            key=tag,db,c,s
                            if key not in seen:seen[key]=bank_failures(*key)
                            return sum(f[k] for f in seen[key])
                        rows.append(dict(arm=arm,cache_source=source,**r,
                            enroll_failures_80=failures("enroll_condition",0),attempt_failures_80=failures("attempt_condition",1)))
    write("native-eer.csv",rows)
    write("identity-confirmation.csv",confirmation)
    both=[r for r in rows if r["enroll_condition"]==r["attempt_condition"]]
    for arm in ARCH:
        for db in DBS+("macro",):
            def chosen(a):
                return [r for r in both if r["arm"]==a and (db=="macro" or r["db"]==db)]
            subset=chosen(arm)
            for seed in (3301,3307,"mean"):
                def noisy(rr):
                    return [r for r in rr if r["condition"] in NOISE and (seed=="mean" or int(r["seed"])==seed)]
                cells=noisy(subset);base=noisy(chosen("baseline"))
                def val(rr,key):return mean(float(r[key]) for r in rr)
                clean=100*val([r for r in subset if r["condition"]=="clean"],"eer")
                primary=100*val(cells,"eer")
                summary.append(dict(arm=arm,db=db,seed=seed,clean_eer_pct=clean,primary_eer_pct=primary,
                        gain_pp=100*val(base,"eer")-primary,worst_cell_pct=100*max(float(r["eer"]) for r in cells),
                        failed_pairs=sum(int(r["fail"]) for r in cells),total_pairs=sum(int(r["genuine"])+int(r["impostor"]) for r in cells),
                        enroll_ms=val(cells,"enroll_ms"),attempt_ms=val(cells,"attempt_ms"),
                        match_us=val(cells,"match_us"),template_bytes=val(cells,"mean_bytes")))
    write("primary-summary.csv",summary)
    exhaustive=[];cost=[]
    tags=["baseline","fixed"]
    if (REPORT/"decision.json").exists() and json.loads((REPORT/"decision.json").read_text())["adopted"]=="trained":
        tags.append("trained")
    for tag in tags:
        for db in DBS:
            exhaustive.extend(dict(arm=tag,**r) for r in read(ROOT/"exhaustive"/tag/db/"summary.csv"))
            folder=ROOT/"exhaustive"/tag/db
            estimate=read(folder/"estimate.csv")[0]
            total=next(r for r in exhaustive if r["arm"]==tag and r["db"]==db and r["direction"]=="0" and r["subset"]=="including-derived")
            done=int(total["genuine"])+int(total["impostor"])
            cost.append(dict(arm=tag,db=db,**estimate,completed=done,remaining=int(estimate["unique_pairs"])-done))
    write("exhaustive.csv",exhaustive)
    write("exhaustive-cost.csv",cost)


if __name__=="__main__":
    {"diagnostics":diagnostics,"final":final_tables}[sys.argv[1]]()
