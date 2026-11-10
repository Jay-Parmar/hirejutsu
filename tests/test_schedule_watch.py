import sys
import xml.etree.ElementTree as ET
from datetime import datetime, time
from pathlib import PurePosixPath

import pytest
from fakes import FakeRun

from hirejutsu import schedule
from hirejutsu.cli import main

NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
TRIGGER = "Triggers/CalendarTrigger"
MORNING = datetime(2026, 10, 17, 10, 0)
HOME = PurePosixPath("/home/jay/my jobs")
LISTING = """\
Next Run Time:                        18-10-2026 11:00:00
Last Run Time:                        17-10-2026 20:00:03
Last Result:                          0
"""
MISSING = (1, "", "ERROR: The system cannot find the file specified.\n")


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


@pytest.fixture
def run(monkeypatch):
    fake = FakeRun()
    monkeypatch.setattr(schedule.subprocess, "run", fake)
    return fake


@pytest.fixture
def windows(python, run, monkeypatch):
    """A Windows PC whose commands are recorded instead of run."""
    monkeypatch.setattr(schedule, "WINDOWS", True)
    return run


@pytest.fixture
def cron(run, monkeypatch):
    """A Mac or Linux PC whose crontab commands are recorded instead of run."""
    monkeypatch.setattr(schedule, "WINDOWS", False)
    monkeypatch.setattr(sys, "executable", "/usr/bin/python3")
    return run


def hj(home, *args) -> int:
    return main(["--home", str(home), *args])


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


def test_install_watch_registers_a_task_of_its_own(windows, tmp_path):
    schedule.install_watch(tmp_path, time(8, 0), time(21, 0), 3)
    assert windows.calls[0][:5] == ["schtasks", "/Create", "/TN", "hirejutsu-watch", "/XML"]
    assert find(ET.fromstring(windows.task_file), "Actions/Exec/Arguments").endswith(" watch --log")


def test_install_watch_replaces_only_the_watch_cron_line(cron):
    daily = schedule.cron_line(HOME, time(9, 0))
    cron.replies["crontab -l"] = (0, f"{daily}\n5 5 * * * old watch # hirejutsu-watch\n", "")
    schedule.install_watch(HOME, time(8, 0), time(21, 0), 3)
    assert cron.inputs[-1] == f"{daily}\n{schedule.watch_cron_line(HOME, time(8, 0), time(21, 0), 3)}\n"


def test_install_keeps_the_watch_cron_line(cron):
    watch = schedule.watch_cron_line(HOME, time(8, 0), time(21, 0), 3)
    cron.replies["crontab -l"] = (0, f"{watch}\n", "")
    schedule.install(HOME, time(9, 0))
    assert cron.inputs[-1] == f"{watch}\n{schedule.cron_line(HOME, time(9, 0))}\n"


def test_schedule_watch_checks_every_three_hours_from_eight_to_nine(tmp_path, windows, capsys):
    assert hj(tmp_path, "schedule", "watch") == 0
    xml = windows.task_file.decode("utf-16")
    assert "T08:00:00</StartBoundary>" in xml
    assert "<Interval>PT3H</Interval>" in xml
    assert "every 3 hours from 08:00 to 21:00" in capsys.readouterr().out


def test_schedule_watch_with_its_own_hours(tmp_path, windows, capsys):
    assert hj(tmp_path, "schedule", "watch", "--every", "1", "--from", "7:30", "--to", "22:00") == 0
    xml = windows.task_file.decode("utf-16")
    assert "T07:30:00</StartBoundary>" in xml
    assert "<Interval>PT1H</Interval>" in xml
    assert "every hour from 07:30 to 22:00" in capsys.readouterr().out


@pytest.mark.parametrize("value", ["0", "25", "1.5", "two"])
def test_schedule_watch_rejects_a_bad_number_of_hours(tmp_path, windows, capsys, value):
    with pytest.raises(SystemExit) as exc:
        hj(tmp_path, "schedule", "watch", "--every", value)
    assert exc.value.code == 2
    assert "hours from 1 to 24" in capsys.readouterr().err
    assert windows.calls == []


def test_schedule_watch_needs_the_window_to_end_after_it_starts(tmp_path, windows, capsys):
    assert hj(tmp_path, "schedule", "watch", "--from", "21:00", "--to", "08:00") == 2
    assert "--to has to be later than --from" in capsys.readouterr().out
    assert windows.calls == []


def test_schedule_watch_show_prints_the_task_without_registering_it(tmp_path, windows, capsys):
    assert hj(tmp_path, "schedule", "watch", "--show") == 0
    assert "<Interval>PT3H</Interval>" in capsys.readouterr().out
    assert windows.calls == []


def test_schedule_watch_show_prints_the_cron_line_on_macos_and_linux(tmp_path, cron, capsys):
    assert hj(tmp_path, "schedule", "watch", "--show") == 0
    assert capsys.readouterr().out.startswith("0 8,11,14,17,20 * * * ")
    assert cron.calls == []


def test_watch_status_reads_the_watch_task(windows):
    windows.replies["schtasks /Query"] = (0, LISTING, "")
    assert schedule.watch_status() == [
        ("Next run", "18-10-2026 11:00:00"),
        ("Last run", "17-10-2026 20:00:03"),
        ("Last result", "0"),
    ]
    assert windows.calls == [["schtasks", "/Query", "/TN", "hirejutsu-watch", "/V", "/FO", "LIST"]]


def test_each_status_reads_its_own_cron_line(cron):
    daily = schedule.cron_line(HOME, time(9, 0))
    watch = schedule.watch_cron_line(HOME, time(8, 0), time(21, 0), 3)
    cron.replies["crontab -l"] = (0, f"{watch}\n", "")
    assert schedule.status() is None
    assert schedule.watch_status() == [("Crontab", watch)]
    cron.replies["crontab -l"] = (0, f"{daily}\n", "")
    assert schedule.watch_status() is None


def test_schedule_status_shows_the_watch_after_the_daily_run(tmp_path, windows, capsys):
    windows.replies["schtasks /Query"] = (0, LISTING, "")
    assert hj(tmp_path, "schedule", "status") == 0
    assert capsys.readouterr().out.splitlines()[3:] == [
        "",
        "Watch",
        "Next run    18-10-2026 11:00:00",
        "Last run    17-10-2026 20:00:03",
        "Last result 0",
    ]


def test_schedule_status_with_only_the_watch(tmp_path, cron, capsys):
    watch = schedule.watch_cron_line(tmp_path, time(8, 0), time(21, 0), 3)
    cron.replies["crontab -l"] = (0, f"{watch}\n", "")
    assert hj(tmp_path, "schedule", "status") == 0
    out = capsys.readouterr().out
    assert "The daily run is not scheduled" in out
    assert f"Crontab     {watch}" in out


def test_remove_watch_deletes_only_the_watch_task(windows):
    assert schedule.remove_watch() is True
    assert [call for call in windows.calls if "/Delete" in call] == [
        ["schtasks", "/Delete", "/TN", "hirejutsu-watch", "/F"],
    ]


def test_each_remove_drops_only_its_own_cron_line(cron):
    daily = schedule.cron_line(HOME, time(9, 0))
    watch = schedule.watch_cron_line(HOME, time(8, 0), time(21, 0), 3)
    cron.replies["crontab -l"] = (0, f"{daily}\n{watch}\n", "")
    assert schedule.remove_watch() is True
    assert cron.inputs[-1] == f"{daily}\n"
    assert schedule.remove() is True
    assert cron.inputs[-1] == f"{watch}\n"


def deleted(run) -> list[str]:
    return [call[3] for call in run.calls if "/Delete" in call]


def test_schedule_remove_stops_the_daily_run_and_the_watch(tmp_path, windows, capsys):
    assert hj(tmp_path, "schedule", "remove") == 0
    assert deleted(windows) == ["hirejutsu", "hirejutsu-watch"]
    assert "no longer run by itself" in capsys.readouterr().out


def test_schedule_remove_watch_keeps_the_daily_run(tmp_path, windows, capsys):
    assert hj(tmp_path, "schedule", "remove", "--watch") == 0
    assert deleted(windows) == ["hirejutsu-watch"]
    assert "Removed the watch." in capsys.readouterr().out


def test_schedule_remove_watch_when_there_is_none(tmp_path, windows, capsys):
    windows.replies["schtasks /Query"] = MISSING
    assert hj(tmp_path, "schedule", "remove", "--watch") == 0
    assert "The watch is not scheduled, nothing to remove." in capsys.readouterr().out
