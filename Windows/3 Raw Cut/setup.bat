@echo off
rem One-time setup. The three kits share it, so running it once is enough. Safe to run again.
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "HOME_KIT=%USERPROFILE%\.ai-video-kit"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"

echo 1/3  Python tool (uv)
where uv >nul 2>nul
if errorlevel 1 powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
where uv >nul 2>nul
if errorlevel 1 goto nouv

echo 2/3  Python and packages (a few hundred MB, only once)
if exist "%HOME_KIT%\venv\Scripts\python.exe" goto packages
uv venv --python 3.12 "%HOME_KIT%\venv"
if errorlevel 1 goto failed
:packages
uv pip install --python "%HOME_KIT%\venv\Scripts\python.exe" -r requirements.txt
if errorlevel 1 goto failed

echo 3/3  Check
call run.bat doctor
if errorlevel 1 goto failed
echo.
echo SETUP DONE.
if not "%~1"=="--no-pause" pause
exit /b 0

:nouv
echo uv could not be installed. Check the internet connection, open a new window and try again.
:failed
echo.
echo SETUP FAILED. Copy the lines above and give them to your AI.
if not "%~1"=="--no-pause" pause
exit /b 1
