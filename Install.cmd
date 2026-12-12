@echo off
setlocal
cd /d "%~dp0"
where py.exe >nul 2>nul
if errorlevel 1 (
  set "horizonPython=python"
) else (
  set "horizonPython=py -3"
)
%horizonPython% "%~dp0companion\bridge.py" --install
if errorlevel 1 (
  echo Installation failed. Check that Python 3.8 or later is installed.
  pause
  exit /b 1
)
%horizonPython% "%~dp0companion\bridge.py" --stop
if errorlevel 1 exit /b 1
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0companion\register-startup.ps1"
if errorlevel 1 (
  echo Could not register Horizon Sync for Windows sign-in. See the error above.
  pause
  exit /b 1
)
call "%~dp0Start-Sync.cmd"
