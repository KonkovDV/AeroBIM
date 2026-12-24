@echo off
rem The page in the browser: http://127.0.0.1:5173. Run run-demo.bat once before.
rem PowerShell needs the leading .\ because "start" alone is Start-Process there: .\start.bat
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
if not exist "backend\.venv\Scripts\python.exe" (
  echo The program is not installed yet. Run run-demo.bat first.
  echo The page also needs Node 22.22.2+ from nodejs.org.
  pause
  exit /b 1
)
backend\.venv\Scripts\python.exe -m aerobim.tools.run_review_stand %*
if errorlevel 1 pause
