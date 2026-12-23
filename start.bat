@echo off
title LeadEngine - Dashboard
cd /d "%~dp0"
if not exist ".venv\Scripts\activate.bat" (
  echo Double-click "setup.bat" first.
  pause
  exit /b 1
)
call ".venv\Scripts\activate.bat"
echo.
echo ============================================
echo   LeadEngine is opening...
echo   In your browser: http://127.0.0.1:8765
echo   Keep this window OPEN while you work.
echo   To stop LeadEngine, close this window.
echo ============================================
echo.
python -m leadengine ui
pause
