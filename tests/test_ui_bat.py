"""run-ui.bat, which opens the app with a double click."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BAT = Path(__file__).parent.parent / "run-ui.bat"


def test_the_app_starts_without_a_console_and_logs_what_it_says():
    assert 'start "" ".venv\\Scripts\\pythonw.exe" -X utf8 -m hirejutsu ui --log %*' in BAT.read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform != "win32", reason="batch files run on Windows")
def test_without_a_venv_it_says_to_run_setup_first(tmp_path):
    copy = shutil.copy(BAT, tmp_path)
    result = subprocess.run(["cmd", "/c", copy], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    assert result.returncode == 1
    assert "Run setup.bat first to install hirejutsu." in result.stdout
