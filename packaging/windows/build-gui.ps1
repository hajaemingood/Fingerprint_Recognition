# Build the approved GUI from its Git revision without switching the working tree.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$commit = '69392b9c89875df78313e134b6c1e37363e57bee'
$work = Join-Path $root 'build\installer-gui-69392b9'
$source = Join-Path $work 'source'
$binary = Join-Path $work 'release'
$archive = Join-Path $work 'source.zip'
$dist = Join-Path $root 'dist'
$cmake = (Get-Command cmake.exe -ErrorAction SilentlyContinue).Source
if (!$cmake) { $cmake = (Resolve-Path "$root\build\dependencies\cmake\bin\cmake.exe").Path }

New-Item -ItemType Directory -Force -Path $source | Out-Null
& git -C $root -c core.autocrlf=false archive --format=zip -o $archive $commit -- CMakeLists.txt app include src/feature src/matching tools/fvc tools/noise tools/evaluation
if ($LASTEXITCODE) { throw 'Could not export the pinned GUI sources' }
& tar.exe -xf $archive -C $source
if ($LASTEXITCODE) { throw 'Could not unpack the GUI sources' }
& $cmake -S $source -B $binary -G 'MinGW Makefiles' -DCMAKE_BUILD_TYPE=Release '-DCMAKE_CXX_COMPILER=g++.exe' '-DCMAKE_MAKE_PROGRAM=mingw32-make.exe' `
    -DFINGERPRINT_DEEPPRINT=OFF -DFINGERPRINT_BUILD_RESEARCH=OFF -DBUILD_TESTING=OFF '-DCMAKE_EXE_LINKER_FLAGS=-Wl,--no-insert-timestamp'
if ($LASTEXITCODE) { throw 'GUI configuration failed' }
& $cmake --build $binary --target fingerprint_compare --parallel 4
if ($LASTEXITCODE) { throw 'GUI build failed' }

New-Item -ItemType Directory -Force -Path $dist | Out-Null
Copy-Item -LiteralPath "$source\app\fonts" -Destination $dist -Recurse -Force
Copy-Item -LiteralPath "$source\app\fvc2026-submission.html" -Destination $dist -Force
Copy-Item -LiteralPath "$binary\fingerprint_compare.exe" -Destination "$dist\FingerprintEvaluator.exe" -Force
Get-FileHash -LiteralPath "$dist\FingerprintEvaluator.exe","$dist\fvc2026-submission.html"
