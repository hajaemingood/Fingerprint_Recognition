$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot/../..").Path
Set-Location $root
$plan=Get-Content "$PSScriptRoot/protocol.json" -Raw | ConvertFrom-Json
$work=(New-Item -Force -ItemType Directory 'build/fvc-lr-refinement').FullName
$research=(Resolve-Path 'experiments/noisy-kisa/research').Path
$env:PATH="C:\msys64\ucrt64\bin;$research;$env:PATH"
$lock=Get-Content 'log/fvc2004-reflection-typicality/frozen.json' -Raw | ConvertFrom-Json
$model=$lock.options.FINGERPRINT_DEEPPRINT_MODEL
$package=$lock.options.FINGERPRINT_SENSOR_ADAPTER
foreach($a in @(@($package,$lock.coefficients),@($model,$lock.model),@('dist/IndustryAlgorithm.dll',$plan.baseline_sha256),@('dist/onnxruntime.dll',$lock.runtime))){
    if((Get-FileHash $a[0]).Hash -ne $a[1]){throw "Frozen asset changed: $($a[0])"}
}
Push-Location $research
try{
    & C:/msys64/ucrt64/bin/g++.exe -O3 -DNDEBUG -DNOMINMAX -std=gnu++17 -static '@CMakeFiles/noisy_id_train.dir/includes_CXX.rsp' "$root/tools/noisy_kisa/id_train.cpp" "$root/tools/deepprint/training.cpp" '@CMakeFiles/noisy_id_train.dir/linkLibs.rsp' -o "$work/train.exe"
    if($LASTEXITCODE){throw 'C++ training build failed'}
}finally{Pop-Location}
function Section($file,$sensor){
    $s=[IO.File]::ReadAllText($file).Replace("`r`n","`n")
    if(!$s.StartsWith("#pragma once`nnamespace fingerprint {")){throw 'Invalid adapter header'}
    $s=$s.Substring("#pragma once`n".Length)
    if($sensor -eq '04'){$s=$s.Replace('namespace fingerprint {','namespace fingerprint::fvc2004 {')}
    $s
}
$release=[IO.File]::ReadAllText($package)
$batches=@{}
$traces=@()
$training=foreach($r in $plan.recipes){
    $sensor=$r.sensor
    $out=(New-Item -ItemType Directory -Force "$work/$($r.id)").FullName
    if($sensor -eq '04'){
        $banks="$root/experiments/noisy-kisa/all-sensor-60/FVC2004_DB1_B"
        $original="$banks/mixed.h"; $head='mixed.h'; $mode='mixed-adapter-prefix'
    }else{
        $banks="$root/experiments/noisy-kisa/fvc2002-sensor-adapter/banks"
        $original="$root/experiments/noisy-kisa/fvc2002-adapter-60/continued.h"; $head='continued.h'; $mode='continued-adapter-schedule'
    }
    $rates=for($t=0;$t -lt $r.steps;$t++){
        $value=[double]$r.start
        if($r.start -ne $r.end){$fraction=(1-[math]::Cos([math]::PI*($t/19.0)))/2; $value=$r.start+($r.end-$r.start)*$fraction}
        ([double]$value).ToString('R',[Globalization.CultureInfo]::InvariantCulture)
    }
    [IO.File]::WriteAllLines("$out/rates.txt",[string[]]$rates)
    & "$work/train.exe" $mode $model $banks $out "$out/rates.txt"
    if($LASTEXITCODE){throw "Training failed for $($r.id)"}
    $old=Section $original $sensor; $new=Section "$out/$head" $sensor
    if($release.IndexOf($old) -lt 0 -or $release.IndexOf($old) -ne $release.LastIndexOf($old)){throw "Missing sensor section $sensor"}
    $control=$r.id.EndsWith('control')
    if($control -ne ($old -ceq $new)){throw "Release control mismatch for $($r.id)"}
    [IO.File]::WriteAllText("$out/package.h",$release.Replace($old,$new),[Text.UTF8Encoding]::new($false))
    $hash=(Get-FileHash "$out/package.h").Hash.ToLowerInvariant()
    if($control -and $hash -ne $lock.coefficients){throw 'Control package mismatch'}
    $batch=[IO.File]::ReadAllLines("$out/batches.csv")
    if($control){$batches[$sensor]=$batch}
    if($batch.Count -ne 1+4*$r.steps){throw 'Batch count'}
    for($i=0;$i -lt $batch.Count;$i++){if($batch[$i] -cne $batches[$sensor][$i]){throw 'Sample order mismatch'}}
    $steps=@(Import-Csv "$out/steps.csv")
    if($steps.Count -ne $r.steps){throw 'Training trace count'}
    for($i=0;$i -lt $steps.Count;$i++){
        if([int]$steps[$i].step -ne $i+1 -or [double]$steps[$i].learning_rate -ne [double]$rates[$i]){throw 'Applied LR differs'}
        $traces+=[PSCustomObject]@{arm=$r.id;step=$steps[$i].step;lr=$steps[$i].learning_rate;loss=$steps[$i].loss_before_update}
    }
    [PSCustomObject]@{arm=$r.id;sensor=$sensor;steps=$r.steps;triplets=$batch.Count-1;package_sha256=$hash;sample_sha256=(Get-FileHash "$out/batches.csv").Hash.ToLowerInvariant()}
}
$prior=Get-Content log/fvc2004-lr-schedule/build-cosine-high.json -Raw | ConvertFrom-Json
if(($training|Where-Object arm -eq '04-high20').package_sha256 -ne $prior.coefficients){throw 'Prior full cosine mismatch'}
$former=@(Import-Csv log/fvc2004-lr-schedule/training-steps.csv|Where-Object arm -eq 'cosine-high')
foreach($step in $traces|Where-Object arm -like '04-high*'){
    $ref=$former[[int]$step.step-1]
    if($ref.loss_before_update -ne $step.loss -or $ref.learning_rate -ne $step.lr){throw 'Checkpoint trajectory mismatch'}
}
$training | Export-Csv "$PSScriptRoot/training.csv" -NoTypeInformation -Encoding UTF8
$traces | Export-Csv "$PSScriptRoot/training-steps.csv" -NoTypeInformation -Encoding UTF8
$paths=@('dist/IndustryAlgorithm.dll','dist/onnxruntime.dll',$model,$package,'tools/noisy_kisa/id_train.cpp','tools/deepprint/training.cpp','tools/deepprint/torch_tensor.h',
    'build/fvc2004-reflection-typicality/source/src/api/kisa_api.cpp','log/fvc2004-adapter-lr/score.cpp','log/fvc-lr-refinement/protocol.json')
foreach($bank in @('experiments/noisy-kisa/fvc2002-sensor-adapter/banks','experiments/noisy-kisa/all-sensor-60/FVC2004_DB1_B')){
    foreach($file in @('0-clean.f32','13513-g40.f32','13513-mixed.f32')){$paths+="$bank/$file"}
}
$paths|ForEach-Object {[PSCustomObject]@{path=$_;sha256=(Get-FileHash -LiteralPath $_).Hash.ToLowerInvariant()}}|Export-Csv "$PSScriptRoot/assets.csv" -NoTypeInformation -Encoding UTF8
