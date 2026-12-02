"""Apply the predeclared gates to frozen candidates and the held-capture training candidate."""
from analysis import DBS,NOISE,ROOT,REPORT,file_for,read,write
from statistics import mean
import json
import shutil


def robust(rows):
    cells=[100*float(r["eer"]) for r in rows if r["condition"] in NOISE]
    return mean(cells)


def grade():
    selection=json.loads((REPORT/"training-selection.json").read_text())
    fixed_settings=json.loads((REPORT/"fixed-selection.json").read_text())["fixed"]
    def native(tag,db,mode,seed):
        return next(r for r in read(file_for(tag,db,mode,seed)) if r["scorer"]=="DLL" and
                    r["split"]=="all" and r["enroll_condition"]==r["attempt_condition"])
    clean=[100*(float(native("fixed",db,"clean",0)["eer"])-float(native("baseline",db,"clean",0)["eer"])) for db in DBS]
    fixed_gains=[]
    for s in (3301,3307):
        fixed_gains.append(robust([native("baseline",db,m,s) for db in DBS for m in NOISE])-
                           robust([native("fixed",db,m,s) for db in DBS for m in NOISE]))
    fixed_pass=fixed_settings["eligible"] and min(fixed_gains)>0 and mean(clean)<=.20 and max(clean)<=.50
    family=selection["family"]; arm=selection[family]
    outer=read(ROOT/"training"/"outer-scores.csv")
    native_held=[]
    for path in sorted((ROOT/"training"/"native").glob("*.csv")):native_held+=read(path)
    write("training-native.csv",native_held)
    for stage in ("outer","validation"):
        for suffix in ("scores","split","batches"):
            shutil.copyfile(ROOT/"training"/f"{stage}-{suffix}.csv",REPORT/f"training-{stage}-{suffix}.csv")
    folded=[]
    policies=read(REPORT/"training-inner-folds.csv")
    for s in (3301,3307):
        for f in range(4):
            for feat in ("baseline","fixed"):
                train_arm=next(r["arm"] for r in policies if r["feature_set"]==feat and int(r["fold"])==f and r["fold_selected"]=="True")
                rows=[r for r in outer if int(r["fold"])==f and int(r["seed"])==s and r["feature_set"]==feat]
                selected=[r for r in rows if r["arm"]==train_arm]
                ref=[r for r in rows if r["arm"]=="frozen"]
                folded.append(dict(fold=f,seed=s,feature_set=feat,inner_choice=train_arm,
                        held_primary_pct=robust(selected),held_gain_vs_frozen_pp=robust(ref)-robust(selected)))
    write("training-nested.csv",folded)
    parity=[]
    for r in native_held:
        other=next(x for x in outer if all(x[k]==r[k] for k in ("fold","feature_set","db","arm","seed","condition")))
        parity.append(dict(fold=r["fold"],db=r["db"],seed=r["seed"],condition=r["condition"],feature_set=r["feature_set"],
                           arm=r["arm"],native_eer_pct=100*float(r["eer"]),cache_eer_pct=100*float(other["eer"]),
                           difference_pp=100*(float(r["eer"])-float(other["eer"]))))
    write("training-native-parity.csv",parity)
    candidate="fixed" if fixed_pass else "baseline"
    training_gains=[];train_clean=[];package_gains=[];package_clean=[];train_pass=False
    if arm!="frozen":
        native_rows=[r for r in native_held if r["feature_set"]==family and r["arm"]==arm]
        assert len(native_rows)==4*3*2*7
        control=[r for r in outer if r["arm"]=="frozen" and r["feature_set"]==family]
        for s in ("3301","3307"):
            training_gains.append(robust([r for r in control if r["seed"]==s])-robust([r for r in native_rows if r["seed"]==s]))
        for db in DBS:
            a=[float(r["eer"]) for r in native_rows if r["db"]==db and r["condition"]=="clean"]
            b=[float(r["eer"]) for r in control if r["db"]==db and r["condition"]=="clean"]
            train_clean.append(100*(mean(a)-mean(b)))
        train_pass=min(training_gains)>0 and mean(train_clean)<=.20 and max(train_clean)<=.50 and (family=="baseline" or fixed_pass)
        if family=="fixed":
            package_file=ROOT/"training"/"package-scores.csv"
            shutil.copyfile(package_file,REPORT/"training-package-held.csv")
            rows=[r for r in read(package_file) if r["feature_set"]=="package"]
            assert len(rows)==2*4*3*2*7
            for s in ("3301","3307"):
                package_gains.append(robust([r for r in rows if r["seed"]==s and r["arm"]=="frozen"])-
                                     robust([r for r in rows if r["seed"]==s and r["arm"]==arm]))
            for db in DBS:
                def clean_eer(a):
                    return mean(100*float(r["eer"]) for r in rows if r["arm"]==a and r["db"]==db and r["condition"]=="clean")
                package_clean.append(clean_eer(arm)-clean_eer("frozen"))
            train_pass=train_pass and min(package_gains)>0 and mean(package_clean)<=.20 and max(package_clean)<=.50
        if train_pass:candidate="trained"
    result=dict(adopted=candidate, fixed_pass=fixed_pass,fixed_gain_pp_by_seed=fixed_gains,fixed_clean_loss_pp_by_db=clean,
                training_family=family,training_arm=arm,training_pass=train_pass,training_gain_pp_by_seed=training_gains,
                training_clean_loss_pp_by_db=train_clean,package_held_gain_pp=package_gains,package_held_clean_loss_pp=package_clean)
    (REPORT/"decision.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    return result


if __name__=="__main__":print(grade())
