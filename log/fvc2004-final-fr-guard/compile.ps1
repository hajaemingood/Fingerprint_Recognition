. "$PSScriptRoot/common.ps1"
$original=(Resolve-Path "$banks/mixed.h").Path.Replace('\','/')
$former=(Resolve-Path "$previous/04-minutia130/mixed.h").Path.Replace('\','/')
[IO.File]::WriteAllLines("$work/control-paths.h",@("#define DIST_MATRIX `"$original`"","#define PRIOR_MATRIX `"$former`""))
Push-Location $research
try{
    Run 'C:/msys64/ucrt64/bin/g++.exe' @('-O3','-DNDEBUG','-DNOMINMAX','-DFVC_SENSOR_TRAINING_LIBRARY','-std=gnu++17','-static','-include',"$work/control-paths.h",'@CMakeFiles/noisy_id_train.dir/includes_CXX.rsp',"-I$root/tools/noisy_kisa","-I$root/tools/common","$report/guard.cpp","$root/tools/noisy_kisa/id_train.cpp","$root/tools/deepprint/training.cpp","$root/src/feature/template_manager.cpp",'@CMakeFiles/noisy_id_train.dir/linkLibs.rsp','-o',"$work/guard.exe")
}finally{Pop-Location}
