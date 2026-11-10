from hirejutsu import schedule
from hirejutsu.app import App
from hirejutsu.doctor import OK, WARN, check_schedule

DAILY = [("Next run", "18-10-2026 09:00:00")]
WATCH = [("Next run", "17-10-2026 14:00:00")]


def test_the_schedule_line_mentions_the_watch(tmp_path, monkeypatch):
    monkeypatch.setattr(schedule, "status", lambda: DAILY)
    monkeypatch.setattr(schedule, "watch_status", lambda: WATCH)
    assert check_schedule(App(tmp_path)) == (
        OK, "schedule", "next run 18-10-2026 09:00:00, watch next run 17-10-2026 14:00:00",
    )


def test_the_schedule_line_without_the_watch(tmp_path, monkeypatch):
    monkeypatch.setattr(schedule, "status", lambda: DAILY)
    monkeypatch.setattr(schedule, "watch_status", lambda: None)
    assert check_schedule(App(tmp_path)) == (OK, "schedule", "next run 18-10-2026 09:00:00")


def test_only_the_watch_is_a_warning(tmp_path, monkeypatch):
    monkeypatch.setattr(schedule, "status", lambda: None)
    monkeypatch.setattr(schedule, "watch_status", lambda: WATCH)
    assert check_schedule(App(tmp_path)) == (
        WARN, "schedule", "only the watch is scheduled, run 'hirejutsu schedule install' for the daily run",
    )
