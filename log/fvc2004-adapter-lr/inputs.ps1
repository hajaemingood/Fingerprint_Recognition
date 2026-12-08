param([Parameter(Mandatory=$true)][ValidateSet('development','official','review')][string]$Stage,
      [string]$Study=$PSScriptRoot,[string]$TemplateCache,[string]$ReferenceFile,
      [ValidateSet('FVC2004_DB1_B','FVC2002_DB2_B')][string]$DevelopmentDb='FVC2004_DB1_B')
$ErrorActionPreference='Stop'
$Study=(Resolve-Path $Study).Path
Set-Location (Resolve-Path "$PSScriptRoot/../..")
$work="build/$(Split-Path $Study -Leaf)"
$history='log/fvc2004-reflection-typicality'
$protocol=Get-Content "$Study/protocol.json" -Raw | ConvertFrom-Json
$lock=Get-Content "$history/frozen.json" -Raw | ConvertFrom-Json
$modes=@('g5','g20','g40','impulse','speckle','mixed')
$indices=@{}
function Add-Receipt($row,$folder,$digest){
    $key=$row.input_sha256
    if($indices.ContainsKey($key) -and $indices[$key][1] -ne $digest){throw "Conflicting receipt $key"}
    $indices[$key]=@("$folder/$key.bin",$digest)
}
$reflect="build/fvc2004-reflection-typicality/templates/$($lock.dll)"
Import-Csv "$history/dev-templates.csv" | ForEach-Object { Add-Receipt $_ $reflect $_.template_sha256 }
$dbs=@($DevelopmentDb)
$seeds=$protocol.development.seeds
if($Stage -eq 'development' -and $DevelopmentDb -eq 'FVC2002_DB2_B'){
    $other="build/fvc2004-repair-crosscheck-study/templates/$($lock.baseline)"
    Import-Csv "$history/$DevelopmentDb-template-regression.csv" | ForEach-Object { Add-Receipt $_ $other $_.candidate_template }
    $prior="build/fvc-full-nlm-ridges/templates/$($lock.dll)"
    Import-Csv 'log/fvc-full-nlm-ridges/A-dev-templates-dist.csv' | ForEach-Object {
        if($_.extractor -ne $lock.dll){throw 'Unexpected development extractor'}
        if(!$indices.ContainsKey($_.input_sha256)){ Add-Receipt $_ $prior $_.template_sha256 }
    }
}
if($Stage -in @('official','review')){
    if($Stage -eq 'official'){
        $selection=Get-Content "$Study/selection.json" -Raw | ConvertFrom-Json
        if(!$selection.selected){throw 'No frozen candidate'}
    }
    $seeds=$protocol.official.seeds
    $dbs=$protocol.official.dbs
    Import-Csv "$history/final-templates.csv" | ForEach-Object { Add-Receipt $_ $reflect $_.template_sha256 }
    $other="build/fvc2004-repair-crosscheck-study/templates/$($lock.baseline)"
    foreach($db in $dbs[0..1]){
        Import-Csv "$history/$db-template-regression.csv" | ForEach-Object { Add-Receipt $_ $other $_.candidate_template }
    }
}
$references=@{}
if(!$ReferenceFile){$ReferenceFile=if($protocol.reference_file){$protocol.reference_file}else{'tests/fixtures/full-fvc/reference.csv'}}
Import-Csv $referenceFile | ForEach-Object { $references["$($_.db)/$($_.seed)/$($_.mode)"]=$_ }
$manifests=@{}
foreach($seed in (@(0)+$seeds)){
    $name=if($seed){"manifest-$seed.csv"}else{'manifest.csv'}
    $manifests[$seed]=@(Import-Csv "experiments/noisy-kisa/$name" | Where-Object {$_.database -in $dbs -and $_.base_seed -eq $seed})
}
$list=foreach($db in $dbs){
    foreach($seed in (@(0)+$seeds)){
        $conditions=if($seed){$modes}else{'clean'}
        foreach($mode in $conditions){
            $rows=@($manifests[$seed] | Where-Object {$_.database -eq $db -and $_.condition -eq $mode} | Sort-Object @{Expression={[int]$_.finger}},@{Expression={[int]$_.shot}})
            if($rows.Count -ne 80){throw "Invalid manifest cell $db $seed $mode"}
            $ref=$references["$db/$seed/$mode"]
            foreach($row in $rows){
                $receipt=$indices[$row.tiff_sha256]
                if($TemplateCache -and (!$receipt -or !(Test-Path -LiteralPath $receipt[0]))){
                    $bin="$TemplateCache/$($row.tiff_sha256).bin"
                    if((Test-Path -LiteralPath $bin) -and (Test-Path -LiteralPath "$bin.sha256")){
                        $hash=([IO.File]::ReadAllText((Resolve-Path "$bin.sha256").Path)).Trim()
                        if($receipt -and $receipt[1] -ne $hash){throw "Template receipts disagree for $bin"}
                        $receipt=@($bin,$hash)
                    }
                }
                if($Stage -ne 'development' -and (!$receipt -or !$ref)){throw 'Missing official receipt'}
                $cached=if($receipt){$receipt[0]}else{'-'}
                $expected=if($receipt){$receipt[1]}else{'-'}
                $scores=if($ref){$ref.scores_sha256}else{'-'}
                ($db,$mode,$seed,$row.finger,$row.shot,$row.path,$row.tiff_sha256,$cached,$expected,$scores) -join "`t"
            }
        }
    }
}
[IO.File]::WriteAllLines((Join-Path (Resolve-Path $work) "$Stage.tsv"),[string[]]$list,[Text.UTF8Encoding]::new($false))
