$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot/../..").Path
Set-Location $root
$p=Get-Content "$PSScriptRoot/protocol.json" -Raw | ConvertFrom-Json
$selection=Get-Content "$PSScriptRoot/selection.json" -Raw | ConvertFrom-Json
$work="$root/build/$(Split-Path $PSScriptRoot -Leaf)"
$arms=@('dist','04-mean115','04-texture130','04-minutia130')
$cells=@(Import-Csv "$PSScriptRoot/04/development/dist-cells.csv")
$changed=foreach($cell in $cells){
    $packs=@{}
    foreach($arm in $arms){
        $path="$work/04/development/$arm/$($cell.db)-$($cell.condition)-$($cell.seed).u16"
        $packs[$arm]=[IO.File]::ReadAllBytes($path)
        if($packs[$arm].Length -ne 6320){throw 'Incomplete packed scores'}
    }
    for($finger=101;$finger -le 110;$finger++){
        for($shot=1;$shot -lt 8;$shot++){for($other=$shot+1;$other -le 8;$other++){
            $i=8*($finger-101)+$shot-1
            $j=8*($finger-101)+$other-1
            $offset=2*($i*(159-$i)/2+$j-$i-1)
            $r=[ordered]@{condition=$cell.condition;seed=$cell.seed;finger=$finger;shot_a=$shot;shot_b=$other;threshold=855}
            $flips=0
            foreach($arm in $arms){
                $r[$arm]=[BitConverter]::ToUInt16($packs[$arm],$offset)
                if(($r[$arm] -ge 855) -ne ($r.dist -ge 855)){$flips++}
            }
            if($flips){[PSCustomObject]$r}
        }}
    }
}
$changed|Export-Csv "$PSScriptRoot/branch-genuine-changes.csv" -NoTypeInformation -Encoding UTF8
$summary=foreach($arm in $arms[1..3]){
    $new=@($changed|Where-Object {$_.dist -ge 855 -and $_.$arm -lt 855})
    $rec=@($changed|Where-Object {$_.dist -lt 855 -and $_.$arm -ge 855})
    $native=@(Import-Csv "$PSScriptRoot/04/development/$arm-cells.csv")
    if($new.Count -ne ($native|Measure-Object new_fr -Sum).Sum -or $rec.Count -ne ($native|Measure-Object recovered_fr -Sum).Sum){throw 'Genuine pair replay mismatch'}
    [PSCustomObject]@{arm=$arm;new_fr=$new.Count;recovered_fr=$rec.Count;mean_control_new_fr_also_rejected=@($new|Where-Object {$_.'04-mean115' -lt 855}).Count;new_fr_beyond_mean_control=@($new|Where-Object {$_.'04-mean115' -ge 855}).Count}
}
$summary|Export-Csv "$PSScriptRoot/branch-summary.csv" -NoTypeInformation -Encoding UTF8
$stages=@('development')
if($selection.selected -and (Test-Path "$PSScriptRoot/official/verification.json")){$stages+='official'}
$g40=foreach($stage in $stages){
    $folder=if($stage -eq 'official'){"$PSScriptRoot/official"}else{"$PSScriptRoot/02/development"}
    foreach($file in Get-ChildItem -LiteralPath $folder -Filter '*-cells.csv'){
        Import-Csv $file.FullName | Where-Object {$_.db -eq 'FVC2002_DB2_B' -and $_.condition -eq 'g40'} | Select-Object @{n='stage';e={$stage}},arm,seed,eer_pct,fixed,fa,fr,new_fa,recovered_fa,new_fr,recovered_fr
    }
}
$g40|Export-Csv "$PSScriptRoot/strong-noise.csv" -NoTypeInformation -Encoding UTF8
$released=Import-Csv 'log/fvc-lr-refinement/deployment/package.csv'
if(($released|Where-Object role -eq dll).sha256 -ne (Get-FileHash 'dist/IndustryAlgorithm.dll').Hash -or
   ($released|Where-Object role -eq runtime).sha256 -ne (Get-FileHash 'dist/onnxruntime.dll').Hash){throw 'Release receipt mismatch'}
$history=@(Import-Csv 'log/fvc-lr-refinement/deployment/cells.csv')
$fixture=@(Import-Csv $p.reference_file)
if($history.Count -ne 93 -or $fixture.Count -ne 93){throw 'Historical official cells incomplete'}
$baseline=foreach($db in $p.official.dbs){
    foreach($mode in @('clean')+$p.development.conditions){
        $seeds=if($mode -eq 'clean'){@(0)}else{$p.official.seeds}
        $cells=foreach($seed in $seeds){
            $cell=@($history|Where-Object {$_.db -eq $db -and $_.mode -eq $mode -and $_.seed -eq $seed})
            $expected=@($fixture|Where-Object {$_.db -eq $db -and $_.mode -eq $mode -and $_.seed -eq $seed})
            if($cell.Count -ne 1 -or $expected.Count -ne 1 -or $cell[0].fa -ne $expected[0].fa -or $cell[0].fr -ne $expected[0].fr -or
               [math]::Abs([double]$cell[0].eer_pct-[double]$expected[0].eer_pct) -gt 1e-12 -or [int]$cell[0].genuine -ne 280 -or
               [int]$cell[0].impostor -ne 2880 -or [int]$cell[0].score_differences -or [int]$cell[0].extract_failures -or [int]$cell[0].compare_failures){throw 'Historical reference mismatch'}
            $cell[0]
        }
        [PSCustomObject]@{db=$db;condition=$mode;cells=@($cells).Count;eer_pct=($cells|Measure-Object eer_pct -Average).Average;fa=($cells|Measure-Object fa -Sum).Sum;fr=($cells|Measure-Object fr -Sum).Sum;source='verified deployment CSV, reused'}
    }
}
$baseline|Export-Csv "$PSScriptRoot/release-conditions.csv" -NoTypeInformation -Encoding UTF8
