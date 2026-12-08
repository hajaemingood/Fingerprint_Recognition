$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot/../..").Path
Set-Location $root
$p=Get-Content "$PSScriptRoot/protocol.json" -Raw | ConvertFrom-Json
$work=(New-Item -Force -ItemType Directory "build/$(Split-Path $PSScriptRoot -Leaf)").FullName
$research=(Resolve-Path 'experiments/noisy-kisa/research').Path
$env:PATH="C:\msys64\ucrt64\bin;$research;$env:PATH"
$lock=Get-Content 'log/fvc2004-reflection-typicality/frozen.json' -Raw | ConvertFrom-Json
$model=$lock.options.FINGERPRINT_DEEPPRINT_MODEL
foreach($a in @(@($p.package,$p.package_sha256),@($model,$lock.model),@('dist/IndustryAlgorithm.dll',$p.baseline_sha256),@('dist/onnxruntime.dll',$lock.runtime))){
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
$release=[IO.File]::ReadAllText((Resolve-Path $p.package))
$historical='build/fvc-lr-refinement'
$traces=@()
$bankPaths=@()
$trained=foreach($r in $p.recipes){
    $out=(New-Item -ItemType Directory -Force "$work/$($r.id)").FullName
    if($r.sensor -eq '02'){
        $banks="$root/experiments/noisy-kisa/fvc2002-sensor-adapter/banks"
        $head='continued.h'
        $original="$root/$historical/02-fixed150/$head"
        $previous="$historical/02-fixed150"
        $rates=foreach($rate in $r.stages){for($i=0;$i -lt 20;$i++){([double]$rate).ToString('R',[cultureinfo]::InvariantCulture)}}
        [IO.File]::WriteAllLines("$out/rates.txt",[string[]]$rates)
        & "$work/train.exe" continued-adapter-schedule $model $banks $out "$out/rates.txt"
    }else{
        $banks="$root/experiments/noisy-kisa/all-sensor-60/FVC2004_DB1_B"
        $head='mixed.h'
        $original="$banks/$head"
        $previous="$historical/04-control"
        $rates=@($r.texture)*20
        & "$work/train.exe" mixed-adapter-branches $model $banks $out $r.texture $r.minutia
    }
    if($LASTEXITCODE){throw "Training failed $($r.id)"}
    $bankPaths+=$banks
    $old=Section $original $r.sensor
    $new=Section "$out/$head" $r.sensor
    if($release.IndexOf($old) -lt 0 -or $release.IndexOf($old) -ne $release.LastIndexOf($old)){throw 'Sensor section mismatch'}
    [IO.File]::WriteAllText("$out/package.h",$release.Replace($old,$new),[Text.UTF8Encoding]::new($false))
    $hash=(Get-FileHash "$out/package.h").Hash.ToLowerInvariant()
    $batch=(Get-FileHash "$out/batches.csv").Hash.ToLowerInvariant()
    if($batch -ne (Get-FileHash "$previous/batches.csv").Hash -or @(Import-Csv "$out/batches.csv").Count -ne 4*$r.steps){throw 'Batch mismatch'}
    if($r.id.EndsWith('control') -ne ($hash -eq $p.package_sha256)){throw "Release section mismatch $($r.id)"}
    if($r.id -eq '04-mean115'){$previous="$historical/04-fixed115"}
    $steps=@(Import-Csv "$out/steps.csv")
    if($steps.Count -ne $r.steps){throw 'Step count'}
    $check=$r.id.EndsWith('control') -or $r.id -eq '04-mean115'
    if($check){
        if((Get-FileHash "$out/$head").Hash -ne (Get-FileHash "$previous/$head").Hash){throw 'Control matrix mismatch'}
        $former=@(Import-Csv "$previous/steps.csv")
    }
    for($i=0;$i -lt $steps.Count;$i++){
        $s=$steps[$i]
        if([int]$s.step -ne $i+1 -or [double]$s.learning_rate -ne [double]$rates[$i] -or
           ($r.sensor -eq '04' -and [double]$s.minutia_learning_rate -ne $r.minutia)){throw 'Applied rate mismatch'}
        if($check -and $s.loss_before_update -ne $former[$i].loss_before_update){throw 'Control loss mismatch'}
        $minutia=if($r.sensor -eq '04'){$s.minutia_learning_rate}else{$s.learning_rate}
        $traces+=[PSCustomObject]@{arm=$r.id;step=$s.step;texture_lr=$s.learning_rate;minutia_lr=$minutia;loss=$s.loss_before_update}
    }
    [PSCustomObject]@{arm=$r.id;sensor=$r.sensor;steps=$r.steps;triplets=4*$r.steps;package_sha256=$hash;sample_sha256=$batch}
}
$trained | Export-Csv "$PSScriptRoot/training.csv" -NoTypeInformation -Encoding UTF8
$traces | Export-Csv "$PSScriptRoot/training-steps.csv" -NoTypeInformation -Encoding UTF8
$paths=@('dist/IndustryAlgorithm.dll','dist/onnxruntime.dll',$model,$p.package,$p.reference_file,'tools/noisy_kisa/id_train.cpp','tools/deepprint/training.cpp','tools/deepprint/torch_tensor.h','build/fvc2004-reflection-typicality/source/src/api/kisa_api.cpp','log/fvc2004-adapter-lr/score.cpp',"$PSScriptRoot/protocol.json")
foreach($dir in $bankPaths|Sort-Object -Unique){foreach($file in @('0-clean.f32','13513-g40.f32','13513-mixed.f32')){$paths+="$dir/$file"}}
$paths|ForEach-Object {[PSCustomObject]@{path=$_;sha256=(Get-FileHash -LiteralPath $_).Hash.ToLowerInvariant()}}|Export-Csv "$PSScriptRoot/assets.csv" -NoTypeInformation -Encoding UTF8
