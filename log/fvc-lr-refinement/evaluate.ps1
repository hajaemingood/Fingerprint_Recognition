param([ValidateSet('development','official')][string]$Stage='development',[string]$Study=$PSScriptRoot)
$ErrorActionPreference='Stop'
Set-Location (Resolve-Path "$PSScriptRoot/../..")
$Study=(Resolve-Path $Study).Path
$work="build/$(Split-Path $Study -Leaf)"
$p=Get-Content "$Study/protocol.json" -Raw|ConvertFrom-Json
$protocolHash=(Get-FileHash "$Study/protocol.json").Hash.ToLowerInvariant()
function Sum($rows,$column){($rows|Measure-Object $column -Sum).Sum}
function Mean($rows,$column){($rows|Measure-Object $column -Average).Average}
function Key($r){"$($r.condition)/$($r.seed)/$($r.finger_a)/$($r.shot_a)/$($r.finger_b)/$($r.shot_b)"}
function CheckCells($rows,$base,$arms,$expected){
    if($rows.Count -ne $expected -or $base.Count -ne $expected){throw 'Incomplete cell count'}
    $seen=@{}; $flips=0
    for($i=0;$i -lt $expected;$i++){
        $r=$rows[$i];$b=$base[$i];$key="$($r.db)/$($r.condition)/$($r.seed)"
        if($seen[$key] -or $r.arm -ne $arms -or $r.db -ne $b.db -or $r.condition -ne $b.condition -or $r.seed -ne $b.seed -or $r.fixed -ne $b.fixed -or
            [int]$r.genuine -ne 280 -or [int]$r.impostor -ne 2880 -or [int]$r.extract_failures -or [int]$r.compare_failures){throw "Cell mismatch $arms $key"}
        $seen[$key]=$true
        if(([int]$r.fa-[int]$b.fa) -ne ([int]$r.new_fa-[int]$r.recovered_fa) -or ([int]$r.fr-[int]$b.fr) -ne ([int]$r.new_fr-[int]$r.recovered_fr) -or
            (([int]$r.changed_scores -eq 0) -ne ($r.score_sha256 -eq $b.score_sha256))){throw "Error transition mismatch $arms $key"}
        $flips+=[int]$r.new_fa+[int]$r.recovered_fa+[int]$r.new_fr+[int]$r.recovered_fr
    }
    $flips
}
if($Stage -eq 'development'){
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $all=@()
    $conditions=@()
    $totals=0
    foreach($sensor in @('04','02')){
        $folder="$Study/$sensor/development"
        $db=$p.dbs.$sensor
        $base=@(Import-Csv "$folder/dist-cells.csv")
        $old=if($p.reference_file){
            $archiveArm=if($sensor -eq '02'){'02-fixed150'}else{'dist'}
            Import-Csv "log/fvc-lr-refinement/$sensor/development/$archiveArm-cells.csv"
        }elseif($sensor -eq '04'){Import-Csv 'log/fvc2004-lr-schedule/development/dist-cells.csv'}else{
            Import-Csv 'log/fvc-full-nlm-ridges/A-dev-cells.csv' | Where-Object {$_.arm -eq 'dist' -and $_.direction -in @('clean','both')}
        }
        foreach($b in $base){
            $matches=if($p.reference_file -or $sensor -eq '04'){$old|Where-Object {$_.condition -eq $b.condition -and $_.seed -eq $b.seed}}else{$old|Where-Object {$_.mode -eq $b.condition -and $_.seed -eq $b.seed}}
            if(@($matches).Count -ne 1 -or [math]::Abs([double]$matches.eer_pct-[double]$b.eer_pct) -gt 1e-10 -or $matches.fa -ne $b.fa -or $matches.fr -ne $b.fr -or
                (($p.reference_file -or $sensor -eq '04') -and $matches.score_sha256 -ne $b.score_sha256)){throw "Historical baseline mismatch $sensor $($b.condition) $($b.seed)"}
        }
        $arms=@('dist')+@($p.recipes|Where-Object {$_.sensor -eq $sensor -and !$_.id.EndsWith('control')}|ForEach-Object {$_.id})
        $zip="$folder/scores.zip";$temp="$zip.partial"
        [IO.Compression.ZipFile]::CreateFromDirectory((Resolve-Path "$work/$sensor/development").Path,$temp)
        $archive=[IO.Compression.ZipFile]::OpenRead($temp)
        $hash=[Security.Cryptography.SHA256]::Create()
        try{
            $idx=@{}
            foreach($e in $archive.Entries){$idx[$e.FullName.Replace('\','/')]=$e}
            foreach($arm in $arms){
                $rows=@(Import-Csv "$folder/$arm-cells.csv")
                $flips=CheckCells $rows $base $arm 13
                if($flips -ne @(Import-Csv "$folder/$arm-changes.csv").Count){throw "Missing changed pair $arm"}
                $clean=@($rows|Where-Object condition -eq clean)
                if($clean.Count -ne 1 -or $clean.db -ne $db -or [double]$clean.fixed -ne [double]$p.development.fixed.$sensor){throw 'Invalid clean cell'}
                $r=[ordered]@{arm=$arm;db=$db;clean_pct=[double]$clean.eer_pct}
                foreach($seed in $p.development.seeds){
                    $noise=@($rows|Where-Object seed -eq $seed)
                    if($noise.Count -ne 6 -or (($noise.condition|Sort-Object)-join ',') -ne (($p.development.conditions|Sort-Object)-join ',')){throw 'Noise modes mismatch'}
                    $r["noise_$seed"]=Mean $noise eer_pct
                }
                $r.noise_pct=($r.noise_13217+$r.noise_13219)/2
                $r.fa=Sum $rows fa;$r.fr=Sum $rows fr
                if($arm -eq 'dist'){$baseline=$r}
                $r.clean_pp=$r.clean_pct-$baseline.clean_pct;$r.noise_pp=$r.noise_pct-$baseline.noise_pct
                $r.fa_delta=$r.fa-$baseline.fa;$r.fr_delta=$r.fr-$baseline.fr
                $miss=@(if($r.clean_pp -ge -1e-12){'clean'};foreach($s in $p.development.seeds){if($r["noise_$s"] -gt $baseline["noise_$s"]+1e-12){"noise_$s"}};if($r.fa_delta -gt 0){'fa'};if($r.fr_delta -gt 0){'fr'})
                $r.failed_rules=if($arm -eq 'dist'){'reference'}else{$miss -join '|'}
                $r.passed=($arm -ne 'dist' -and $arm -notin @($p.controls) -and !$miss.Count)
                $all+=[PSCustomObject]$r
                foreach($c in @('clean')+$p.development.conditions){
                    $set=$rows|Where-Object condition -eq $c
                    $conditions+=[PSCustomObject]@{arm=$arm;db=$db;condition=$c;eer_pct=(Mean $set eer_pct);fa=(Sum $set fa);fr=(Sum $set fr)}
                }
                foreach($v in $rows){
                    $entry=$idx["$arm/$db-$($v.condition)-$($v.seed).u16"]
                    if(!$entry -or $entry.Length -ne 6320){throw 'Archive row count mismatch'}
                    $s=$entry.Open();try{$h=[BitConverter]::ToString($hash.ComputeHash($s)).Replace('-','')}finally{$s.Dispose()}
                    if($h -ne $v.score_sha256){throw 'Archive digest mismatch'}
                }
                $totals+=13*3160
            }
        }finally{$hash.Dispose();$archive.Dispose()}
        Move-Item -LiteralPath $temp -Destination $zip -Force
    }
    if($p.controls -contains '04-mean115'){
        $meanCells=@(Import-Csv "$Study/04/development/04-mean115-cells.csv")
        $priorMean=@(Import-Csv 'log/fvc-lr-refinement/04/development/04-fixed115-cells.csv')
        for($i=0;$i -lt 13;$i++){if($meanCells[$i].score_sha256 -ne $priorMean[$i].score_sha256){throw 'Equal-rate branch control scores differ'}}
    }else{
        $high=@(Import-Csv "$Study/04/development/04-high20-cells.csv")
        $oldHigh=@(Import-Csv log/fvc2004-lr-schedule/development/cosine-high-cells.csv)
        for($i=0;$i -lt 13;$i++){if($high[$i].score_sha256 -ne $oldHigh[$i].score_sha256){throw 'Previously evaluated 20-step cosine differs'}}
        $highChanges=@(Import-Csv "$Study/04/development/04-high20-changes.csv"|Where-Object {$_.genuine -eq '1' -and [int]$_.after -lt 855})
        $detail=foreach($r in $all|Where-Object db -eq FVC2004_DB1_B){
            $changes=@{};foreach($pair in Import-Csv "$Study/04/development/$($r.arm)-changes.csv"){$changes[(Key $pair)]=$pair}
            $kept=@($highChanges|Where-Object {!$changes.ContainsKey((Key $_))})
            [PSCustomObject]@{arm=$r.arm;high20_new_false_rejects=$highChanges.Count;accepted_of_those=$kept.Count;still_rejected=$highChanges.Count-$kept.Count}
        }
        $detail|Export-Csv "$Study/cosine-new-fr.csv" -NoTypeInformation -Encoding UTF8
    }
    $all|Export-Csv "$Study/development.csv" -NoTypeInformation -Encoding UTF8
    $conditions|Export-Csv "$Study/conditions.csv" -NoTypeInformation -Encoding UTF8
    $best=$all|Where-Object passed|Sort-Object noise_pp,clean_pp,@{Expression={[array]::IndexOf($p.rates_in_run_order,$_.arm)}}|Select-Object -First 1
    $previousHash=(Get-FileHash dist/IndustryAlgorithm.dll).Hash
    if($previousHash -ne $p.baseline_sha256){throw 'Changed deployed binary'}
    $freeze=[ordered]@{selected=$null;protocol=$protocolHash;summary=(Get-FileHash "$Study/development.csv").Hash.ToLowerInvariant();native_development_comparisons=$totals;deployment=$p.baseline_sha256;archives=@{}}
    foreach($sensor in @('04','02')){$freeze.archives[$sensor]=(Get-FileHash "$Study/$sensor/development/scores.zip").Hash.ToLowerInvariant()}
    if($best){$b=Get-Content "$Study/build-$($best.arm).json" -Raw|ConvertFrom-Json;$freeze.selected=$best.arm;$freeze.db=$best.db;$freeze.dll=$b.dll;$freeze.runtime=$b.runtime;$freeze.coefficients=$b.coefficients}
    $freeze|ConvertTo-Json|Set-Content "$Study/selection.json" -Encoding ASCII
}else{
    $f=Get-Content "$Study/selection.json" -Raw|ConvertFrom-Json
    if(!$f.selected){return}
    $base=@(Import-Csv "$Study/official/dist-cells.csv")
    $arm=$f.selected
    $rows=@(Import-Csv "$Study/official/$arm-cells.csv")
    $flips=CheckCells $rows $base $arm 93
    if(@(Import-Csv "$Study/official/$arm-changes.csv").Count -ne $flips){throw 'Official decision count mismatch'}
    $referenceFile=if($p.reference_file){$p.reference_file}else{'tests/fixtures/full-fvc/reference.csv'}
    $reference=Import-Csv $referenceFile
    foreach($b in $base){
        $h=$reference|Where-Object {$_.db -eq $b.db -and $_.mode -eq $b.condition -and $_.seed -eq $b.seed}
        if(@($h).Count -ne 1 -or $h.scores_sha256 -ne $b.score_sha256){throw 'Official release scores changed'}
    }
    $summary=Import-Csv "$Study/official/summary.csv"
    $b=$summary|Where-Object {$_.db -eq $f.db -and $_.arm -eq 'dist'}
    $r=$summary|Where-Object {$_.db -eq $f.db -and $_.arm -eq $arm}
    $other=Sum @($rows|Where-Object db -ne $f.db) changed_scores
    $pass=($other -eq 0 -and [double]$r.clean_pct -lt [double]$b.clean_pct -and [double]$r.noise_pct -le [double]$b.noise_pct -and [int]$r.fa -le [int]$b.fa -and [int]$r.fr -le [int]$b.fr)
    $overall=foreach($name in @('dist',$arm)){
        $three=@($summary|Where-Object arm -eq $name)
        if($three.Count -ne 3){throw 'Incomplete official DB coverage'}
        [PSCustomObject]@{arm=$name;db='three DB equal mean';clean_pct=(Mean $three clean_pct);noise_pct=(Mean $three noise_pct);fa=(Sum $three fa);fr=(Sum $three fr)}
    }
    $overall|Export-Csv "$Study/official/macro.csv" -NoTypeInformation -Encoding UTF8
    $byCondition=foreach($db in $p.official.dbs){foreach($condition in @('clean')+$p.development.conditions){
        $a=@($base|Where-Object {$_.db -eq $db -and $_.condition -eq $condition})
        $x=@($rows|Where-Object {$_.db -eq $db -and $_.condition -eq $condition})
        $d=Mean $a eer_pct; $v=Mean $x eer_pct
        [PSCustomObject]@{db=$db;condition=$condition;dist_pct=$d;candidate_pct=$v;delta_pp=$v-$d;dist_fa=(Sum $a fa);candidate_fa=(Sum $x fa);dist_fr=(Sum $a fr);candidate_fr=(Sum $x fr)}
    }}
    $byCondition|Export-Csv "$Study/official/conditions.csv" -NoTypeInformation -Encoding UTF8
    if((Get-FileHash "$work/final/IndustryAlgorithm.dll").Hash -ne $f.dll -or (Get-FileHash "$work/final/onnxruntime.dll").Hash -ne $f.runtime -or (Get-FileHash dist/IndustryAlgorithm.dll).Hash -ne $f.deployment){throw 'Final package mismatch'}
    [ordered]@{arm=$arm;official_pass=$pass;other_db_score_differences=$other;native_comparisons=2*293880;archive_sha256=(Get-FileHash "$Study/official/scores.zip").Hash.ToLowerInvariant();dll=$f.dll} | ConvertTo-Json | Set-Content "$Study/official/verification.json" -Encoding ASCII
}
