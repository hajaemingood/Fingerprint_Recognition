. "$PSScriptRoot/common.ps1"
$oldDir="$history/04/development"
$bundle="$work/development"
$dir="$report/development"
$arms=@('dist','04-minutia130','candidate')
$summary=@(); $conditions=@(); $all=@(); $overlap=@()
$baseline=@(Import-Csv "$oldDir/dist-cells.csv")
foreach($arm in $arms){
    $location=if($arm -eq 'candidate'){$dir}else{$oldDir}
    $cells=@(Import-Csv "$location/$arm-cells.csv")
    if($cells.Count -ne 13){throw 'Cell count'}
    for($i=0;$i -lt 13;$i++){
        $c=$cells[$i]; $b=$baseline[$i]
        if($c.arm -ne $arm -or $c.condition -ne $b.condition -or $c.seed -ne $b.seed -or $c.db -ne $protocol.training.db -or
          [double]$c.fixed -ne .855 -or [int]$c.genuine -ne 280 -or [int]$c.impostor -ne 2880 -or [int]$c.extract_failures -or [int]$c.compare_failures){throw 'Invalid development cell'}
        $source=if($arm -eq 'candidate'){'direct KISA'}else{'archived KISA (hash checked)'}
        $all+=$c|Select-Object *,@{n='source';e={$source}}
    }
    $bySeed=foreach($s in $protocol.development.seeds){
        $rows=@($cells|Where-Object seed -eq $s)
        if($rows.Count -ne 6 -or @(Compare-Object ($rows.condition|Sort-Object) ($protocol.development.conditions|Sort-Object)).Count){throw 'Noise coverage'}
        ($rows|Measure-Object eer_pct -Average).Average
    }
    $clean=@($cells|Where-Object condition -eq clean)
    if($clean.Count -ne 1){throw 'Clean coverage'}
    $summary+=[pscustomobject]@{arm=$arm;clean_pct=[double]$clean[0].eer_pct;noise_13217=$bySeed[0];noise_13219=$bySeed[1];noise_pct=($bySeed|Measure-Object -Average).Average;fa=($cells|Measure-Object fa -Sum).Sum;fr=($cells|Measure-Object fr -Sum).Sum}
    foreach($grp in $cells|Group-Object condition){
        $c=$grp.Group
        $conditions+=[pscustomobject]@{arm=$arm;condition=$grp.Name;eer_pct=($c|Measure-Object eer_pct -Average).Average;fa=($c|Measure-Object fa -Sum).Sum;fr=($c|Measure-Object fr -Sum).Sum;new_fr=($c|Measure-Object new_fr -Sum).Sum;recovered_fr=($c|Measure-Object recovered_fr -Sum).Sum;new_fa=($c|Measure-Object new_fa -Sum).Sum;recovered_fa=($c|Measure-Object recovered_fa -Sum).Sum}
    }
}
foreach($base in $baseline){
    $key="$($base.db)-$($base.condition)-$($base.seed).u16"
    $blobs=@{}
    foreach($arm in $arms){
        $file="$bundle/$arm/$key"
        $cell=$all|Where-Object {$_.arm -eq $arm -and $_.condition -eq $base.condition -and $_.seed -eq $base.seed}
        AssertHash $file $cell.score_sha256
        $blobs[$arm]=[IO.File]::ReadAllBytes($file)
        if($blobs[$arm].Length -ne 6320){throw 'Invalid packed cell length'}
    }
    $k=0
    for($i=0;$i -lt 80;$i++){for($j=$i+1;$j -lt 80;$j++){
        $d=[BitConverter]::ToUInt16($blobs['dist'],$k)
        $p=[BitConverter]::ToUInt16($blobs['04-minutia130'],$k)
        $c=[BitConverter]::ToUInt16($blobs['candidate'],$k)
        $k+=2
        if(($p -ge 855) -eq ($d -ge 855) -and ($c -ge 855) -eq ($d -ge 855)){continue}
        $g=[int][math]::Floor($i/8) -eq [int][math]::Floor($j/8)
        $overlap+=[pscustomobject]@{condition=$base.condition;seed=$base.seed;finger_a=101+[math]::Floor($i/8);shot_a=1+$i%8;finger_b=101+[math]::Floor($j/8);shot_b=1+$j%8;genuine=[int]$g;dist=$d;prior=$p;candidate=$c;dist_accept=[int]($d -ge 855);prior_accept=[int]($p -ge 855);candidate_accept=[int]($c -ge 855)}
    }}
}
$overlap|Export-Csv "$report/changed-pairs.csv" -NoTypeInformation -Encoding UTF8
$parity=foreach($c in $all|Where-Object arm -eq candidate){
    $old=$all|Where-Object {$_.arm -eq '04-minutia130' -and $_.condition -eq $c.condition -and $_.seed -eq $c.seed}
    $key="$($c.db)-$($c.condition)-$($c.seed).u16"
    $a=[IO.File]::ReadAllBytes("$bundle/04-minutia130/$key")
    $z=[IO.File]::ReadAllBytes("$bundle/candidate/$key")
    $different=0
    for($i=0;$i -lt $z.Length;$i+=2){if($a[$i] -ne $z[$i] -or $a[$i+1] -ne $z[$i+1]){$different++}}
    if(($different -eq 0) -ne ($old.score_sha256 -eq $c.score_sha256)){throw 'Prior score parity mismatch'}
    [pscustomobject]@{condition=$c.condition;seed=$c.seed;pairs=3160;different_scores=$different;prior_sha256=$old.score_sha256;candidate_sha256=$c.score_sha256}
}
$parity|Export-Csv "$report/prior-score-parity.csv" -NoTypeInformation -Encoding UTF8
$oldNew=@($overlap|Where-Object {$_.genuine -and $_.dist_accept -and !$_.prior_accept})
if($oldNew.Count -ne 22){throw 'Prior 22 false rejects not reproduced'}
$counts=[ordered]@{prior_new_fr=22;recovered_among_22=@($oldNew|Where-Object candidate_accept).Count;still_rejected_among_22=@($oldNew|Where-Object {!$_.candidate_accept}).Count;new_fr_on_other_previously_accepted=@($overlap|Where-Object {$_.genuine -and $_.dist_accept -and $_.prior_accept -and !$_.candidate_accept}).Count;new_fa_on_other_previously_rejected=@($overlap|Where-Object {!$_.genuine -and !$_.dist_accept -and !$_.prior_accept -and $_.candidate_accept}).Count}
$counts|ConvertTo-Json|Set-Content "$report/overlap.json" -Encoding ASCII
$all|Export-Csv "$report/development-cells.csv" -NoTypeInformation -Encoding UTF8
$conditions|Export-Csv "$report/conditions.csv" -NoTypeInformation -Encoding UTF8
$summary|Export-Csv "$report/development.csv" -NoTypeInformation -Encoding UTF8
$b=$summary[0];$x=$summary[2]
if($b.fa -ne 282 -or $b.fr -ne 333){throw 'Dist baseline mismatch'}
$fail=@(if($x.clean_pct -ge $b.clean_pct){'clean'};foreach($seed in $protocol.development.seeds){$col="noise_$seed";if($x.$col -gt $b.$col){"noise_$seed"}};if($x.fa -gt $b.fa){'fa'};if($x.fr -gt $b.fr){'fr'})
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zipFile="$dir/scores.zip"
$tmp="$zipFile.partial"
[IO.Compression.ZipFile]::CreateFromDirectory("$bundle/candidate",$tmp)
$archive=[IO.Compression.ZipFile]::OpenRead($tmp)
try{
    foreach($c in $all|Where-Object arm -eq candidate){
        $entry=$archive.GetEntry("$($c.db)-$($c.condition)-$($c.seed).u16")
        if(!$entry -or $entry.Length -ne 6320){throw 'Archive length mismatch'}
        $s=$entry.Open();$sha=[Security.Cryptography.SHA256]::Create()
        try{$digest=[BitConverter]::ToString($sha.ComputeHash($s)).Replace('-','')}finally{$sha.Dispose();$s.Dispose()}
        if($digest -ne $c.score_sha256){throw 'Archive score mismatch'}
    }
}finally{$archive.Dispose()}
Move-Item -Force -LiteralPath $tmp -Destination $zipFile
$build=Get-Content "$report/candidate-build.json" -Raw|ConvertFrom-Json
$selected=if(!$fail.Count){'candidate'}else{$null}
[ordered]@{selected=$selected;failures=$fail;clean_delta_pp=$x.clean_pct-$b.clean_pct;noise_delta_pp=$x.noise_pct-$b.noise_pct;fa_delta=$x.fa-$b.fa;fr_delta=$x.fr-$b.fr;db=$protocol.training.db;development_sha256=(Digest "$report/development.csv");score_archive_sha256=(Digest $zipFile);protocol=(Digest "$report/protocol.json");build=$build;thresholds=$protocol.official.fixed}|ConvertTo-Json -Depth 5|Set-Content "$report/selection.json" -Encoding ASCII
