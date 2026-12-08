param([Parameter(Mandatory=$true)][ValidateSet('development','official')][string]$Stage,[string]$Study=$PSScriptRoot)
$ErrorActionPreference='Stop'
$Study=(Resolve-Path $Study).Path
Set-Location (Resolve-Path "$PSScriptRoot/../..")
$work="build/$(Split-Path $Study -Leaf)"
$config=Get-Content "$Study/protocol.json" -Raw | ConvertFrom-Json
$env:PATH="C:\msys64\ucrt64\bin;$env:PATH"
if((Get-FileHash dist/IndustryAlgorithm.dll).Hash -ne $config.baseline_sha256){throw 'Dist was changed'}
$templateCache=if($config.schedules){'build/fvc2004-adapter-lr/inputs'}
& "$PSScriptRoot/inputs.ps1" $Stage -Study $Study -TemplateCache $templateCache
& C:/msys64/ucrt64/bin/g++.exe -std=c++17 -O3 -static -DNOMINMAX -Iinclude -Itools/evaluation -Itools/fvc -Itools/common "$PSScriptRoot/score.cpp" tools/evaluation/verification_metrics.cpp tools/fvc/tiff_image.cpp -lbcrypt -lole32 -lwindowscodecs -luuid -o "$work/score.exe"
if($LASTEXITCODE){throw 'Could not compile native evaluator'}
& "$work/score.exe" $Stage dist dist/IndustryAlgorithm.dll $work $Study
if($LASTEXITCODE){throw 'Baseline failed'}
$rates=$config.rates_in_run_order
if($Stage -eq 'official'){
    $frozen=Get-Content "$Study/selection.json" -Raw | ConvertFrom-Json
    if((Get-FileHash "$Study/protocol.json").Hash -ne $frozen.protocol){throw 'Frozen protocol changed'}
    $rates=@($frozen.selected)
}
foreach($rate in $rates){
    & "$PSScriptRoot/build.ps1" $rate -Study $Study
    $pkg="$work/cmake"
    if($Stage -eq 'official'){
        if((Get-FileHash "$pkg/IndustryAlgorithm.dll").Hash -ne $frozen.dll){throw 'Frozen DLL changed'}
        $out=(New-Item -ItemType Directory -Force "$work/final").FullName
        foreach($file in @('IndustryAlgorithm.dll','onnxruntime.dll')){Copy-Item -LiteralPath "$pkg/$file" -Destination "$out/$file" -Force}
        $pkg=$out
    }
    & "$work/score.exe" $Stage $rate "$pkg/IndustryAlgorithm.dll" $work $Study
    if($LASTEXITCODE){throw "Candidate $rate failed"}
    if($rate -eq '0.001'){
        $rows=@(Import-Csv "$Study/$Stage/$rate-cells.csv")
        if($rows.Count -ne 13 -or ($rows | Measure-Object changed_scores -Sum).Sum -ne 0){throw 'Control score parity failed'}
    }
    if($Stage -eq 'development' -and $config.schedules -and $rate -in @('0.001','0.003')){
        $oldBuild=Get-Content "$PSScriptRoot/build-$rate.json" -Raw | ConvertFrom-Json
        $newBuild=Get-Content "$Study/build-$rate.json" -Raw | ConvertFrom-Json
        if($oldBuild.dll -ne $newBuild.dll -or $oldBuild.runtime -ne $newBuild.runtime){throw 'Historical control binary mismatch'}
        $old=@(Import-Csv "$PSScriptRoot/development/$rate-cells.csv")
        $new=@(Import-Csv "$Study/development/$rate-cells.csv")
        if($old.Count -ne 13 -or $new.Count -ne 13){throw 'Control cell count'}
        for($i=0;$i -lt 13;$i++){
            if($old[$i].score_sha256 -ne $new[$i].score_sha256){throw 'Historical control scores differ'}
        }
    }
}
