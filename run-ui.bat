@echo off
rem Opens the hirejutsu app in a window of its own.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run setup.bat first to install hirejutsu.
    pause
    exit /b 1
)
rem pythonw runs the app with no console window. What the app says, and why it did not start if it
rem didn't, then goes to the logs folder of the data folder. A venv without pythonw gets a small console.
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -X utf8 -m hirejutsu ui --log %*
) else (
    start "hirejutsu" /min ".venv\Scripts\python.exe" -X utf8 -m hirejutsu ui %*
)
