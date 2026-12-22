@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem A portable ZIP already contains Python and the application.
if exist "%~dp0NonLocGUI.exe" goto portable

set "active="
if defined VIRTUAL_ENV set "active=%VIRTUAL_ENV%\Scripts\python.exe"
for %%P in ("%~dp0.venv-win\Scripts\python.exe" "%~dp0.venv\Scripts\python.exe" "%active%") do (
    if exist "%%~P" (
        "%%~P" -I -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1
        if not errorlevel 1 (
            set "python=%%~P"
            goto launch
        )
    )
)
for %%P in ("py -3.12" "py -3" "python") do (
    %%~P -I -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1
    if not errorlevel 1 (
        set "launcher=%%~P"
        goto bootstrap
    )
)
echo Install Python 3.12 x64 or use the portable NonLocGUI ZIP.
goto failed

:portable
"%~dp0NonLocGUI.exe" %*
goto done

:bootstrap
%launcher% -I "%~dp0tools\launch.py" %*
goto done

:launch
"%python%" -I "%~dp0tools\launch.py" %*

:done
if not errorlevel 1 exit /b 0
:failed
echo See docs\start.md for setup and troubleshooting.
if "%~1"=="" pause
exit /b 1
