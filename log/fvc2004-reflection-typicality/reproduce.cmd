@echo off
setlocal
pushd "%~dp0..\.." || exit /b 1
for %%S in (acquire develop report) do (
    python -B -u "%~dp0%%S.py" || goto :failed
)
popd
exit /b 0
:failed
popd
exit /b 1
