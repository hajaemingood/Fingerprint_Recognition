. "$PSScriptRoot/common.ps1"
AssertHash "$previous/04-minutia130/package.h" $prior.coefficients
BuildAdapter "$previous/04-minutia130/package.h"
AssertHash "$work/cmake/IndustryAlgorithm.dll" $prior.dll
