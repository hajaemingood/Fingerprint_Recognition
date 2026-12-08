. "$PSScriptRoot/common.ps1"
$native=@(Import-Csv "$report/native-training-pairs.csv")
if($native.Count -ne 840){throw 'Incomplete native controls'}
Run "$work/guard.exe" @('parity',$work,$report,$model,$banks)
Run "$work/guard.exe" @('zero',$work,$report,$model,$banks)
foreach($file in @('mixed.h','batches.csv','steps.csv')){
    AssertHash "$work/zero/$file" (Digest "$previous/04-minutia130/$file")
}
if(Test-Path "$work/candidate-started.json"){throw 'Candidate training already started in this experiment workspace'}
$stamp=[ordered]@{start_utc=[datetime]::UtcNow.ToString('o');protocol=(Digest "$report/protocol.json");native_parity=(Digest "$report/forward-parity.csv");zero_matrix=(Digest "$work/zero/mixed.h");trainer=(Digest "$work/guard.exe")}
$stamp|ConvertTo-Json|Set-Content "$work/candidate-started.json" -Encoding ASCII
Run "$work/guard.exe" @('candidate',$work,$report,$model,$banks)
AssertHash "$work/candidate/batches.csv" (Digest "$previous/04-minutia130/batches.csv")
function Section($file){
    $s=[IO.File]::ReadAllText($file).Replace("`r`n","`n")
    if(!$s.StartsWith("#pragma once`nnamespace fingerprint {")){throw 'Invalid coefficient section'}
    $s.Substring("#pragma once`n".Length).Replace('namespace fingerprint {','namespace fingerprint::fvc2004 {')
}
$release=[IO.File]::ReadAllText((Resolve-Path $package))
$old=Section "$banks/mixed.h"
if($release.IndexOf($old) -lt 0 -or $release.IndexOf($old) -ne $release.LastIndexOf($old)){throw 'Invalid FVC2004 section'}
[IO.File]::WriteAllText("$work/candidate/package.h",$release.Replace($old,(Section "$work/candidate/mixed.h")),[Text.UTF8Encoding]::new($false))
foreach($file in @('batches.csv','steps.csv','hinge.csv')){Copy-Item "$work/candidate/$file" "$report/$file" -Force}
$traces=@(Import-Csv "$report/hinge.csv")
if($traces.Count -ne 60 -or @(Import-Csv "$report/steps.csv").Count -ne 20 -or @(Import-Csv "$report/batches.csv").Count -ne 80){throw 'Training record count'}
$traces|Group-Object condition|ForEach-Object {[pscustomobject]@{condition=$_.Name;sampled=$_.Count;active=($_.Group|Measure-Object active -Sum).Sum;mean_hinge=($_.Group|Measure-Object hinge -Average).Average}}|Export-Csv "$report/hinge-summary.csv" -NoTypeInformation -Encoding UTF8
$paths=@('dist/IndustryAlgorithm.dll','dist/onnxruntime.dll',$package,$model,"$banks/mixed.h","$banks/0-clean.f32","$banks/13513-g40.f32","$banks/13513-mixed.f32","$previous/04-minutia130/package.h","$previous/04-minutia130/mixed.h","$work/zero/mixed.h","$work/candidate/mixed.h","$work/candidate/package.h","$work/guard.exe","$report/protocol.json","$report/guard.cpp","$report/extract.cpp",'tools/noisy_kisa/id_train.cpp','tools/noisy_kisa/branch_training.h','tools/deepprint/training.cpp','tools/deepprint/torch_tensor.h','build/fvc2004-reflection-typicality/source/src/api/kisa_api.cpp','log/fvc2004-reflection-typicality/frozen.json','experiments/noisy-kisa/manifest.csv','experiments/noisy-kisa/manifest-13513.csv')
$paths|ForEach-Object {[pscustomobject]@{path=$_;sha256=(Digest $_)}}|Export-Csv "$report/assets.csv" -NoTypeInformation -Encoding UTF8
Copy-Item "$work/candidate-started.json" "$report/training-run.json" -Force
