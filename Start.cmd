@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "mode=start"
if /i "%~1"=="--plan" set "mode=setup"
set "PYTHONUTF8=1"
call :find_python
if defined runner goto launch
echo Blender Video Lab needs Python 3.9 or later.
where winget.exe >nul 2>nul || goto manual
echo   + winget install --id Python.Python.3.13 --exact --source winget
if "%mode%"=="setup" goto failed
choice /c YN /n /m "Install Python now? [Y/N] "
if not "%errorlevel%"=="1" goto failed
winget install --id Python.Python.3.13 --exact --source winget
if errorlevel 1 goto failed
call :find_python
if defined runner goto launch
echo Open a new terminal and run Start.cmd again.
goto failed

:manual
echo Install Python from https://www.python.org/downloads/ and run Start.cmd again.
goto failed

:find_python
set "runner="
where py.exe >nul 2>nul && py -3 -c "import sys; sys.exit(sys.version_info < (3,9))" >nul 2>nul && set "runner=py -3"
if defined runner exit /b 0
if exist "%LocalAppData%\Programs\Python\Python313\python.exe" set runner="%LocalAppData%\Programs\Python\Python313\python.exe"
if defined runner exit /b 0
for /d %%B in ("%ProgramFiles%\Blender Foundation\Blender 5.*") do (
  for /d %%V in ("%%~fB\5.*") do (
    if exist "%%~fV\python\bin\python.exe" set runner="%%~fV\python\bin\python.exe"
  )
)
if defined runner exit /b 0
where python.exe >nul 2>nul && python -c "import sys; sys.exit(sys.version_info < (3,9))" >nul 2>nul && set "runner=python"
exit /b 0

:launch
%runner% -X utf8 -m bvl %mode%
set "status=%errorlevel%"
goto finish
:failed
set "status=1"
:finish
popd
if "%mode%"=="start" pause
exit /b %status%
