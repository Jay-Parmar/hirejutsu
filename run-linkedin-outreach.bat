@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run setup.bat first to install hirejutsu.
    exit /b 1
)
".venv\Scripts\python.exe" -u -X utf8 -m hirejutsu linkedin-outreach --open %*
exit /b %errorlevel%
