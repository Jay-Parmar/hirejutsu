"""The app's own window: Microsoft Edge or Google Chrome showing only the app, with no tabs or address bar."""

import os
import shutil
import sys
from pathlib import Path

PLATFORM = sys.platform
# Edge, then Chrome, inside each of the folders Windows installs programs in.
WINDOWS = ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe")
PROGRAM_FOLDERS = ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")
MAC = (
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)
LINUX = ("microsoft-edge", "microsoft-edge-stable", "google-chrome", "google-chrome-stable", "chromium",
         "chromium-browser")


def find_browser() -> Path | None:
    """Microsoft Edge, or else Google Chrome, or None when neither is installed."""
    return next((path for path in browser_paths() if path.is_file()), None)


def browser_paths() -> list[Path]:
    """Where Edge and then Chrome may be on this computer."""
    if PLATFORM == "win32":
        folders = [os.environ.get(name) for name in PROGRAM_FOLDERS]
        return [Path(folder) / program for program in WINDOWS for folder in folders if folder]
    if PLATFORM == "darwin":
        return [Path(program) for program in MAC]
    return [Path(found) for found in map(shutil.which, LINUX) if found]
