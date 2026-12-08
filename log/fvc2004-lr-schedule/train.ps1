$ErrorActionPreference='Stop'
Set-Location (Resolve-Path "$PSScriptRoot/../..")
$plan=Get-Content "$PSScriptRoot/protocol.json" -Raw | ConvertFrom-Json
$prior='log/fvc2004-adapter-lr'
$work='build/fvc2004-lr-schedule'
$culture=[Globalization.CultureInfo]::InvariantCulture
$previous=Import-Csv "$prior/training.csv"
foreach($asset in Import-Csv "$prior/assets.csv"){
    if($asset.path -match '^(dist/|models/|experiments/|build/fvc2004-reflection-|experiments/noisy-kisa/manifest)'){
        if((Get-FileHash -LiteralPath $asset.path).Hash -ne $asset.sha256){throw "Training/input asset changed: $($asset.path)"}
    }
}
foreach($arm in $plan.rates_in_run_order){
    $out=New-Item -Force -ItemType Directory "$work/$arm"
    $spec=$plan.schedules.$arm
    $values=for($t=0;$t -lt 20;$t++){
        if(!$spec){[double]::Parse($arm,$culture)}
        elseif($spec.type -eq 'step'){if($t -lt $spec.switch_after){$spec.start}else{$spec.end}}
        else{
            $fraction=$t/19.0
            if($spec.type -eq 'cosine'){$fraction=(1-[math]::Cos([math]::PI*$fraction))/2}
            $spec.start + ($spec.end-$spec.start)*$fraction
        }
    }
    if($spec -and [math]::Abs(($values|Measure-Object -Average).Average - [double]$spec.matched) -gt 1e-15){throw "Mean LR changed: $arm"}
    [IO.File]::WriteAllLines((Join-Path $out.FullName 'rates.txt'),[string[]]@($values|ForEach-Object{([double]$_).ToString('R',$culture)}))
}
& "$prior/train.ps1" -Study $PSScriptRoot
$trained=Import-Csv "$PSScriptRoot/training.csv"
foreach($r in $trained){
    if($r.batches_sha256 -ne $plan.training.batch_sha256){throw 'Previous sampled triplets changed'}
    $old=$previous|Where-Object rate -eq $r.rate
    if($old -and $r.package_sha256 -ne $old.package_sha256){throw "Optimizer control failed: $($r.rate)"}
}
if(@($trained.package_sha256 | Sort-Object -Unique).Count -ne $plan.rates_in_run_order.Count){throw 'Indistinguishable optimizer outputs'}
$allSteps=foreach($arm in $plan.rates_in_run_order){
    $expected=Get-Content "$work/$arm/rates.txt"
    $steps=@(Import-Csv "$work/$arm/steps.csv")
    if($steps.Count -ne 20){throw 'Wrong training trace length'}
    for($i=0;$i -lt 20;$i++){
        $s=$steps[$i]
        if([int]$s.step -ne $i+1 -or [double]$s.learning_rate -ne [double]$expected[$i]){throw 'Applied schedule differs'}
        [PSCustomObject]@{arm=$arm;step=$s.step;learning_rate=$s.learning_rate;loss_before_update=$s.loss_before_update}
    }
}
$allSteps | Export-Csv "$PSScriptRoot/training-steps.csv" -NoTypeInformation -Encoding UTF8
