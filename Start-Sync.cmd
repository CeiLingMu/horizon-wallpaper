@echo off
cd /d "%~dp0"
where pyw.exe >nul 2>nul
if not errorlevel 1 (
  start "" pyw -3 "%~dp0companion\bridge.py" %*
  exit /b
)
where pythonw.exe >nul 2>nul
if not errorlevel 1 (
  start "" pythonw "%~dp0companion\bridge.py" %*
  exit /b
)
echo Install Python 3.8 or later, then run this file again.
pause
