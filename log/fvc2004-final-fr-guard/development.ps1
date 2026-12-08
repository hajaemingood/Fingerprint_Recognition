. "$PSScriptRoot/common.ps1"
$dir=(New-Item -ItemType Directory -Force "$report/development").FullName
$assets=Import-Csv "$report/assets.csv"
AssertHash "$work/candidate/package.h" ($assets|Where-Object path -eq "$work/candidate/package.h").sha256
BuildAdapter "$work/candidate/package.h"
$receipt=[ordered]@{dll=(Digest "$work/cmake/IndustryAlgorithm.dll");runtime=(Digest "$work/cmake/onnxruntime.dll");coefficients=(Digest "$work/candidate/package.h");protocol=(Digest "$report/protocol.json");build_options='log/fvc2004-reflection-typicality/frozen.json';source=(Digest 'build/fvc2004-reflection-typicality/source/src/api/kisa_api.cpp')}
$receipt|ConvertTo-Json|Set-Content "$report/candidate-build.json" -Encoding ASCII
Run 'C:/msys64/ucrt64/bin/g++.exe' @('-std=c++17','-O3','-static','-DNOMINMAX','-Iinclude','-Itools/evaluation','-Itools/fvc','-Itools/common','log/fvc2004-adapter-lr/score.cpp','tools/evaluation/verification_metrics.cpp','tools/fvc/tiff_image.cpp','-lbcrypt','-lole32','-lwindowscodecs','-luuid','-o',"$work/score.exe")
& 'log/fvc2004-adapter-lr/inputs.ps1' development -Study $report -TemplateCache 'build/fvc2004-adapter-lr/inputs' -DevelopmentDb 'FVC2004_DB1_B' -ReferenceFile 'tests/fixtures/full-fvc/reference-lr150.csv'
$oldSelection=Get-Content "$history/selection.json" -Raw|ConvertFrom-Json
$oldDir="$history/04/development"
AssertHash "$oldDir/scores.zip" $oldSelection.archives.'04'
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive=[IO.Compression.ZipFile]::OpenRead((Resolve-Path "$oldDir/scores.zip"))
try{
    $entries=@{}; foreach($entry in $archive.Entries){$entries[$entry.FullName.Replace('\','/')]=$entry}
    foreach($arm in @('dist','04-minutia130')){
        $to=(New-Item -ItemType Directory -Force "$work/development/$arm").FullName
        $cells=@(Import-Csv "$oldDir/$arm-cells.csv")
        if($cells.Count -ne 13){throw 'Incomplete control cells'}
        foreach($c in $cells){
            $name="$($c.db)-$($c.condition)-$($c.seed).u16"
            $entry=$entries["$arm/$name"]
            if(!$entry -or $entry.Length -ne 6320){throw 'Invalid archived control entry'}
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry,"$to/$name",$true)
            AssertHash "$to/$name" $c.score_sha256
            [IO.File]::WriteAllText("$to/$name.sha256",$c.score_sha256)
        }
    }
}finally{$archive.Dispose()}
Run "$work/score.exe" @('development','candidate',"$work/cmake/IndustryAlgorithm.dll",$work,$report)
