@echo off
title LeadEngine - Update
cd /d "%~dp0"
echo.
echo ============================================
echo   LeadEngine ka naya version laga raha hoon
echo   Leads, keys aur settings waise hi rahengi.
echo   Pehle LeadEngine (kali window) band kar dein.
echo ============================================
echo.
if exist ".venv\Scripts\python.exe" goto ready
echo [X] Ye file LeadEngine ke folder mein rakho, jahan start.bat hai, aur wahan double-click karo.
pause
exit /b 1

:ready
if not exist "scripts" mkdir "scripts"
".venv\Scripts\python.exe" -c "import urllib.request as u; d=u.urlopen('https://raw.githubusercontent.com/arslan55333/arslan553/refs/heads/claude/project-analysis-issues-fr1dyt/scripts/update.py', timeout=30).read(); open('scripts/update.py','wb').write(d)" >nul 2>nul
if exist "scripts\update.py" goto go
echo [X] Internet check karo, phir dobara double-click karo.
pause
exit /b 1

:go
".venv\Scripts\python.exe" scripts\update.py %* & pause & exit /b
