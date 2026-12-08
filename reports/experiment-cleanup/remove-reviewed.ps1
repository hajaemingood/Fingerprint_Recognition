# Run only after inspecting directory-plan.csv and cleanup-manifest.csv.
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).ProviderPath
$scope = (Resolve-Path -LiteralPath (Join-Path $repo 'experiments')).ProviderPath
$kisa = Join-Path $scope 'noisy-kisa'
$keepNames = @('adapter-holdout-0-60','adapter-holdout-1-60','fvc-benchmark-adapters-held-0','fvc-benchmark-adapters-held-1')
$file = Join-Path $PSScriptRoot 'cleanup-manifest.csv'
$all = @(Import-Csv -LiteralPath $file)
$remove = @($all | Where-Object action -eq delete)
$protect = @{}
Import-Csv -LiteralPath (Join-Path $PSScriptRoot 'protected-before.csv') | ForEach-Object { $protect[$_.path] = $true }
$registered = @{}
Import-Csv -LiteralPath (Join-Path $PSScriptRoot 'candidate-register.csv') | ForEach-Object { $registered[$_.folder] = $_ }
if ($registered.Count -ne 38) { throw 'Unexpected historical directory count' }
$directorySet = @{}
$reviewedPatch = @{}
Import-Csv -LiteralPath (Join-Path $PSScriptRoot 'binary-replay.csv') | ForEach-Object {
    if ($_.sha256 -ne $_.verified_replay_sha256 -or !(Test-Path -LiteralPath (Join-Path $repo $_.delta) -PathType Leaf)) { throw 'Incomplete binary replay' }
    $reviewedPatch[[IO.Path]::GetFullPath((Join-Path $repo $_.path))] = $_.sha256
}
function Test-PhysicalPath([string]$path) {
    $full = [IO.Path]::GetFullPath($path)
    if ($full -ne $path -or !$full.StartsWith($scope+'\',[StringComparison]::OrdinalIgnoreCase)) {throw "Out of scope: $path"}
    $ancestor = $full
    while ($ancestor -and $ancestor.Length -ge $repo.Length) {
        if (([IO.File]::GetAttributes($ancestor) -band [IO.FileAttributes]::ReparsePoint) -ne 0) {throw "Reparse point: $ancestor"}
        $ancestor=[IO.Path]::GetDirectoryName($ancestor)
    }
}
function Test-Row($row) {
    $path=$row.path
    Test-PhysicalPath $path
    if ($protect.ContainsKey($path)) { throw "Protected file: $path" }
    $relative=$path.Substring($kisa.Length+1)
    if (!$path.StartsWith($kisa+'\',[StringComparison]::OrdinalIgnoreCase)) {throw "Outside noisy-kisa: $path"}
    $parent=[IO.Path]::GetDirectoryName($path)
    switch -Regex ($relative) {
        '^dll\\([^\\]+)\\(IndustryAlgorithm|onnxruntime)\.dll$' {
            if ($keepNames -contains $matches[1] -or !$registered.ContainsKey($parent)) {throw "Unreviewed candidate: $path"}
            $directorySet[$parent]=$true
            break
        }
        '^images\\(g5|g20|g40|impulse|speckle|mixed)-(13523|13537|13553|13567)\\(FVC2000_DB3_B|FVC2002_DB2_B|FVC2004_DB1_B)\\(10[1-9]|110)_[1-8]\.tif$' {
            $directorySet[$parent]=$true
            $directorySet[[IO.Path]::GetDirectoryName($parent)]=$true
            break
        }
        '^training\\[0-3]-(original|old|independent)\.onnx$' {break}
        '^fvc2002-clean-tuning\\((gated-)?backbone|gated|models\\(hard-fold-[01]|clean-tuning-(frozen|hard-[01])-gate))\.onnx$' {break}
        default {throw "Unexpected file: $path"}
    }
    if ($row.group -in @('training','fvc2002-clean-tuning','candidate-dll') -and $reviewedPatch[$path] -ne $row.sha256) {throw "No verified delta: $path"}
    if ((Get-Item -LiteralPath $path -Force).Length -ne [int64]$row.bytes -or (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $row.sha256) {throw "Changed file: $path"}
}
foreach ($item in $remove) {Test-Row $item}
$journal=Join-Path $PSScriptRoot 'deleted-paths.txt'
if (Test-Path -LiteralPath $journal) {throw 'Existing journal; review the previous operation'}
$writer=[IO.StreamWriter]::new($journal,$false,[Text.UTF8Encoding]::new($false))
try {
    foreach ($item in $remove) {
        Test-Row $item
        Remove-Item -LiteralPath $item.path -Force
        $writer.WriteLine($item.path)
        if ($item.group -ne 'old-seed') {$writer.Flush()}
    }
    foreach ($dir in ($directorySet.Keys | Sort-Object -Property Length -Descending)) {
        Test-PhysicalPath $dir
        if (!([IO.Directory]::EnumerateFileSystemEntries($dir) | Select-Object -First 1)) {
            [IO.Directory]::Delete($dir,$false)
        }
    }
} finally {$writer.Dispose()}
Write-Output "Removed $($remove.Count) reviewed files."
