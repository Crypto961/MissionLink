@echo off
setlocal
title IDR Cockpit - check this PC
cd /d "%~dp0"
set "VPY=.venv\Scripts\python.exe"
if exist "runtime\python.exe" set "VPY=runtime\python.exe"
if not exist "%VPY%" (
  echo   Run "Start IDR Cockpit.bat" once first, so the cockpit is installed.
  pause
  goto end
)
echo.
echo   Checking Chrome, Edge and their settings on this PC. Nothing is sent anywhere.
echo   Browser windows may open and close by themselves (up to a minute each).
echo.
if not exist "%LOCALAPPDATA%\IDR-Cockpit" mkdir "%LOCALAPPDATA%\IDR-Cockpit"
"%VPY%" cockpit.py --check > "%LOCALAPPDATA%\IDR-Cockpit\check-report.txt" 2>&1
type "%LOCALAPPDATA%\IDR-Cockpit\check-report.txt"
echo.
echo   The report is saved in %LOCALAPPDATA%\IDR-Cockpit\check-report.txt (opening it now).
start "" notepad "%LOCALAPPDATA%\IDR-Cockpit\check-report.txt"
pause
:end
endlocal
