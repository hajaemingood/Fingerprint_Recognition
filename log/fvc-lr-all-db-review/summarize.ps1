$ErrorActionPreference='Stop'
Set-Location (Resolve-Path "$PSScriptRoot/../..")
$plan=Get-Content "$PSScriptRoot/protocol.json" -Raw | ConvertFrom-Json
$work='build/fvc-lr-all-db-review'
$result="$PSScriptRoot/review"
$arms=@('dist')+$plan.rates_in_run_order
$reference=@{}
foreach($r in Import-Csv tests/fixtures/full-fvc/reference.csv){$reference["$($r.db)/$($r.mode)/$($r.seed)"]=$r}
$dbs=$plan.official.dbs
$modes=$plan.official.conditions
$seeds=$plan.official.seeds
$rowsByArm=@{}
$summaries=@()
$conditions=@()
$binaries=@()
foreach($arm in $arms){
    $rows=@(Import-Csv "$result/$arm-cells.csv")
    $rowsByArm[$arm]=$rows
    $base=$rowsByArm.dist
    if($rows.Count -ne 93){throw "Incomplete evaluation for $arm"}
    $seen=@{}
    $flips=0
    for($i=0;$i -lt $rows.Count;$i++){
        $r=$rows[$i];$b=$base[$i]
        $key="$($r.db)/$($r.condition)/$($r.seed)"
        $ref=$reference[$key]
        if(!$ref -or $seen.ContainsKey($key) -or $arm -ne $r.arm -or $r.db -ne $b.db -or
           $r.condition -ne $b.condition -or $r.seed -ne $b.seed -or $r.fixed -ne $ref.fixed -or
           [int]$r.genuine -ne 280 -or [int]$r.impostor -ne 2880 -or [int]$r.extract_failures -or
           [int]$r.compare_failures -or $b.score_sha256 -ne $ref.scores_sha256 -or
           [math]::Abs([double]$ref.eer_pct-[double]$b.eer_pct) -gt 1e-12 -or
           $b.fa -ne $ref.fa -or $b.fr -ne $ref.fr){throw "Invalid cell $arm $key"}
        $seen[$key]=$true
        if((([int]$r.fa-[int]$b.fa) -ne ([int]$r.new_fa-[int]$r.recovered_fa)) -or
           (([int]$r.fr-[int]$b.fr) -ne ([int]$r.new_fr-[int]$r.recovered_fr))){throw "Bad error counts in $arm $key"}
        $flips+=[int]$r.new_fa+[int]$r.recovered_fa+[int]$r.new_fr+[int]$r.recovered_fr
        if(([int]$r.changed_scores -eq 0) -ne ($r.score_sha256 -eq $b.score_sha256)){throw "Score digest mismatch in $arm $key"}
    }
    if(@(Import-Csv "$result/$arm-changes.csv").Count -ne $flips){throw "Wrong number of decision changes for $arm"}
    $perDb=foreach($db in $dbs){
        $cells=@($rows | Where-Object db -eq $db)
        $clean=@($cells | Where-Object condition -eq clean)
        if($clean.Count -ne 1 -or $cells.Count -ne 31){throw "Missing cells in $db"}
        $noiseMeans=foreach($mode in $modes){
            $set=@($cells | Where-Object condition -eq $mode)
            if((($set.seed | Sort-Object) -join ',') -ne (($seeds | Sort-Object) -join ',')){throw "Missing seed in $arm $db $mode"}
            $v=($set | Measure-Object eer_pct -Average).Average
            $conditions+=[PSCustomObject]@{arm=$arm;db=$db;condition=$mode;eer_pct=$v;fa=($set|Measure-Object fa -Sum).Sum;fr=($set|Measure-Object fr -Sum).Sum}
            $v
        }
        [PSCustomObject]@{arm=$arm;db=$db;clean_pct=[double]$clean[0].eer_pct;noise_pct=($noiseMeans | Measure-Object -Average).Average;
            fa=($cells|Measure-Object fa -Sum).Sum;fr=($cells|Measure-Object fr -Sum).Sum;changed_scores=($cells|Measure-Object changed_scores -Sum).Sum}
    }
    $summaries+=$perDb
    $summaries+=[PSCustomObject]@{arm=$arm;db='macro';clean_pct=($perDb|Measure-Object clean_pct -Average).Average;noise_pct=($perDb|Measure-Object noise_pct -Average).Average;
        fa=($perDb|Measure-Object fa -Sum).Sum;fr=($perDb|Measure-Object fr -Sum).Sum;changed_scores=($perDb|Measure-Object changed_scores -Sum).Sum}
    $prior=if($arm -in @('0.0001','0.0003')){'fvc2004-adapter-lr'}else{'fvc2004-lr-schedule'}
    $historicalClean=Import-Csv "log/$prior/development/$arm-cells.csv" | Where-Object condition -eq clean
    $currentClean=$rows | Where-Object {$_.db -eq 'FVC2004_DB1_B' -and $_.condition -eq 'clean'}
    if($currentClean.score_sha256 -ne $historicalClean.score_sha256){throw "Prior clean scores differ for $arm"}
    $rate=if($arm -eq 'dist'){'0.001'}else{$arm}
    $receipt=Get-Content "log/$prior/build-$rate.json" -Raw | ConvertFrom-Json
    $binaries+=[PSCustomObject]@{arm=$arm;dll_sha256=$receipt.dll;runtime_sha256=$receipt.runtime;coefficients_sha256=$receipt.coefficients;frozen_receipt="log/$prior/build-$rate.json"}
}
$summaries | Export-Csv "$result/summary.csv" -Encoding UTF8 -NoTypeInformation
$conditions | Export-Csv "$result/conditions.csv" -Encoding UTF8 -NoTypeInformation
$binaries | Export-Csv "$result/binaries.csv" -Encoding UTF8 -NoTypeInformation
if(@($binaries.dll_sha256|Sort-Object -Unique).Count -ne $arms.Count){throw 'Duplicate binaries'}
$fvc04='FVC2004_DB1_B'
$base04=$summaries|Where-Object {$_.arm -eq 'dist' -and $_.db -eq $fvc04}
$gates=foreach($arm in $plan.rates_in_run_order){
    $r=$summaries|Where-Object {$_.arm -eq $arm -and $_.db -eq $fvc04}
    $other=($summaries|Where-Object {$_.arm -eq $arm -and $_.db -in $dbs[0..1]}|Measure-Object changed_scores -Sum).Sum
    $dev='log/fvc2004-lr-schedule/development/summary.csv'
    if($arm -in @('0.0001','0.0003')){$dev='log/fvc2004-adapter-lr/development/summary.csv'}
    $old=Import-Csv $dev
    $b=$old|Where-Object arm -eq 'dist'; $d=$old|Where-Object arm -eq $arm
    $devPass=([double]$d.clean_pct -lt [double]$b.clean_pct -and [double]$d.noise_13217 -le [double]$b.noise_13217 -and
        [double]$d.noise_13219 -le [double]$b.noise_13219 -and [int]$d.fa -le [int]$b.fa -and [int]$d.fr -le [int]$b.fr)
    $miss=@(if($other){'other_db_scores'};if($r.clean_pct -ge $base04.clean_pct){'clean'};if($r.noise_pct -gt $base04.noise_pct){'noise'};if($r.fa -gt $base04.fa){'fa'};if($r.fr -gt $base04.fr){'fr'})
    [PSCustomObject]@{arm=$arm;other_db_pair_differences=$other;fvc2004_clean_pp=$r.clean_pct-$base04.clean_pct;
        fvc2004_noise_pp=$r.noise_pct-$base04.noise_pct;fvc2004_fa_delta=$r.fa-$base04.fa;fvc2004_fr_delta=$r.fr-$base04.fr;
        five_seed_failed_rules=($miss -join '|');five_seed_pass=($miss.Count -eq 0);development_pass=$devPass;replacement=($devPass -and !$miss.Count)}
}
$gates | Export-Csv "$result/decisions.csv" -Encoding UTF8 -NoTypeInformation
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip="$result/scores.zip"
$staging="$zip.partial"
if(Test-Path $staging){throw 'Incomplete previous archive'}
[IO.Compression.ZipFile]::CreateFromDirectory((Resolve-Path "$work/review").Path,$staging)
$archive=[IO.Compression.ZipFile]::OpenRead($staging)
$digest=[Security.Cryptography.SHA256]::Create()
try{
    $index=@{}
    foreach($entry in $archive.Entries){$index[$entry.FullName.Replace('\','/')]=$entry}
    foreach($arm in $arms){foreach($r in $rowsByArm[$arm]){
        $entry=$index["$arm/$($r.db)-$($r.condition)-$($r.seed).u16"]
        if(!$entry -or $entry.Length -ne 6320){throw 'Wrong archived score count'}
        $stream=$entry.Open()
        try{$hash=[BitConverter]::ToString($digest.ComputeHash($stream)).Replace('-','')}finally{$stream.Dispose()}
        if($hash -ne $r.score_sha256){throw 'Archived score digest differs'}
    }}
}finally{$digest.Dispose();$archive.Dispose()}
Move-Item -LiteralPath $staging -Destination $zip -Force
if((Get-FileHash dist/IndustryAlgorithm.dll).Hash -ne $plan.baseline_sha256){throw 'Deployment hash changed'}
[ordered]@{unique_binaries=$arms.Count;cells_per_binary=93;pairs_per_binary=293880;native_comparisons=$arms.Count*293880;
    published_baseline_cells_reproduced=93;failed_extractions=0;failed_comparisons=0;verified_score_vectors=93*$arms.Count;
    archive_sha256=(Get-FileHash $zip).Hash.ToLowerInvariant();protocol_sha256=(Get-FileHash "$PSScriptRoot/protocol.json").Hash.ToLowerInvariant();
    deployed_sha256=$plan.baseline_sha256;replacement_candidates=@($gates|Where-Object replacement|ForEach-Object {$_.arm})
} | ConvertTo-Json | Set-Content -Encoding ASCII "$result/verification.json"
