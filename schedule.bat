@echo off
title LeadEngine - Schedule weekly watch
cd /d "%~dp0"
echo Every day at 9 in the morning LeadEngine will run your saved watches (only the ones that are due).
schtasks /Create /SC DAILY /TN "LeadEngine watch" /TR "\"%~dp0monitor.bat\"" /ST 09:00 /F
if errorlevel 1 (
  echo [X] The schedule was not made. Right-click this file and choose "Run as administrator".
) else (
  echo Done. To stop it: schtasks /Delete /TN "LeadEngine watch" /F
)
pause
