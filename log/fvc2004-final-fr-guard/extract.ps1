. "$PSScriptRoot/common.ps1"
AssertHash "$work/cmake/IndustryAlgorithm.dll" $prior.dll
$list=foreach($mode in @('clean','g40','mixed')){
    $seed=if($mode -eq 'clean'){0}else{13513}
    $file=if($seed){'manifest-13513.csv'}else{'manifest.csv'}
    $rows=@(Import-Csv "experiments/noisy-kisa/$file"|Where-Object {$_.database -eq $protocol.training.db -and $_.condition -eq $mode -and [int]$_.base_seed -eq $seed}|Sort-Object @{e={[int]$_.finger}},@{e={[int]$_.shot}})
    if($rows.Count -ne 80){throw "Training manifest $mode"}
    foreach($row in $rows){@($mode,$row.finger,$row.shot,$row.path,$row.tiff_sha256) -join "`t"}
}
[IO.File]::WriteAllLines("$work/training.tsv",[string[]]$list)
Run 'C:/msys64/ucrt64/bin/g++.exe' @('-O3','-std=c++17','-static','-DNOMINMAX','-Iinclude','-Itools/fvc','-Itools/common','-Itools/evaluation',"$report/extract.cpp",'tools/fvc/tiff_image.cpp','-lbcrypt','-lole32','-lwindowscodecs','-luuid','-o',"$work/extract.exe")
Run "$work/extract.exe" @($work,$report,'dist/IndustryAlgorithm.dll',"$work/cmake/IndustryAlgorithm.dll")
