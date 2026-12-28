@echo off
setlocal
cd /d "%~dp0"
if not exist "forge.py" (
  echo Forge source files are missing. Extract the whole ZIP before starting.
  pause
  exit /b 1
)
if exist "runtime\python\python.exe" (
  "runtime\python\python.exe" "forge_bootstrap.py" %*
) else (
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3 "forge_bootstrap.py" %*
  ) else (
    where python >nul 2>nul
    if errorlevel 1 (
      echo Bundled Python is missing and Python 3 is not installed.
      echo Re-extract the full Forge ZIP.
      pause
      exit /b 1
    )
    python "forge_bootstrap.py" %*
  )
)
if errorlevel 1 (
  echo.
  echo Forge encountered a startup problem. See the error above.
  pause
  exit /b 1
)
endlocal
