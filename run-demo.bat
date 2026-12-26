@echo off
rem First run: installs the program into backend\.venv and checks the teaching house.
rem Your own project: drag its folder onto this file, or run-demo.bat "C:\path\to\folder"
rem This file is ASCII on purpose: cmd.exe loses labels in UTF-8 files.
setlocal
set "UPDATE=0"
if /I "%~1"=="--update" (
  set "UPDATE=1"
  shift
)
set "FOLDER=%~f1"
if "%~1"=="" set "FOLDER="
if defined FOLDER if "%FOLDER:~-1%"=="\" set "FOLDER=%FOLDER%."
cd /d "%~dp0backend"
chcp 65001 >nul
set PYTHONUTF8=1
set PIP_DISABLE_PIP_VERSION_CHECK=1
set "PY=.venv\Scripts\python.exe"

if exist "%PY%" goto :have_venv
py -3.12 -m venv .venv 2>nul
if exist "%PY%" goto :have_venv
python -c "import sys; raise SystemExit(sys.version_info[:2] != (3, 12))" 2>nul
if errorlevel 1 goto :no_python
python -m venv .venv
if not exist "%PY%" goto :no_python

:have_venv
"%PY%" -c "import sys; raise SystemExit(sys.version_info[:2] != (3, 12))"
if errorlevel 1 (
  echo backend\.venv holds another Python. Delete this folder and run again.
  goto :fail
)
if "%UPDATE%"=="1" goto :install_deps
"%PY%" -c "import aerobim" >nul 2>&1
if not errorlevel 1 goto :skip_install
:install_deps
echo Installing libraries. The first time it takes several minutes.
"%PY%" -m pip install -q -U pip
if errorlevel 1 goto :fail
"%PY%" -m pip install -q -e ".[raster]"
if errorlevel 1 goto :fail
:skip_install
"%PY%" -m aerobim.tools.check_local_launch
if errorlevel 2 goto :fail

if defined FOLDER (
  "%PY%" -m aerobim.tools.check_folder "%FOLDER%" --open
) else (
  "%PY%" -m aerobim.tools.demo_package --open
)
if errorlevel 1 goto :fail
pause
exit /b 0

:no_python
echo Python 3.12 is required: https://www.python.org/downloads/  Not from Microsoft Store.
:fail
echo Stopped. The reason is above.
pause
exit /b 1
