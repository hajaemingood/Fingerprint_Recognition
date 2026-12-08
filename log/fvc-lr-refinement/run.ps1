param([ValidateSet('development','official')][string]$Stage='development',[string]$Study=$PSScriptRoot)
$ErrorActionPreference='Stop'
Set-Location (Resolve-Path "$PSScriptRoot/../..")
$Study=(Resolve-Path $Study).Path
$plan=Get-Content "$Study/protocol.json" -Raw | ConvertFrom-Json
$work=(Resolve-Path "build/$(Split-Path $Study -Leaf)").Path
$tools='log/fvc2004-adapter-lr'
$trained=Import-Csv "$Study/training.csv"
$locked=Get-Content log/fvc2004-reflection-typicality/frozen.json -Raw | ConvertFrom-Json
if((Get-FileHash dist/IndustryAlgorithm.dll).Hash -ne $plan.baseline_sha256 -or (Get-FileHash dist/onnxruntime.dll).Hash -ne $locked.runtime){throw 'Release changed'}
function Score($stageName,$arm,$dll,$cache,$report){
    & "$work/score.exe" $stageName $arm $dll $cache $report
    if($LASTEXITCODE){throw "Failed $stageName $arm"}
}
function Build($arm){
    $r=$trained|Where-Object arm -eq $arm
    if($r.package_sha256 -ne (Get-FileHash "$work/$arm/package.h").Hash){throw 'Trained header changed'}
    & "$tools/build.ps1" $arm -Study $Study
}
if($Stage -eq 'development'){
    & C:/msys64/ucrt64/bin/g++.exe -std=c++17 -O3 -static -DNOMINMAX -Iinclude -Itools/evaluation -Itools/fvc -Itools/common "$tools/score.cpp" tools/evaluation/verification_metrics.cpp tools/fvc/tiff_image.cpp -lbcrypt -lole32 -lwindowscodecs -luuid -o "$work/score.exe"
    if($LASTEXITCODE){throw 'Native evaluator build failed'}
    $baselineArm=if($plan.baseline_arm){$plan.baseline_arm}else{'0.001'}
    $control=New-Item -ItemType Directory -Force "$work/$baselineArm"
    Copy-Item -LiteralPath "$work/04-control/package.h" -Destination "$($control.FullName)/package.h" -Force
    & "$tools/build.ps1" $baselineArm -Study $Study
    foreach($sensor in @('02','04')){
        $db=$plan.dbs.$sensor
        $cache=(New-Item -ItemType Directory -Force "$work/$sensor").FullName
        $report=(New-Item -ItemType Directory -Force "$Study/$sensor").FullName
        $templateCache=if($sensor -eq '02' -and $plan.baseline_arm){'build/fvc-lr-refinement/02/inputs'}else{'build/fvc2004-adapter-lr/inputs'}
        & "$tools/inputs.ps1" development -Study $Study -TemplateCache $templateCache -DevelopmentDb $db
        Copy-Item -LiteralPath "$work/development.tsv" -Destination "$cache/development.tsv" -Force
        Score development dist 'dist/IndustryAlgorithm.dll' $cache $report
        foreach($r in $plan.recipes | Where-Object {$_.sensor -eq $sensor -and !$_.id.EndsWith('control')}){
            Build $r.id
            Score development $r.id "$work/cmake/IndustryAlgorithm.dll" $cache $report
        }
    }
}else{
    $selection=Get-Content "$Study/selection.json" -Raw | ConvertFrom-Json
    if($selection.protocol -ne (Get-FileHash "$Study/protocol.json").Hash -or $selection.summary -ne (Get-FileHash "$Study/development.csv").Hash){throw 'Selection changed'}
    if(!$selection.selected){Write-Output 'No candidate met the development gate.';return}
    $arm=$selection.selected
    Build $arm
    if((Get-FileHash "$work/cmake/IndustryAlgorithm.dll").Hash -ne $selection.dll -or (Get-FileHash "$work/cmake/onnxruntime.dll").Hash -ne $selection.runtime){throw 'Frozen DLL changed'}
    $final=New-Item -Force -ItemType Directory "$work/final"
    foreach($file in @('IndustryAlgorithm.dll','onnxruntime.dll')){Copy-Item -LiteralPath "$work/cmake/$file" -Destination "$($final.FullName)/$file" -Force}
    & "$tools/inputs.ps1" official -Study $Study
    Score official dist 'dist/IndustryAlgorithm.dll' $work $Study
    Score official $arm "$($final.FullName)/IndustryAlgorithm.dll" $work $Study
    & "$tools/summarize.ps1" official -Study $Study
}
