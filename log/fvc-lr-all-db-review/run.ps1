param([ValidateSet('all','baseline','candidates')][string]$Stage='all')
$ErrorActionPreference='Stop'
Set-Location (Resolve-Path "$PSScriptRoot/../..")
$tools='log/fvc2004-adapter-lr'
$work='build/fvc-lr-all-db-review'
$plan=Get-Content "$PSScriptRoot/protocol.json" -Raw | ConvertFrom-Json
$release=Get-Content 'log/fvc2004-reflection-typicality/frozen.json' -Raw | ConvertFrom-Json
foreach($item in @(@('dist/IndustryAlgorithm.dll',$plan.baseline_sha256),@('dist/onnxruntime.dll',$release.runtime),
    @($release.options.FINGERPRINT_DEEPPRINT_MODEL,$release.model),@($release.options.FINGERPRINT_SENSOR_ADAPTER,$release.coefficients))){
    if((Get-FileHash -LiteralPath $item[0]).Hash -ne $item[1]){throw "Changed release file: $($item[0])"}
}
[void](New-Item -ItemType Directory -Force $work)
function Score($arm,$dll){
    & "$work/score.exe" review $arm $dll $work $PSScriptRoot
    if($LASTEXITCODE){throw "Native scorer failed for $arm"}
}
if($Stage -ne 'candidates'){
    & "$tools/inputs.ps1" review -Study $PSScriptRoot
    & C:/msys64/ucrt64/bin/g++.exe -std=c++17 -O3 -static -DNOMINMAX -Iinclude -Itools/evaluation -Itools/fvc -Itools/common "$tools/score.cpp" tools/evaluation/verification_metrics.cpp tools/fvc/tiff_image.cpp -lbcrypt -lole32 -lwindowscodecs -luuid -o "$work/score.exe"
    if($LASTEXITCODE){throw 'Native evaluator build failed'}
    Score dist 'dist/IndustryAlgorithm.dll'
}
if($Stage -ne 'baseline'){
    foreach($arm in $plan.rates_in_run_order){
        $previous=if($arm -in @('0.0001','0.0003')){'fvc2004-adapter-lr'}else{'fvc2004-lr-schedule'}
        $expected=Get-Content "log/$previous/build-$arm.json" -Raw | ConvertFrom-Json
        $header="build/$previous/$arm/package.h"
        if((Get-FileHash $header).Hash -ne $expected.coefficients){throw "Frozen coefficients changed for $arm"}
        if($arm -eq 'cosine-high'){
            $bin='build/fvc2004-lr-schedule/development-cosine-high'
        }elseif($arm -eq '0.003' -and (Test-Path 'build/fvc2004-adapter-lr/cmake/IndustryAlgorithm.dll') -and (Get-FileHash 'build/fvc2004-adapter-lr/cmake/IndustryAlgorithm.dll').Hash -eq $expected.dll){
            $bin='build/fvc2004-adapter-lr/cmake'
        }else{
            $dest=New-Item -ItemType Directory -Force "$work/$arm"
            Copy-Item -LiteralPath $header -Destination "$($dest.FullName)/package.h" -Force
            & "$tools/build.ps1" $arm -Study $PSScriptRoot
            $bin="$work/cmake"
        }
        if((Get-FileHash "$bin/IndustryAlgorithm.dll").Hash -ne $expected.dll -or
           (Get-FileHash "$bin/onnxruntime.dll").Hash -ne $expected.runtime){throw "Frozen binary mismatch for $arm"}
        Score $arm "$bin/IndustryAlgorithm.dll"
    }
}
