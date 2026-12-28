@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0.."
if not exist "forge_bootstrap.py" goto incomplete
if not exist "engine\workspace.py" goto incomplete
if not exist "runtime\python\python.exe" goto incomplete
if not exist "runtime\python\python313._pth" goto incomplete
"runtime\python\python.exe" "forge_bootstrap.py" --self-test > "%TEMP%\ringside_forge_preflight.log" 2>&1
if errorlevel 1 goto preflight
"runtime\python\python.exe" "forge_bootstrap.py" %* 1> "%TEMP%\Freedom_Forge_Python_Out.txt" 2> "%TEMP%\Freedom_Forge_Python_Error.txt"
if errorlevel 1 goto failed
exit /b 0
:preflight
echo Freedom Forge startup check failed:
type "%TEMP%\ringside_forge_preflight.log"
echo.
echo Run Diagnose_Freedom_Forge.bat and share the new Forge_Diagnostic.txt.
pause
exit /b 1
:incomplete
echo Forge installation is incomplete. Extract the entire ZIP before launching.
pause
exit /b 1
:failed
echo.
echo Forge stopped with an error. Python error output:
if exist "%TEMP%\Freedom_Forge_Python_Error.txt" type "%TEMP%\Freedom_Forge_Python_Error.txt"
echo Run Diagnose_Freedom_Forge.bat and send the report.
pause
exit /b 1
