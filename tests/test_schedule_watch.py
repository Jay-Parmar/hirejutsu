import sys
import xml.etree.ElementTree as ET
from datetime import datetime, time
from pathlib import PurePosixPath

import pytest

from hirejutsu import schedule

NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
TRIGGER = "Triggers/CalendarTrigger"
MORNING = datetime(2026, 10, 17, 10, 0)
HOME = PurePosixPath("/home/jay/my jobs")


@pytest.fixture
def python(tmp_path, monkeypatch):
    """A fake interpreter for sys.executable, and a fixed Windows user."""
    path = tmp_path / "venv" / "Scripts" / "python.exe"
    path.parent.mkdir(parents=True)
    path.touch()
    monkeypatch.setattr(sys, "executable", str(path))
    monkeypatch.setenv("USERDOMAIN", "PC")
    monkeypatch.setenv("USERNAME", "jay")
    return path


def parse(xml: str) -> ET.Element:
    """Read task XML the way schtasks does, from a UTF-16 file."""
    return ET.fromstring(xml.encode("utf-16"))


def find(task: ET.Element, path: str) -> str:
    return task.findtext("/".join(f"t:{part}" for part in path.split("/")), namespaces=NS)


def test_watch_times_run_every_few_hours_in_the_window():
    assert schedule.watch_times(time(8, 0), time(21, 0), 3) == [time(8), time(11), time(14), time(17), time(20)]
    assert schedule.watch_times(time(9, 30), time(17, 30), 4) == [time(9, 30), time(13, 30), time(17, 30)]


def test_watch_task_repeats_through_the_window(python, tmp_path):
    task = parse(schedule.watch_xml(tmp_path, time(8, 0), time(21, 0), 3, now=MORNING))
    assert find(task, f"{TRIGGER}/StartBoundary") == "2026-10-17T08:00:00"
    assert find(task, f"{TRIGGER}/Repetition/Interval") == "PT3H"
    assert find(task, f"{TRIGGER}/Repetition/Duration") == "PT12H1M"
    assert find(task, f"{TRIGGER}/Repetition/StopAtDurationEnd") == "false"
    assert find(task, f"{TRIGGER}/ScheduleByDay/DaysInterval") == "1"


def test_watch_task_starts_tomorrow_once_todays_window_is_over(python, tmp_path):
    task = parse(schedule.watch_xml(tmp_path, time(8, 0), time(21, 0), 3, now=datetime(2026, 10, 17, 21, 30)))
    assert find(task, f"{TRIGGER}/StartBoundary") == "2026-10-18T08:00:00"


def test_watch_task_checks_once_a_day_when_the_window_is_short(python, tmp_path):
    task = parse(schedule.watch_xml(tmp_path, time(8, 0), time(9, 0), 3, now=MORNING))
    assert find(task, f"{TRIGGER}/Repetition/Interval") is None


def test_watch_task_runs_watch_with_a_log(python, tmp_path):
    task = parse(schedule.watch_xml(tmp_path, time(8, 0), time(21, 0), 3, now=MORNING))
    assert find(task, "RegistrationInfo/Description") == "Checks company career pages for new matching jobs."
    assert find(task, "Actions/Exec/Arguments") == f'-m hirejutsu --home "{tmp_path}" watch --log'
    assert find(task, "Settings/MultipleInstancesPolicy") == "IgnoreNew"


def test_the_daily_task_does_not_repeat(python, tmp_path):
    task = parse(schedule.task_xml(tmp_path, time(9, 0), now=MORNING))
    assert find(task, "RegistrationInfo/Description") == "Fetches new jobs and picks the best matches for your resume."
    assert find(task, f"{TRIGGER}/Repetition/Interval") is None


def test_watch_cron_line(monkeypatch):
    monkeypatch.setattr(sys, "executable", "/usr/bin/python3")
    assert schedule.watch_cron_line(HOME, time(8, 30), time(21, 0), 3) == (
        "30 8,11,14,17,20 * * * /usr/bin/python3 -m hirejutsu --home '/home/jay/my jobs' watch --log # hirejutsu-watch"
    )
