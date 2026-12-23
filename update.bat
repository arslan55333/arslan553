@echo off
title LeadEngine - Update
cd /d "%~dp0"
echo.
echo ============================================
echo   Bringing LeadEngine to the newest version
echo   Your leads, keys and settings stay as they are.
echo   Close LeadEngine (the black window) first.
echo ============================================
echo.
if exist ".venv\Scripts\python.exe" goto ready
echo [X] Put this file into your LeadEngine folder, next to start.bat, and double-click it there.
pause
exit /b 1

:ready
if not exist "scripts" mkdir "scripts"
".venv\Scripts\python.exe" -c "import urllib.request as u; d=u.urlopen('https://raw.githubusercontent.com/arslan55333/arslan553/refs/heads/claude/project-analysis-issues-fr1dyt/scripts/update.py', timeout=30).read(); open('scripts/update.py','wb').write(d)" >nul 2>nul
if exist "scripts\update.py" goto go
echo [X] Check the internet, then double-click this file again.
pause
exit /b 1

:go
".venv\Scripts\python.exe" scripts\update.py %* & pause & exit /b
