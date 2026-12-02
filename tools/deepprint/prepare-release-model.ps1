$ErrorActionPreference = 'Stop'
$models = Join-Path $PSScriptRoot '../../models/release'
$base = Join-Path $models 'deepprint_texminu_512.onnx'
$weights = Join-Path $models 'ft-ordinary-gate-projections.f32'
$release = Join-Path $models 'deepprint_ft_ordinary_gate.onnx'
$expected = '5D7E0B6832A60D76D5A230D74030E82400C009FA11FCADECE7F3EE1A450E342D'
if ((Test-Path -LiteralPath $release) -and (Get-FileHash -LiteralPath $release).Hash -eq $expected) { return }
if (!(Test-Path -LiteralPath $base)) { throw 'Generate models/release/deepprint_texminu_512.onnx with export_deepprint first (see README.md).' }
if ((Get-FileHash -LiteralPath $base).Hash -ne 'A2B34F4D8C588288FB4B6579CA35DB18B988CEA88B26372D7E60BEF11F817FFB') {
    throw 'Pretrained ONNX SHA-256 mismatch.'
}
if ((Get-FileHash -LiteralPath $weights).Hash -ne 'A85E5B31F9E42AAF96D3A7DCBA946A3FB65E821475FFEEB7556EA5E7C62618A6') {
    throw 'ft-ordinary-gate projection weights SHA-256 mismatch.'
}

# Raw float32 data offsets in the SHA-256-pinned ONNX TensorProto initializers.
$tensors = @(
    @{ Offset = 492805; Length = 1572864 }     # texture.6.weight
    @{ Offset = 2065696; Length = 1024 }       # texture.6.bias
    @{ Offset = 91734264; Length = 1048576 }   # minutia_embedding._4_linear.weight
    @{ Offset = 92782885; Length = 1024 }      # minutia_embedding._4_linear.bias
)
# Insert the exported ONNX mask input and Mul node into the pinned base graph.
# Each entry replaces a byte range at the original ONNX offset.
$gateEdits = @(
    @{ Offset = 19; Length = 2; Hex = '85d3' } # GraphProto length
    @{ Offset = 29181; Length = 52; Hex = '3d0a182f62696e6172697a652f5061645f315f6f75747075745f300a0a73747564795f6d61736b121073747564795f67617465645f6d61736b22034d756c0a5b0a172f62696e6172697a652f436c69705f6f75747075745f300a1073747564795f67617465645f6d61736b' }
    @{ Offset = 265169213; Length = 0; Hex = '5a260a0a73747564795f6d61736b12180a16080112120a0208010a0208010a0308ab020a0308ab02' } # study_mask input
)
$temporary = Join-Path $models ([Guid]::NewGuid().ToString() + '.onnx.tmp')
try {
    [IO.File]::Copy($base, $temporary)
    $packed = [IO.File]::ReadAllBytes($weights)
    $file = [IO.File]::OpenWrite($temporary)
    try {
        $start = 0
        foreach ($tensor in $tensors) {
            $file.Position = $tensor.Offset
            $file.Write($packed, $start, $tensor.Length)
            $start += $tensor.Length
        }
        if ($start -ne $packed.Length) { throw 'Unexpected projection length.' }
    } finally { $file.Dispose() }
    $patched = [IO.File]::ReadAllBytes($temporary)
    $file = [IO.File]::Create($temporary)
    try {
        $start = 0
        foreach ($edit in $gateEdits) {
            $file.Write($patched, $start, $edit.Offset - $start)
            $bytes = [byte[]]::new($edit.Hex.Length / 2)
            for ($i = 0; $i -lt $bytes.Length; $i++) {
                $bytes[$i] = [Convert]::ToByte($edit.Hex.Substring(2 * $i, 2), 16)
            }
            $file.Write($bytes, 0, $bytes.Length)
            $start = $edit.Offset + $edit.Length
        }
        $file.Write($patched, $start, $patched.Length - $start)
    } finally { $file.Dispose() }
    if ((Get-FileHash -LiteralPath $temporary).Hash -ne $expected) { throw 'Reconstructed ft-ordinary-gate ONNX SHA-256 mismatch.' }
    if ([IO.File]::Exists($release)) {
        [IO.File]::Replace($temporary, $release, [System.Management.Automation.Language.NullString]::Value)
    } else {
        try { [IO.File]::Move($temporary, $release) }
        catch [IO.IOException] {
            if (!(Test-Path -LiteralPath $release) -or (Get-FileHash -LiteralPath $release).Hash -ne $expected) { throw }
        }
    }
} finally {
    if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) }
}
