param(
    [Parameter(Mandatory=$true)][string]$CrtDir,
    [string]$Compiler = 'ISCC.exe'
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$crt = (Resolve-Path -LiteralPath $CrtDir).Path
$iscc = (Get-Command $Compiler -CommandType Application -ErrorAction Stop).Source

# Package the three exact binaries used for the published evaluation.
$release = @{
    'fingerprint_compare.exe' = 'AB213303EC15DF33C29DB43FD8BABF76BEB050293EA1A1660E2505D9EB2073EA'
    'IndustryAlgorithm.dll' = '979EA897C96DFDE6BFD03DAD1D1189C7DC4BDB2D08B04F179D337D56164467E5'
    'onnxruntime.dll' = '4CB41E89B8BF30578E1DD95E9C40292D61974A4BFCD666409302C4F0C5AA8CE0'
}
foreach ($name in $release.Keys) {
    $path = Join-Path (Join-Path $root 'dist') $name
    if ((Get-FileHash -LiteralPath $path).Hash -ne $release[$name]) { throw "Release hash mismatch: $name" }
}
foreach ($name in 'msvcp140.dll','msvcp140_1.dll','vcruntime140.dll','vcruntime140_1.dll') {
    $path = Join-Path $crt $name
    $sig = Get-AuthenticodeSignature -LiteralPath $path
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation[, ]') {
        throw "Expected a signed Microsoft redistributable: $name"
    }
    $bytes = [IO.File]::ReadAllBytes($path)
    $pe = [BitConverter]::ToInt32($bytes, 0x3c)
    if ([BitConverter]::ToUInt16($bytes, $pe + 4) -ne 0x8664) { throw "Expected x64: $name" }
}
& $iscc "/DCrtDir=$crt" (Join-Path $PSScriptRoot 'FingerprintLab.iss')
if ($LASTEXITCODE -ne 0) { throw "ISCC returned $LASTEXITCODE" }
$setup = Join-Path $root 'dist\installer\FingerprintLab-Setup-x64.exe'
Get-FileHash -LiteralPath $setup
