"""Preview and manage worker schedules without registering a task."""

import json

import pytest
from fakes import FakeRun

from hirejutsu import agent_schedule, schedule
from hirejutsu.cli import main


@pytest.fixture
def scheduler(monkeypatch):
    fake = FakeRun()
    monkeypatch.setattr(schedule.subprocess, "run", fake)
    monkeypatch.setenv("USERDOMAIN", "PC")
    monkeypatch.setenv("USERNAME", "person")
    return fake


def run(home, capsys, *args, code=0):
    assert main(["--home", str(home), "agent", "schedule", *args]) == code
    out, err = capsys.readouterr()
    assert not err and str(home) not in out and "private" not in out
    return json.loads(out)


def test_show_defaults_to_saved_jobs_and_never_installs(tmp_path, capsys, scheduler):
    assert run(tmp_path, capsys, "show") == {
        "times": ["08:00", "11:00", "14:00", "17:00", "20:00"], "command": "agent worker --silent"}
    assert run(tmp_path, capsys, "install", "--from", "20:00", "--to", "16:00", code=1) == {
        "error": "invalid_schedule_window"}
    assert run(tmp_path / "bad%name", capsys, "install", code=1) == {"error": "invalid_schedule_path"}
    assert not scheduler.calls


def test_windows_worker_is_scoped_to_one_home(tmp_path, capsys, scheduler, monkeypatch):
    monkeypatch.setattr(schedule, "WINDOWS", True)
    home = tmp_path / "One profile"
    result = run(home, capsys, "install", "--from", "08:30", "--to", "12:30", "--every", "2", "--fetch")
    assert result == {"times": ["08:30", "10:30", "12:30"], "command": "agent worker --silent --fetch",
                      "installed": True}
    name = agent_schedule.task_name(home)
    assert scheduler.calls[0][:4] == ["schtasks", "/Create", "/TN", name]
    xml = scheduler.task_file.decode("utf-16")
    assert f'--home "{home}" agent worker --silent --fetch</Arguments>' in xml
    assert "<Interval>PT2H</Interval>" in xml and "<WakeToRun>false</WakeToRun>" in xml
    assert "--log" not in xml
    assert run(home, capsys, "status") == {"installed": True}
    assert run(home, capsys, "remove") == {"removed": True}
    assert scheduler.calls[-1] == ["schtasks", "/Delete", "/TN", name, "/F"]
    assert agent_schedule.task_name(tmp_path / "Two") != name


def test_cron_install_and_remove_keep_other_profiles_and_daily_jobs(tmp_path, capsys, scheduler, monkeypatch):
    monkeypatch.setattr(schedule, "WINDOWS", False)
    home = tmp_path / "One profile"
    other = agent_schedule.task_name(tmp_path / "Two")
    existing = f"0 9 * * * run --log # hirejutsu\n0 11 * * * worker # {other}\n"
    scheduler.replies["crontab -l"] = (0, existing, "")
    assert run(home, capsys, "status") == {"installed": False}
    assert run(home, capsys, "install", "--from", "09:00", "--to", "09:00")["installed"]
    installed = scheduler.inputs[-1]
    assert installed.startswith(existing + "0 9 * * * ")
    assert f"--home '{home}' agent worker --silent # {agent_schedule.task_name(home)}" in installed
    scheduler.replies["crontab -l"] = (0, installed, "")
    assert run(home, capsys, "status") == {"installed": True}
    assert run(home, capsys, "remove") == {"removed": True}
    assert scheduler.inputs[-1] == existing


def test_scheduler_failure_keeps_diagnostics_local(tmp_path, capsys, scheduler, monkeypatch):
    monkeypatch.setattr(schedule, "WINDOWS", True)
    scheduler.replies["schtasks /Create"] = (1, "", "private")
    assert run(tmp_path, capsys, "install", code=1) == {"error": "schedule_unavailable"}
