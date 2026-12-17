@echo off
setlocal
cd /d "%~dp0"
set "PY=py -3"
where py >nul 2>nul || set "PY=python"
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 or newer is needed. Get it from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" while installing.
  pause
  exit /b 1
)
%PY% -m tts_enhance remove %*
echo.
pause
