. "$PSScriptRoot/common.ps1"
$packageReceipt=Import-Csv 'log/fvc-lr-refinement/deployment/package.csv'
AssertHash 'dist/IndustryAlgorithm.dll' ($packageReceipt|Where-Object role -eq dll).sha256
AssertHash 'dist/onnxruntime.dll' ($packageReceipt|Where-Object role -eq runtime).sha256
$rows=@(Import-Csv $protocol.baseline.official_reference)
$refs=@(Import-Csv 'tests/fixtures/full-fvc/reference-lr150.csv')
if($rows.Count -ne 93 -or $refs.Count -ne 93){throw 'Wrong official coverage'}
$result=foreach($db in $protocol.official.dbs){
    $values=foreach($mode in @('clean')+$protocol.development.conditions){
        $group=foreach($seed in $(if($mode -eq 'clean'){@(0)}else{$protocol.official.seeds})){
            $cell=@($rows|Where-Object {$_.db -eq $db -and $_.mode -eq $mode -and $_.seed -eq $seed})
            $ref=@($refs|Where-Object {$_.db -eq $db -and $_.mode -eq $mode -and $_.seed -eq $seed})
            if($cell.Count -ne 1 -or $ref.Count -ne 1 -or $cell[0].split -ne 'all-10' -or [int]$cell[0].genuine -ne 280 -or
               [int]$cell[0].impostor -ne 2880 -or [int]$cell[0].extract_failures -or [int]$cell[0].compare_failures -or [int]$cell[0].score_differences -or
               [double]$cell[0].eer_pct -ne [double]$ref[0].eer_pct -or $cell[0].fa -ne $ref[0].fa -or $cell[0].fr -ne $ref[0].fr){throw "Historical cell mismatch $db $mode $seed"}
            $cell[0]
        }
        [pscustomobject]@{mode=$mode;eer=($group|Measure-Object eer_pct -Average).Average;fa=($group|Measure-Object fa -Sum).Sum;fr=($group|Measure-Object fr -Sum).Sum}
    }
    [pscustomobject]@{db=$db;clean_pct=$values[0].eer;noise_pct=($values[1..6]|Measure-Object eer -Average).Average;fa=($values|Measure-Object fa -Sum).Sum;fr=($values|Measure-Object fr -Sum).Sum;source='current dist, verified historical all-10 scores'}
}
$result+= [pscustomobject]@{db='macro';clean_pct=($result|Measure-Object clean_pct -Average).Average;noise_pct=($result|Measure-Object noise_pct -Average).Average;fa=($result|Measure-Object fa -Sum).Sum;fr=($result|Measure-Object fr -Sum).Sum;source='equal DB means; counts summed'}
$result|Export-Csv "$report/release-official.csv" -NoTypeInformation -Encoding UTF8
