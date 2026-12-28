@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0.."
set "REPORT=%~dp0..\Forge_Diagnostic.txt"
(
  echo Freedom Forge 0.5.4 startup diagnostics
  echo Current folder: %CD%
  echo ===============================
  if exist "forge_bootstrap.py" (echo forge_bootstrap.py: present) else (echo forge_bootstrap.py: MISSING)
  if exist "engine\workspace.py" (echo engine/workspace.py: present) else (echo engine/workspace.py: MISSING)
  if exist "forge.py" (echo forge.py: present) else (echo forge.py: MISSING)
  if exist "runtime\python\python.exe" (echo embedded python.exe: present) else (echo embedded python.exe: MISSING)
  if exist "runtime\python\python313._pth" (echo python313._pth: present) else (echo python313._pth: MISSING)
  echo.
  if exist "runtime\python\python.exe" (
     "runtime\python\python.exe" -c "import sys; print('Raw sys.path:',repr(sys.path))" 2^>^&1
     echo.
     echo Forge bootstrap verification:
     if exist "forge_bootstrap.py" (
        "runtime\python\python.exe" "forge_bootstrap.py" --self-test 2^>^&1
     ) else (
        echo Cannot run bootstrap verification: missing forge_bootstrap.py.
     )
  ) else (
     echo Bundled Python is missing.
  )
  echo.
  echo WebView2 component verification and Windows download marks:
  if exist "desktop\Check_WebView2.ps1" (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "desktop\Check_WebView2.ps1" 2^>^&1
  ) else (
    echo WebView2 diagnostics missing.
  )
  echo.
  echo Desktop assembly and runtime smoke test:
  if exist "desktop\Test_Desktop_Environment.ps1" (
    powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File "desktop\Test_Desktop_Environment.ps1" 2^>^&1
    if errorlevel 1 echo Desktop dependency smoke test reported a problem.
  ) else (
    echo Desktop dependency smoke test not found.
  )
  echo.
  echo GUI launcher Python startup errors:
  if exist "%LOCALAPPDATA%\Freedom Forge\logs\startup.log" (
    type "%LOCALAPPDATA%\Freedom Forge\logs\startup.log"
  ) else (
    echo No GUI startup log found.
  )
  echo.
  echo Python startup errors from last launch:
  if exist "%TEMP%\Freedom_Forge_Python_Error.txt" (
    type "%TEMP%\Freedom_Forge_Python_Error.txt"
  ) else (
    echo No Python error log found.
  )
  echo.
  echo Desktop host startup checkpoints from last launch:
  if exist "%TEMP%\Freedom_Forge_Desktop_Trace.txt" (
    type "%TEMP%\Freedom_Forge_Desktop_Trace.txt"
  ) else (
    echo No desktop-host trace found. This does not confirm a window launch was attempted.
  )
  echo.
  echo Last desktop host error, if any:
  if exist "%TEMP%\Freedom_Forge_Desktop_Error.txt" (
    type "%TEMP%\Freedom_Forge_Desktop_Error.txt"
  ) else (
    echo No captured desktop host error. See trace and dependency test above.
  )
) > "%REPORT%" 2>&1
type "%REPORT%"
echo.
echo Report saved to Forge_Diagnostic.txt
pause
