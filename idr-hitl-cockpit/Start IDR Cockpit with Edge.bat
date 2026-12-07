@echo off
rem Starts the IDR Cockpit in Microsoft Edge instead of Google Chrome.
rem Ask IT first whether Edge is approved for this work (and that its cloud features are off).
set "IDR_BROWSER_CHANNEL=msedge"
call "%~dp0Start IDR Cockpit.bat" %*
