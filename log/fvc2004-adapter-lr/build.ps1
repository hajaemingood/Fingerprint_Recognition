param([Parameter(Mandatory=$true)][string]$Rate,[string]$Study=$PSScriptRoot)
$ErrorActionPreference='Stop'
$Study=(Resolve-Path $Study).Path
$plan=Get-Content "$Study/protocol.json" -Raw | ConvertFrom-Json
if($Rate -notin $plan.rates_in_run_order -or $Rate -notmatch '^[a-zA-Z0-9][a-zA-Z0-9.-]*$'){throw 'Unknown arm'}
$root=(Resolve-Path "$PSScriptRoot/../..").Path
Set-Location $root
$env:PATH="C:\msys64\ucrt64\bin;$env:PATH"
$work="build/$(Split-Path $Study -Leaf)"
$frozen=Get-Content log/fvc2004-reflection-typicality/frozen.json -Raw | ConvertFrom-Json
$options=foreach($item in $frozen.options.PSObject.Properties) {
    $value=$item.Value
    if($item.Name -eq 'FINGERPRINT_SENSOR_ADAPTER'){ $value=(Resolve-Path "$work/$Rate/package.h").Path }
    "-D$($item.Name)=$value"
}
$cm='build/dependencies/cmake/bin/cmake.exe'
& $cm -S build/fvc2004-reflection-typicality/source -B "$work/cmake" -G 'MinGW Makefiles' @options
if($LASTEXITCODE){throw 'DLL configuration failed'}
& $cm --build "$work/cmake" --target IndustryAlgorithm --parallel 4
if($LASTEXITCODE){throw 'DLL build failed'}
$dll=(Get-FileHash "$work/cmake/IndustryAlgorithm.dll").Hash.ToLowerInvariant()
$runtime=(Get-FileHash "$work/cmake/onnxruntime.dll").Hash.ToLowerInvariant()
$control=if($plan.baseline_arm){$plan.baseline_arm}else{'0.001'}
$releaseHash=if($plan.baseline_arm){$plan.baseline_sha256}else{$frozen.dll}
if(($Rate -eq $control) -ne ($dll -eq $releaseHash) -or $runtime -ne $frozen.runtime){throw "Build parity failed: $Rate $dll"}
$receipt=[ordered]@{rate=$Rate;dll=$dll;runtime=$runtime;coefficients=(Get-FileHash "$work/$Rate/package.h").Hash.ToLowerInvariant();protocol=(Get-FileHash "$Study/protocol.json").Hash.ToLowerInvariant()}
$receipt | ConvertTo-Json | Set-Content -Encoding ASCII "$Study/build-$Rate.json"
