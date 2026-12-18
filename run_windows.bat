@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>&1
if %errorlevel%==0 (set "PY=py -3") else (set "PY=python")
echo Installing required Python packages if needed...
%PY% -m pip install -r backend\requirements.txt
if errorlevel 1 (
  echo [ERROR] Dependency installation failed. Check Python and your internet connection.
  pause
  exit /b 1
)
%PY% launch_windows.py
if errorlevel 1 pause
