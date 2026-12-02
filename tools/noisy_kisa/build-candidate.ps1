param([Parameter(Mandatory)][string]$Name,[ValidateSet('bilateral','none','median','masked','coherence')][string]$Filter='bilateral',[switch]$Center,[switch]$Geometry,[switch]$Sensor,[double]$Weight=.22,[string]$Model='models/release/deepprint_texminu_512.onnx',[string]$CoherenceThreshold='0.18',[string]$MedianCutoff,[switch]$MedianRidgeGuard,[switch]$DirectionalDenoising,[switch]$MaskSpatialSupport,[string]$SensorAdapter,[ValidateSet('none','center','center-roll')][string]$Fvc2002Alignment='none')
$ErrorActionPreference='Stop'
Push-Location (Join-Path $PSScriptRoot '../..')
try {
    if ($Name -notmatch '^[a-z0-9_-]+$') {throw 'Invalid candidate name'}
    $cmake='build/dependencies/cmake/bin/cmake.exe'
    $build=if($Geometry){'experiments/noisy-kisa/build-geometry'}else{'experiments/noisy-kisa/build'}
    $dest="experiments/noisy-kisa/dll/$Name"
    $align=if($Center){'ON'}else{'OFF'}
    $sensorFusion=if($Sensor){'ON'}else{'OFF'}
    $adaptiveMedian=if($MedianCutoff){'ON'}else{'OFF'}
    if(!$MedianCutoff){$MedianCutoff='21.09145'}
    if ($MedianRidgeGuard -and !$PSBoundParameters.ContainsKey('MedianCutoff')) { throw 'MedianRidgeGuard requires MedianCutoff' }
    $ridgeGuard=if($MedianRidgeGuard){'ON'}else{'OFF'}
    $directional=if($DirectionalDenoising){'ON'}else{'OFF'}
    $spatialSupport=if($MaskSpatialSupport){'ON'}else{'OFF'}
    if ($SensorAdapter) { $SensorAdapter = (Resolve-Path -LiteralPath $SensorAdapter).Path }
    $coordinates=if($Geometry){'ON'}else{'OFF'}
    & $cmake -S . -B $build -G 'MinGW Makefiles' -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_COMPILER=C:/msys64/ucrt64/bin/g++.exe -DCMAKE_MAKE_PROGRAM=C:/msys64/ucrt64/bin/mingw32-make.exe -DFINGERPRINT_BUILD_GUI=OFF -DBUILD_TESTING=OFF -DFINGERPRINT_DEEPPRINT=ON "-DFINGERPRINT_EXPERIMENT_CENTER=$align" "-DFINGERPRINT_FVC2002_ALIGNMENT=$Fvc2002Alignment" "-DFINGERPRINT_SENSOR_FUSION=$sensorFusion" "-DFINGERPRINT_SENSOR_ADAPTER:FILEPATH=$SensorAdapter" "-DFINGERPRINT_EXPERIMENT_GEOMETRY=$coordinates" "-DFINGERPRINT_EXPERIMENT_FVC2002=$Filter" "-DFINGERPRINT_RIDGE_COHERENCE_THRESHOLD:STRING=$CoherenceThreshold" "-DFINGERPRINT_ADAPTIVE_MEDIAN=$adaptiveMedian" "-DFINGERPRINT_MEDIAN_RIDGE_GUARD=$ridgeGuard" "-DFINGERPRINT_DIRECTIONAL_DENOISING=$directional" "-DFINGERPRINT_MASK_SPATIAL_SUPPORT=$spatialSupport" "-DFINGERPRINT_ADAPTIVE_MEDIAN_CUTOFF:STRING=$MedianCutoff" "-DFINGERPRINT_TEXTURE_WEIGHT:STRING=$Weight" "-DFINGERPRINT_DEEPPRINT_MODEL:FILEPATH=$((Resolve-Path $Model).Path)"
    if($LASTEXITCODE){exit $LASTEXITCODE}
    & $cmake --build $build --target IndustryAlgorithm --parallel 4
    if($LASTEXITCODE){exit $LASTEXITCODE}
    New-Item -ItemType Directory -Force $dest | Out-Null
    Copy-Item -LiteralPath "$build/IndustryAlgorithm.dll","$build/onnxruntime.dll" -Destination $dest
} finally {Pop-Location}
