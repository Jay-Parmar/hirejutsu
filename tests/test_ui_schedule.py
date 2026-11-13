"""What the Schedule screen gets: what hirejutsu schedule shows and does, without touching the real scheduler."""

import pytest
from fakes import FakeRun

from hirejutsu import schedule
from uiclient import AppClient

LISTING = """\
Next Run Time:                        14-11-2026 09:00:00
Last Run Time:                        13-11-2026 09:00:04
Last Result:                          0
"""
MISSING = (1, "", "ERROR: The system cannot find the file specified.\n")


@pytest.fixture
def run(monkeypatch):
    """A Windows PC whose commands are recorded instead of run."""
    fake = FakeRun()
    monkeypatch.setattr(schedule.subprocess, "run", fake)
    monkeypatch.setattr(schedule, "WINDOWS", True)
    monkeypatch.setenv("USERDOMAIN", "PC")
    monkeypatch.setenv("USERNAME", "jay")
    return fake


@pytest.fixture
def client(tmp_path, run):
    with AppClient(tmp_path) as client:
        yield client


def test_the_schedule_says_what_is_scheduled_as_status_does(client, run):
    run.replies["schtasks /Query"] = (0, LISTING, "")
    data = client.get("/api/schedule")
    rows = [["Next run", "14-11-2026 09:00:00"], ["Last run", "13-11-2026 09:00:04"], ["Last result", "0"]]
    assert (data["daily"], data["watch"]) == (rows, rows)
    assert [call[:4] for call in run.calls] == [
        ["schtasks", "/Query", "/TN", "hirejutsu"], ["schtasks", "/Query", "/TN", "hirejutsu-watch"],
    ]


def test_the_schedule_says_when_nothing_is_scheduled(client, run):
    run.replies["schtasks /Query"] = MISSING
    data = client.get("/api/schedule")
    assert (data["daily"], data["watch"], data["log"]) == (None, None, None)


def test_the_schedule_shows_the_end_of_the_latest_run_log(tmp_path, client, run):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "run-2026-11-12.log").write_text("older run\n", encoding="utf-8")
    (logs / "run-2026-11-13.log").write_text("--- 2026-11-13 09:00:04 ---\nSaved reports\n", encoding="utf-8")
    assert client.get("/api/schedule")["log"] == {
        "name": "run-2026-11-13.log", "lines": ["--- 2026-11-13 09:00:04 ---", "Saved reports"],
    }
