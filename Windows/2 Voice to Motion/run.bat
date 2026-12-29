@echo off
rem run.bat STEP     (without a step: list of steps)
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PY=%USERPROFILE%\.ai-video-kit\venv\Scripts\python.exe"
if not exist "%PY%" goto nosetup
"%PY%" -X utf8 tools\kit.py %*
exit /b %errorlevel%
:nosetup
echo Run setup.bat first.
exit /b 1
