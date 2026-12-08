$ErrorActionPreference='Stop'
$report=$PSScriptRoot
$root=(Resolve-Path "$report/../..").Path
Set-Location $root
$work=(New-Item -ItemType Directory -Force 'build/fvc2004-final-fr-guard').FullName
$history='log/fvc-lr-order-branches'
$previous='build/fvc-lr-order-branches'
$protocol=Get-Content "$report/protocol.json" -Raw|ConvertFrom-Json
$frozen=Get-Content 'log/fvc2004-reflection-typicality/frozen.json' -Raw|ConvertFrom-Json
$prior=Get-Content "$history/build-04-minutia130.json" -Raw|ConvertFrom-Json
$model=$frozen.options.FINGERPRINT_DEEPPRINT_MODEL
$banks="$root/experiments/noisy-kisa/all-sensor-60/FVC2004_DB1_B"
$research="$root/experiments/noisy-kisa/research"
$env:PATH="C:\msys64\ucrt64\bin;$research;$env:PATH"
function Digest($path){(Get-FileHash -LiteralPath $path).Hash.ToLowerInvariant()}
function AssertHash($path,$expected){if((Digest $path) -ne $expected){throw "Checksum mismatch $path"}}
function Run($exe,[string[]]$arguments){
    & $exe @arguments
    if($LASTEXITCODE){throw "$exe failed with $LASTEXITCODE"}
}
AssertHash "$report/protocol.json" 'f1910d0397ba2c173378e46fe0e312f62ddbcabcc1c30a5f4fe7916dcb948845'
AssertHash 'dist/IndustryAlgorithm.dll' $protocol.baseline.sha256
AssertHash 'dist/onnxruntime.dll' $frozen.runtime
AssertHash $model $frozen.model
$package='models/release/fvc-benchmark-adapters-lr150.h'
AssertHash $package '1c53e235441bd8a017c2a8adc7fc0d39f920125efb0dd8f4fd400db4a334af0a'
function BuildAdapter($header){
    $options=foreach($item in $frozen.options.PSObject.Properties){
        $v=$item.Value
        if($item.Name -eq 'FINGERPRINT_SENSOR_ADAPTER'){$v=(Resolve-Path $header).Path}
        "-D$($item.Name)=$v"
    }
    $cm='build/dependencies/cmake/bin/cmake.exe'
    Run $cm (@('-S','build/fvc2004-reflection-typicality/source','-B',"$work/cmake",'-G','MinGW Makefiles')+$options)
    Run $cm @('--build',"$work/cmake",'--target','IndustryAlgorithm','--parallel','4')
    AssertHash "$work/cmake/onnxruntime.dll" $frozen.runtime
}
