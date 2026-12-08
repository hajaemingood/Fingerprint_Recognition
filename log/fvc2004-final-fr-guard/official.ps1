. "$PSScriptRoot/common.ps1"
$f=Get-Content "$report/selection.json" -Raw|ConvertFrom-Json
AssertHash "$report/development.csv" $f.development_sha256
AssertHash "$report/protocol.json" $f.protocol
if(!$f.selected){Write-Output 'Development gate failed; no candidate official scores.';return}
$final=(New-Item -ItemType Directory -Force "$work/final").FullName
foreach($name in @('IndustryAlgorithm.dll','onnxruntime.dll')){Copy-Item "$work/cmake/$name" "$final/$name" -Force}
AssertHash "$final/IndustryAlgorithm.dll" $f.build.dll
AssertHash "$final/onnxruntime.dll" $f.build.runtime
AssertHash "$work/candidate/package.h" $f.build.coefficients
& 'log/fvc2004-adapter-lr/inputs.ps1' official -Study $report -ReferenceFile 'tests/fixtures/full-fvc/reference-lr150.csv'
Run "$work/score.exe" @('official','dist','dist/IndustryAlgorithm.dll',$work,$report)
Run "$work/score.exe" @('official','candidate',"$final/IndustryAlgorithm.dll",$work,$report)
& 'log/fvc2004-adapter-lr/summarize.ps1' official -Study $report
