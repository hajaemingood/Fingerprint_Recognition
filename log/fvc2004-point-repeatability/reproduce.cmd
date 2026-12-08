@echo off
setlocal
pushd "%~dp0..\.." || exit /b 1
for %%S in (common native experiment_a experiment_b report) do (
    python -B -u "log\fvc2004-point-repeatability\%%S.py" || goto :failed
)
popd
exit /b 0
:failed
popd
exit /b 1
