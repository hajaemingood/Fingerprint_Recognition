param([Parameter(Mandatory=$true)][ValidateSet('development','official')][string]$Stage,[string]$Study=$PSScriptRoot)
$ErrorActionPreference='Stop'
$Study=(Resolve-Path $Study).Path
Set-Location (Resolve-Path "$PSScriptRoot/../..")
$work="build/$(Split-Path $Study -Leaf)"
$plan=Get-Content "$Study/protocol.json" -Raw | ConvertFrom-Json
$dbs=$plan.official.dbs
$seeds=$plan.official.seeds
if($Stage -eq 'development'){
    $arms=@('dist')+$plan.rates_in_run_order
    $dbs=@('FVC2004_DB1_B')
    $seeds=$plan.development.seeds
}else{
    $locked=Get-Content "$Study/selection.json" -Raw | ConvertFrom-Json
    $arms=@('dist',$locked.selected)
}
$summary=foreach($arm in $arms){
    $all=@(Import-Csv "$Study/$Stage/$arm-cells.csv")
    if($all.Count -ne $dbs.Count*(1+6*$seeds.Count)){throw "Missing cells for $arm"}
    foreach($db in $dbs){
        $cells=@($all | Where-Object db -eq $db)
        if($cells.Count -ne (1+6*$seeds.Count)){throw 'Unexpected DB cells'}
        $sum=@{}
        foreach($col in @('fa','fr','changed_scores','new_fa','new_fr','recovered_fa','recovered_fr','extract_failures','compare_failures')){
            $sum[$col]=[int](($cells | Measure-Object $col -Sum).Sum)
        }
        if($sum.extract_failures -or $sum.compare_failures){throw 'Failures in completed cells'}
        $clean=@($cells | Where-Object condition -eq clean)
        if($clean.Count -ne 1){throw 'Clean count'}
        $result=[ordered]@{arm=$arm;db=$db;clean_pct=[double]$clean[0].eer_pct}
        $means=foreach($seed in $seeds){
            $noise=@($cells | Where-Object seed -eq $seed)
            if($noise.Count -ne 6 -or @($noise.condition|Sort-Object -Unique).Count -ne 6){throw 'Noise count'}
            $mean=[double](($noise|Measure-Object eer_pct -Average).Average)
            $result["noise_$seed"]=$mean
            $mean
        }
        $result.noise_pct=[double](($means|Measure-Object -Average).Average)
        foreach($k in @('fa','fr','changed_scores','new_fa','recovered_fa','new_fr','recovered_fr')){$result[$k]=$sum[$k]}
        [PSCustomObject]$result
    }
}
$summary | Export-Csv "$Study/$Stage/summary.csv" -NoTypeInformation -Encoding UTF8
if($Stage -eq 'development'){
    $base=$summary | Where-Object arm -eq 'dist'
    $reference=Import-Csv "$Study/$Stage/dist-cells.csv"
    $conditions=foreach($rate in $plan.rates_in_run_order | Where-Object {$_ -ne '0.001'}){
        $measurements=Import-Csv "$Study/$Stage/$rate-cells.csv"
        foreach($c in $plan.development.modes){
            $b=$reference | Where-Object condition -eq $c
            $v=$measurements | Where-Object condition -eq $c
            $before=($b|Measure-Object eer_pct -Average).Average
            $after=($v|Measure-Object eer_pct -Average).Average
            [PSCustomObject]@{arm=$rate;condition=$c;base_pct=$before;candidate_pct=$after;delta_pp=$after-$before;fa_delta=($v|Measure-Object fa -Sum).Sum-($b|Measure-Object fa -Sum).Sum;fr_delta=($v|Measure-Object fr -Sum).Sum-($b|Measure-Object fr -Sum).Sum}
        }
    }
    $conditions | Export-Csv "$Study/development/conditions.csv" -NoTypeInformation -Encoding UTF8
    $excluded=@('dist','0.001')
    if($plan.controls){$excluded=@('dist')+$plan.controls}
    $gates=foreach($r in $summary | Where-Object {$_.arm -notin $excluded}){
        $delta=@{clean=$r.clean_pct-$base.clean_pct;s1=$r.noise_13217-$base.noise_13217;s2=$r.noise_13219-$base.noise_13219;fa=$r.fa-$base.fa;fr=$r.fr-$base.fr}
        $miss=@(if($delta.clean -ge -1e-12){'clean'};if($delta.s1 -gt 1e-12){'noise_13217'};if($delta.s2 -gt 1e-12){'noise_13219'};if($delta.fa -gt 0){'fa'};if($delta.fr -gt 0){'fr'})
        [PSCustomObject]@{rate=$r.arm;clean_pp=$delta.clean;noise_pp=$r.noise_pct-$base.noise_pct;noise_13217_pp=$delta.s1;noise_13219_pp=$delta.s2;fa_delta=$delta.fa;fr_delta=$delta.fr;pass=($miss.Count -eq 0);failed_rules=($miss -join '|')}
    }
    $gates | Export-Csv "$Study/development/gates.csv" -NoTypeInformation -Encoding UTF8
    $tie=if($plan.schedules){ { [array]::IndexOf($plan.rates_in_run_order,$_.rate) } }else{ { [double]$_.rate } }
    $eligible=@($gates | Where-Object pass | Sort-Object clean_pp,noise_pp,@{Expression=$tie})
    $winner=$null
    if($eligible.Count){$winner=$eligible[0].rate}
    $selection=[ordered]@{selected=$winner;protocol=(Get-FileHash "$Study/protocol.json").Hash.ToLowerInvariant();development_summary=(Get-FileHash "$Study/development/summary.csv").Hash.ToLowerInvariant();baseline=$plan.baseline_sha256;scope='whole ten IDs per DB; official noise seeds reserved'}
    if($winner){
        $build=Get-Content "$Study/build-$winner.json" -Raw | ConvertFrom-Json
        $selection.dll=$build.dll; $selection.runtime=$build.runtime; $selection.coefficients=$build.coefficients
    }
    $selection | ConvertTo-Json | Set-Content -Encoding ASCII "$Study/selection.json"
    $gates | Format-Table -AutoSize
}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip=Join-Path $Study "$Stage/scores.zip"
$temp="$zip.partial"
if(Test-Path $temp){throw 'Unfinished previous archive'}
[IO.Compression.ZipFile]::CreateFromDirectory((Resolve-Path "$work/$Stage").Path,$temp)
$stream=[IO.Compression.ZipFile]::OpenRead($temp)
try{
    $index=@{}
    foreach($item in $stream.Entries){$index[$item.FullName.Replace('\','/')]=$item}
    foreach($arm in $arms){
        foreach($row in Import-Csv "$Study/$Stage/$arm-cells.csv"){
            $entry=$index["$arm/$($row.db)-$($row.condition)-$($row.seed).u16"]
            if(!$entry -or $entry.Length -ne 6320){throw 'Wrong archived score count'}
            $s=$entry.Open(); $sha=[Security.Cryptography.SHA256]::Create()
            try{$h=[BitConverter]::ToString($sha.ComputeHash($s)).Replace('-','')}finally{$s.Dispose();$sha.Dispose()}
            if($h -ne $row.score_sha256){throw 'Archived score digest differs'}
        }
    }
}finally{$stream.Dispose()}
Move-Item -LiteralPath $temp -Destination $zip -Force
