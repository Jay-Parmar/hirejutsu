@echo off
rem Opens the hirejutsu app in a window of its own. No console window stays open.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Run setup.bat first to install hirejutsu.
    pause
    exit /b 1
)
rem What the app says, and why it did not start if it didn't, goes to the logs folder of the data folder.
start "" ".venv\Scripts\pythonw.exe" -X utf8 -m hirejutsu ui --log %*
