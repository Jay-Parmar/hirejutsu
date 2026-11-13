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


def test_a_preview_shows_the_task_the_daily_run_would_add_as_show_does(client, run):
    xml = client.get("/api/schedule/daily/preview?time=07:30&weekdays=true&wake=true")["preview"]
    assert "T07:30:00</StartBoundary>" in xml and "<Friday />" in xml and "<WakeToRun>true</WakeToRun>" in xml
    assert run.calls == []


def test_a_preview_shows_the_crontab_line_on_macos_and_linux(client, run, monkeypatch):
    monkeypatch.setattr(schedule, "WINDOWS", False)
    line = client.get("/api/schedule/daily/preview?time=07:30")["preview"]
    assert line.startswith("30 7 * * * ") and line.endswith("run --log # hirejutsu")
    line = client.get("/api/schedule/watch/preview?every=2&from=08:00&to=12:00")["preview"]
    assert line.startswith("0 8,10,12 * * * ") and line.endswith("watch --log # hirejutsu-watch")


def test_a_preview_of_the_watch_shows_its_task_as_watch_show_does(client, run):
    xml = client.get("/api/schedule/watch/preview?every=2&from=07:30&to=22:00")["preview"]
    assert "<Interval>PT2H</Interval>" in xml and "T07:30:00</StartBoundary>" in xml
    assert run.calls == []


def test_a_preview_takes_the_defaults_of_schedule(client):
    xml = client.get("/api/schedule/daily/preview")["preview"]
    assert "T09:00:00</StartBoundary>" in xml and "<ScheduleByDay>" in xml and "<WakeToRun>false</WakeToRun>" in xml
    xml = client.get("/api/schedule/watch/preview")["preview"]
    assert "<Interval>PT3H</Interval>" in xml and "T08:00:00</StartBoundary>" in xml


@pytest.mark.parametrize(("query", "error"), [
    ("daily/preview?time=25:00", "'25:00' is not a time, use HH:MM like 07:30"),
    ("daily/preview?weekdays=yes", "weekdays must be true or false"),
    ("watch/preview?every=0", "'0' is not a number of hours from 1 to 24"),
    ("watch/preview?from=21:00&to=08:00", "To has to be later than from"),
])
def test_a_preview_of_settings_that_are_no_good_says_why(client, query, error):
    response = client.send("GET", f"/api/schedule/{query}")
    assert (response.status, response.json) == (400, {"error": error})


def test_the_daily_run_is_scheduled_as_install_does(client, run):
    answer = client.post("/api/schedule/daily", {"time": "07:30", "weekdays": True, "wake": True})
    assert answer == {"message": "hirejutsu will run every weekday at 07:30."}
    assert run.calls[-1][:4] == ["schtasks", "/Create", "/TN", "hirejutsu"]
    xml = run.task_file.decode("utf-16")
    assert "T07:30:00</StartBoundary>" in xml and "<Friday />" in xml and "<WakeToRun>true</WakeToRun>" in xml


def test_scheduling_that_fails_says_why(client, run):
    run.replies["schtasks /Create"] = (1, "", "ERROR: Access is denied.\n")
    response = client.send("POST", "/api/schedule/daily", {"time": "07:30"})
    assert (response.status, response.json) == (400, {"error": "schtasks /Create failed: ERROR: Access is denied."})


def test_settings_that_are_no_good_schedule_nothing(client, run):
    for body in ({"time": "7.30"}, {"time": 730}, {"weekdays": "yes"}, {"wake": 1}):
        assert client.send("POST", "/api/schedule/daily", body).status == 400
    assert client.send("GET", "/api/schedule/daily").status == 405
    assert run.calls == []


def test_removing_the_daily_run_leaves_the_watch(client, run):
    assert client.post("/api/schedule/daily/remove") == {"message": "Removed the daily run."}
    assert [call[:4] for call in run.calls] == [
        ["schtasks", "/Query", "/TN", "hirejutsu"], ["schtasks", "/Delete", "/TN", "hirejutsu"],
    ]


def test_removing_a_daily_run_that_is_not_there_says_so(client, run):
    run.replies["schtasks /Query"] = MISSING
    assert client.post("/api/schedule/daily/remove") == {
        "message": "The daily run is not scheduled, nothing to remove.",
    }


def test_the_watch_is_scheduled_as_schedule_watch_does(client, run):
    answer = client.post("/api/schedule/watch", {"every": 2, "from": "07:30", "to": "22:00"})
    assert answer == {"message": "hirejutsu will check for new jobs every 2 hours from 07:30 to 22:00."}
    assert run.calls[-1][:4] == ["schtasks", "/Create", "/TN", "hirejutsu-watch"]
    assert "<Interval>PT2H</Interval>" in run.task_file.decode("utf-16")
    answer = client.post("/api/schedule/watch", {"every": "1", "from": "08:00", "to": "09:00"})
    assert answer["message"] == "hirejutsu will check for new jobs every hour from 08:00 to 09:00."


def test_a_watch_that_would_end_before_it_starts_is_not_scheduled(client, run):
    response = client.send("POST", "/api/schedule/watch", {"from": "21:00", "to": "08:00"})
    assert (response.status, response.json) == (400, {"error": "To has to be later than from"})
    assert run.calls == []


def test_removing_the_watch_leaves_the_daily_run(client, run):
    assert client.post("/api/schedule/watch/remove") == {"message": "Removed the watch."}
    assert run.calls[-1][:4] == ["schtasks", "/Delete", "/TN", "hirejutsu-watch"]
    run.replies["schtasks /Query"] = MISSING
    assert client.post("/api/schedule/watch/remove") == {"message": "The watch is not scheduled, nothing to remove."}


def test_waking_the_pc_is_offered_on_windows_only(client, run, monkeypatch):
    assert client.get("/api/schedule")["wake"] is True
    monkeypatch.setattr(schedule, "WINDOWS", False)
    assert client.get("/api/schedule")["wake"] is False
