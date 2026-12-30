"""Local goals and progress for the current day."""

from datetime import datetime, time, timedelta, timezone

import pytest

from hirejutsu.config import load_config
from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from hirejutsu.ui.api.goals import submitted_today
from uiclient import AppClient


@pytest.fixture
def client(tmp_path):
    with AppClient(tmp_path) as client:
        yield client


@pytest.mark.parametrize("invalid", [
    {}, {"reviews": 4}, {"reviews": True, "applications": 1}, {"reviews": 1, "applications": 1001},
    {"reviews": -1, "applications": 3}, {"reviews": "4", "applications": 1}, {"reviews": 1.5, "applications": 1},
    {"reviews": 2, "applications": 1, "ranking": {}},
])
def test_invalid_goals_leave_config_alone(client, tmp_path, invalid):
    assert client.send("POST", "/api/goals", invalid).status == 400
    assert not (tmp_path / "config.yaml").exists()


def test_goals_are_optional_and_preserve_other_settings(client, tmp_path):
    path = tmp_path / "config.yaml"
    original = "# Keep this comment\nranking:\n  top: 5\n"
    path.write_text(original, encoding="utf-8")
    assert client.get("/api/today")["goals"] is None
    targets = {"reviews": 10, "applications": 3}
    assert client.post("/api/goals", targets) == {"targets": targets}
    assert load_config(tmp_path).section("goals") == targets
    assert path.read_text(encoding="utf-8").startswith(original)
    assert client.get("/api/stats")["goals"]["targets"] == targets
    client.post("/api/goals", {"reviews": 0, "applications": 0})
    assert client.get("/api/today")["goals"] is None


def test_daily_counts_include_submissions_outside_the_picks_and_drop_resets(client, tmp_path):
    client.post("/api/goals", {"reviews": 4, "applications": 2})
    now = datetime.now(timezone.utc)
    with Store(tmp_path / "hirejutsu.db") as store:
        jobs = [Job("lever", str(n), "Engineer", f"Co {n}", f"https://x/{n}") for n in range(8)]
        store.upsert_jobs(jobs, now)
        store.record_picks(now.astimezone().date(), [Match(item, 0.8) for item in store.find_jobs()[:4]])
        store.set_status(1, "saved")
        store.set_status(2, "skipped")
        store.set_status(3, "applied")
        store.set_status(3, "interview")
        store.set_status(5, "applied")
        store.set_status(5, "saved")
        store.set_status(5, "offer")
        store.set_status(6, "applied", at=now - timedelta(days=2))
        store.set_status(7, "offer")
        store.set_status(8, "applied")
        store.set_status(8, "applied", at=now)
        today = client.get("/api/today")["goals"]
        assert today == client.get("/api/stats")["goals"]
        assert (today["reviews"], today["applications"]) == (3, 2)
        store.set_status(3, "new")
        assert client.get("/api/today")["goals"]["applications"] == 1


def test_submission_day_uses_local_midnight(tmp_path):
    midnight = datetime.combine(datetime.now().date(), time.min).astimezone(timezone.utc)
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([Job("lever", "1", "Engineer", "Acme", "https://x/1")], midnight)
        store.set_status(1, "applied", at=midnight - timedelta(seconds=1))
        assert submitted_today(store, midnight) == 0
        store.set_status(1, "applied", at=midnight)
        assert submitted_today(store, midnight) == 1
