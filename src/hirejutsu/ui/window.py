"""The app's own window: Microsoft Edge or Google Chrome showing only the app, with no tabs or address bar."""

import logging
import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

log = logging.getLogger(__name__)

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
# The window's own browser profile, a folder in the data folder, which keeps it away from the Edge or Chrome
# profile you use every day.
PROFILE_FOLDER = "app-browser"


def open_window(url: str, profile: Path) -> subprocess.Popen | None:
    """Open the app in a window of its own and return the browser that shows it.

    Without Edge or Chrome the app opens in your default browser instead, and nothing is returned.
    """
    browser = find_browser()
    if browser:
        command = [str(browser), f"--app={url}", f"--user-data-dir={profile}", "--no-first-run",
                   "--no-default-browser-check"]
        try:
            return subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            log.warning("Cannot start %s, so the app opens in your default browser: %s", browser.name, exc)
    webbrowser.open(url)
    return None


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
