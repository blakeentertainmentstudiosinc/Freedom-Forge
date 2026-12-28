@echo off
setlocal
cd /d "%~dp0.."
if not exist "runtime\python\python.exe" (
  echo The included Python runtime is missing. Extract the complete Forge ZIP.
  pause
  exit /b 1
)
"runtime\python\python.exe" "Support\Clean_Obsolete_Caches.py"
if errorlevel 1 echo Cleanup could not complete. Review the message above.
pause
