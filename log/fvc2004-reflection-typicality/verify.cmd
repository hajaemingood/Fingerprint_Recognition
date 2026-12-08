@echo off
setlocal
pushd "%~dp0..\.." || exit /b 1
if not "%~1"=="--continue-frozen" (
    call "%~dp0reproduce.cmd" || goto :failed
    python -B -u "%~dp0build.py" || goto :failed
    python -B -u "%~dp0native_check.py" || goto :failed
)
for %%S in (final benchmark final_report) do (
    python -B -u "%~dp0%%S.py" || goto :failed
)
popd
exit /b 0
:failed
popd
exit /b 1
