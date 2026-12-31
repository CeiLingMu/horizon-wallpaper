@echo off
setlocal
cd /d "%~dp0"
where py.exe >nul 2>nul
if errorlevel 1 (
  python "%~dp0companion\ag_quota.py"
) else (
  py -3 "%~dp0companion\ag_quota.py"
)
set "result=%errorlevel%"
echo.
if /i not "%~1"=="--no-pause" pause
exit /b %result%
