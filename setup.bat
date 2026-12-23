@echo off
title LeadEngine - Setup
cd /d "%~dp0"
echo.
echo ============================================
echo   LeadEngine setup (only the first time)
echo   This can take 5 to 10 minutes.
echo ============================================
echo.

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY set "PY=python"
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if errorlevel 1 (
  echo [X] Python 3.11 or newer was not found.
  echo     Install Python from python.org and tick "Add Python to PATH".
  echo     Then double-click this file again.
  goto fail
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/5] Making the Python environment...
  %PY% -m venv .venv
  if errorlevel 1 goto fail
)
call ".venv\Scripts\activate.bat"
if errorlevel 1 goto fail

echo [2/5] Installing the packages...
python -m pip install --upgrade pip >nul
python -m pip install -e ".[dev]"
if errorlevel 1 goto fail
echo       Natural voice for the videos (optional)...
python -m pip install "kokoro-onnx>=0.4.9"
if errorlevel 1 echo       Voice could not be installed - videos will have captions only.

echo [3/5] Downloading the browser (Chromium)...
python -m playwright install chromium ffmpeg
if errorlevel 1 goto fail

echo [4/5] Settings files...
if not exist ".env" copy ".env.example" ".env" >nul

echo [5/5] Database and check...
python -m leadengine init
python -m leadengine doctor

echo.
echo ============================================
echo   Setup is complete.
echo   Now double-click "start.bat".
echo   (Your name and keys go into the Settings page.)
echo ============================================
if not defined LEADENGINE_NO_PAUSE pause
exit /b 0

:fail
echo.
echo [X] Something went wrong. Copy the text above and send it to Claude.
if not defined LEADENGINE_NO_PAUSE pause
exit /b 1
