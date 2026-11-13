"""run-ui.bat, which opens the app with a double click. It is run for real, so only on Windows."""

import shutil
import subprocess
import sys
import time
import venv
from pathlib import Path

import pytest

BAT = Path(__file__).parent.parent / "run-ui.bat"
# Stands in for hirejutsu: it notes which Python started it and with what.
STAND_IN = """\
import sys
from pathlib import Path

Path("started.txt").write_text("\\n".join([Path(sys.executable).name, *sys.argv[1:]]), encoding="utf-8")
"""

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="batch files run on Windows")


@pytest.fixture
def folder(tmp_path):
    """A copy of run-ui.bat next to a .venv and the stand-in for hirejutsu."""
    shutil.copy(BAT, tmp_path)
    venv.create(tmp_path / ".venv", with_pip=False)
    (tmp_path / "hirejutsu").mkdir()
    (tmp_path / "hirejutsu" / "__main__.py").write_text(STAND_IN, encoding="utf-8")
    return tmp_path


def run(folder, *args) -> subprocess.CompletedProcess:
    return subprocess.run(["cmd", "/c", str(folder / "run-ui.bat"), *args], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=60)


def started(folder) -> list[str]:
    """The Python that started hirejutsu and what it was started with, once it has."""
    note = folder / "started.txt"
    for _ in range(300):
        if note.exists() and note.read_text(encoding="utf-8"):
            return note.read_text(encoding="utf-8").splitlines()
        time.sleep(0.1)
    raise AssertionError("hirejutsu was not started")


def test_the_app_starts_without_a_console_and_logs_what_it_says(folder):
    if not (folder / ".venv" / "Scripts" / "pythonw.exe").exists():
        pytest.skip("this Python makes venvs without pythonw.exe")
    result = run(folder, "--port", "9000")
    assert (result.returncode, result.stdout) == (0, "")
    assert started(folder) == ["pythonw.exe", "ui", "--log", "--port", "9000"]


def test_a_venv_without_pythonw_gets_a_small_console_instead(folder):
    (folder / ".venv" / "Scripts" / "pythonw.exe").unlink(missing_ok=True)
    assert run(folder).returncode == 0
    assert started(folder) == ["python.exe", "ui"]


def test_without_a_venv_it_says_to_run_setup_first(tmp_path):
    shutil.copy(BAT, tmp_path)
    result = run(tmp_path)
    assert result.returncode == 1
    assert "Run setup.bat first to install hirejutsu." in result.stdout
