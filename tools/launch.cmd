@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0.." || exit /b 1
chcp 65001 >nul
set "script=manager.py"
set "mode="
if /i "%~1"=="web" set "mode=--web"
if /i "%~1"=="compare" set "script=compare.py"
set "runtime="
for /d %%D in ("%ProgramFiles%\Autodesk\VRED*") do if exist "%%~fD\lib\python\python.exe" set "runtime=%%~fD\lib\python\python.exe"
for /f "tokens=2,*" %%A in ('reg.exe query "HKLM\SOFTWARE\Autodesk\VREDPro" /s /v Location /reg:64 2^>nul') do if "%%A"=="REG_SZ" if exist "%%B\lib\python\python.exe" set "runtime=%%B\lib\python\python.exe"
if defined VRED_ROOT if exist "%VRED_ROOT%\lib\python\python.exe" set "runtime=%VRED_ROOT%\lib\python\python.exe"
if defined VRED_MANAGER_PYTHON set "runtime=%VRED_MANAGER_PYTHON%"
if not defined runtime goto systempython
"%runtime%" -I -B -X utf8 -c "import sys; sys.exit(sys.version_info < (3,9))" >nul 2>nul
if errorlevel 1 goto systempython
"%runtime%" -I -B -X utf8 "%script%" %mode%
goto finish
:systempython
py.exe -3 -I -B -X utf8 -c "import sys; sys.exit(sys.version_info < (3,9))" >nul 2>nul
if errorlevel 1 goto python
py.exe -3 -I -B -X utf8 "%script%" %mode%
goto finish
:python
python.exe -I -B -X utf8 -c "import sys; sys.exit(sys.version_info < (3,9))" >nul 2>nul
if errorlevel 1 goto missing
python.exe -I -B -X utf8 "%script%" %mode%
goto finish
:missing
echo VRED Python or Python 3.9+ not found. See README.md.
set "result=1"
goto done
:finish
set "result=%errorlevel%"
:done
popd
if not "%result%"=="0" echo VRED API Manager - check README.md and update.log.
if not defined VRED_MANAGER_NO_PAUSE pause
exit /b %result%
