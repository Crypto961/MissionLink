@echo off
setlocal
title IDR Cockpit
cd /d "%~dp0"
echo.
echo   IDR Cockpit - US desk co-pilot
echo   ------------------------------
echo.

rem 1. Find Python 3.11 or newer
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul && set "PY=python"
if not defined PY goto nopython

rem 2. First run, or after an update: a private Python environment with the packages
if not exist ".venv\Scripts\python.exe" (
  echo   First start: setting up. This takes a few minutes, once.
  %PY% -m venv .venv || goto fail
)
set "VPY=.venv\Scripts\python.exe"
fc /b requirements.txt ".venv\requirements.installed" >nul 2>nul
if errorlevel 1 (
  echo   Installing packages...
  "%VPY%" -m pip install --upgrade pip --disable-pip-version-check -q
  "%VPY%" -m pip install -r requirements.txt --disable-pip-version-check -q || goto fail
  copy /y requirements.txt ".venv\requirements.installed" >nul
)

rem 3. The bot uses your installed Google Chrome (its own cockpit profile). No browser is downloaded.
set "CHROME="
if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" set "CHROME=1"
if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" set "CHROME=1"
if exist "%LocalAppData%\Google\Chrome\Application\chrome.exe" set "CHROME=1"
if not defined CHROME goto nochrome

rem 4. Skip Streamlit's first-run email question
if not exist "%USERPROFILE%\.streamlit\credentials.toml" (
  mkdir "%USERPROFILE%\.streamlit" 2>nul
  > "%USERPROFILE%\.streamlit\credentials.toml" echo [general]
  >> "%USERPROFILE%\.streamlit\credentials.toml" echo email = ""
)

rem 5. Start the cockpit; it opens in your browser
echo.
echo   The cockpit opens in your browser at http://localhost:8501 (this PC only)
echo   Keep this window open while you work. Close it to stop the cockpit.
echo.
"%VPY%" -m streamlit run cockpit_app.py --server.port 8501 --server.headless false
if errorlevel 1 goto fail
goto end

:nopython
echo   Python 3.11 or newer is not installed.
echo   Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH",
echo   or run:  winget install Python.Python.3.12
echo   Then double-click this file again.
echo.
pause
goto end

:nochrome
echo   Google Chrome is not installed on this PC. The bot uses Chrome.
echo   Install Chrome (ask IT if your PC is managed), then double-click this file again.
echo.
pause
goto end

:fail
echo.
echo   Something went wrong (see the messages above). Check the internet connection and try again.
echo   To start over, delete the .venv folder in this folder and double-click this file again.
echo.
pause

:end
endlocal
