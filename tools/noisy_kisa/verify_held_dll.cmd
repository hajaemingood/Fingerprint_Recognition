@echo off
setlocal
pushd "%~dp0..\.." || exit /b 1
if /i "%~1"=="archive" goto audit
if not exist "build\fvc-held-tools\goal_native.exe" (
  python -B tools\noisy_kisa\goal_banks.py prepare || goto failed
) else (
  python -B tools\noisy_kisa\goal_banks.py inputs || goto failed
)
python -B tools\noisy_kisa\goal_build.py replay || goto failed
python -B tools\noisy_kisa\goal_banks.py baseline || goto failed
python -B tools\noisy_kisa\goal_final.py banks || goto failed
python -B tools\noisy_kisa\goal_final.py score || goto failed
python -B tools\noisy_kisa\goal_baseline_spot.py || goto failed
python -B tools\noisy_kisa\goal_rotation_compare.py prepare || goto failed
python -B tools\noisy_kisa\goal_rotation_compare.py compare || goto failed
python -B tools\noisy_kisa\goal_rotation_noise.py || goto failed
:audit
python -B tools\noisy_kisa\goal_verify.py || goto failed
python -B tools\noisy_kisa\goal_report.py || goto failed
popd
exit /b 0
:failed
popd
exit /b 1
