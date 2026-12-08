@echo off
setlocal
pushd "%~dp0..\.." || exit /b 1
python -B -u tools\noisy_kisa\repair_crosscheck_build.py || goto :failed
python -B -u tools\noisy_kisa\repair_crosscheck_inputs.py setup || goto :failed
python -B -u tools\noisy_kisa\repair_crosscheck_inputs.py dev || goto :failed
python -B -u tools\noisy_kisa\repair_crosscheck_validate.py dev || goto :failed
python -B -u tools\noisy_kisa\repair_crosscheck_inputs.py final || goto :failed
python -B -u tools\noisy_kisa\repair_crosscheck_validate.py final || goto :failed
python -B -u tools\noisy_kisa\repair_crosscheck_reference.py || goto :failed
python -B -u tools\noisy_kisa\repair_crosscheck_benchmark.py || goto :failed
python -B -u tools\noisy_kisa\repair_crosscheck_report.py || goto :failed
popd
exit /b 0
:failed
popd
exit /b 1
