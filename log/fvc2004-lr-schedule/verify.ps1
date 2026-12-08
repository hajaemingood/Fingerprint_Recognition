param([ValidateSet('development','official')][string]$Stage='development')
$ErrorActionPreference='Stop'
Set-Location (Resolve-Path "$PSScriptRoot/../..")
$plan=Get-Content "$PSScriptRoot/protocol.json" -Raw | ConvertFrom-Json
$chosen=Get-Content "$PSScriptRoot/selection.json" -Raw | ConvertFrom-Json
$folder="$PSScriptRoot/$Stage"
$summary=@(Import-Csv "$folder/summary.csv")
$control=@(Import-Csv "$folder/dist-cells.csv")
$arms=if($Stage -eq 'development'){@('dist')+$plan.rates_in_run_order}else{@('dist',$chosen.selected)}
$cellsPerArm=if($Stage -eq 'development'){13}else{93}
if($control.Count -ne $cellsPerArm){throw 'Incomplete control'}
$total=0
foreach($arm in $arms){
    $rows=@(Import-Csv "$folder/$arm-cells.csv")
    $changes=@(Import-Csv "$folder/$arm-changes.csv")
    if($rows.Count -ne $cellsPerArm){throw "Incomplete candidate $arm"}
    $flips=0
    for($i=0;$i -lt $rows.Count;$i++){
        $r=$rows[$i];$b=$control[$i]
        if($r.db -ne $b.db -or $r.condition -ne $b.condition -or $r.seed -ne $b.seed -or
           [int]$r.genuine -ne 280 -or [int]$r.impostor -ne 2880 -or
           [int]$r.compare_failures -or [int]$r.extract_failures){throw "Invalid cell $i of $arm"}
        if(([int]$r.fa-[int]$b.fa) -ne ([int]$r.new_fa-[int]$r.recovered_fa) -or
           ([int]$r.fr-[int]$b.fr) -ne ([int]$r.new_fr-[int]$r.recovered_fr)){throw "Error transitions differ in $i of $arm"}
        $total+=3160
        $flips+=[int]$r.new_fa+[int]$r.recovered_fa+[int]$r.new_fr+[int]$r.recovered_fr
    }
    if($flips -ne $changes.Count){throw "Wrong count of changed decisions for $arm"}
}
$lock=Get-Content 'log/fvc2004-reflection-typicality/frozen.json' -Raw | ConvertFrom-Json
if((Get-FileHash dist/IndustryAlgorithm.dll).Hash -ne $lock.dll -or (Get-FileHash dist/onnxruntime.dll).Hash -ne $lock.runtime){throw 'Deployment changed'}
$audit=[ordered]@{stage=$Stage;population='All 10 fingers, eight impressions per DB';cells_per_arm=$cellsPerArm;arm_count=$arms.Count;native_comparisons=$total;bytes_per_score_cell=6320;score_archive_sha256=(Get-FileHash "$folder/scores.zip").Hash.ToLowerInvariant();selected=$chosen.selected;dist_sha256=$lock.dll;protocol_sha256=$chosen.protocol}
if($Stage -eq 'development'){
    $matched=foreach($arm in $plan.rates_in_run_order | Where-Object {$_ -notin $plan.controls}){
        $matchedArm=$plan.schedules.$arm.matched
        $b=$summary | Where-Object arm -eq $matchedArm
        $r=$summary | Where-Object arm -eq $arm
        [PSCustomObject]@{arm=$arm;matched_constant=$matchedArm;clean_pp=[double]$r.clean_pct-[double]$b.clean_pct;noise_pp=[double]$r.noise_pct-[double]$b.noise_pct;fa_delta=[int]$r.fa-[int]$b.fa;fr_delta=[int]$r.fr-[int]$b.fr}
    }
    $matched | Export-Csv "$folder/mean-matched.csv" -Encoding UTF8 -NoTypeInformation
    $trace=@(Import-Csv "$PSScriptRoot/training-steps.csv")
    if($trace.Count -ne 140 -or @($trace|Where-Object step -eq 1|Select-Object -ExpandProperty loss_before_update -Unique).Count -ne 1){throw 'Initialization control failed'}
    $first=@($trace|Where-Object arm -eq '0.003');$step=@($trace|Where-Object arm -eq 'step')
    for($i=0;$i -le 4;$i++){if($first[$i].loss_before_update -ne $step[$i].loss_before_update){throw 'Constant LR prefix differs'}}
    if($first[5].loss_before_update -eq $step[5].loss_before_update){throw 'Switch did not affect first post-switch loss'}
    $audit.training_trace_steps=$trace.Count
    $audit.batch_sha256=$plan.training.batch_sha256
}else{
    $b=$summary | Where-Object {$_.db -eq 'FVC2004_DB1_B' -and $_.arm -eq 'dist'}
    $r=$summary | Where-Object {$_.db -eq 'FVC2004_DB1_B' -and $_.arm -eq $chosen.selected}
    $other=($summary|Where-Object {$_.db -ne 'FVC2004_DB1_B' -and $_.arm -ne 'dist'}|Measure-Object changed_scores -Sum).Sum
    $audit.other_db_score_differences=$other
    $audit.official_pass=($other -eq 0 -and [double]$r.clean_pct -lt [double]$b.clean_pct -and [double]$r.noise_pct -le [double]$b.noise_pct -and [int]$r.fa -le [int]$b.fa -and [int]$r.fr -le [int]$b.fr)
    $audit.candidate_sha256=(Get-FileHash 'build/fvc2004-lr-schedule/final/IndustryAlgorithm.dll').Hash.ToLowerInvariant()
    if($audit.candidate_sha256 -ne $chosen.dll){throw 'Final binary differs'}
}
$audit | ConvertTo-Json | Set-Content -Encoding ASCII "$folder/verification.json"
