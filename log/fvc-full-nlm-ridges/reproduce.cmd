@echo off
setlocal
cd /d "%~dp0..\.." || exit /b 1
set "study=log\fvc-full-nlm-ridges"
if /i "%~1"=="verify" goto verify
python -B "%study%\build_study.py" off || exit /b 1
python -B "%study%\measure.py" || exit /b 1
python -B "%study%\build_study.py" A || exit /b 1
python -B "%study%\evaluate.py" || exit /b 1
python -B "%study%\diagnose_ridges.py" || exit /b 1
python -B "%study%\regression.py" A || exit /b 1
:verify
python -B "%study%\finalize.py" || exit /b 1
python -B "%study%\report.py" || exit /b 1
endlocal
