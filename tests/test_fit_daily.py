import logging
from datetime import datetime, timezone

import pytest

from hirejutsu.alerts import pick_alerts
from hirejutsu.config import Config
from hirejutsu.daily import pick_today
from hirejutsu.models import Job, Profile
from hirejutsu.store import Store

NOW = datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc)
DESCRIPTION = "Requirements:\n- Python, Go and Kubernetes\nNice to have:\n- Rust"
PROFILE = Profile(text="Python developer", skills=["python"])


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        store.upsert_jobs([Job("demo", "1", "Python Engineer", "Acme", "https://x/1", description=DESCRIPTION)], NOW)
        yield store


def test_each_pick_names_the_resume_version_that_fits_it_best(store, tmp_path):
    (tmp_path / "backend.txt").write_text("Python and Go developer", encoding="utf-8")
    config = Config({"resume": "resume.txt", "resumes": ["backend.txt"]}, tmp_path)
    assert pick_today(store, config, PROFILE, NOW)[0].reasons[-1] == "Best resume: backend.txt; missing: Kubernetes"
    assert store.picks(NOW.date())[0].reasons[-1] == "Best resume: backend.txt; missing: Kubernetes"


def test_without_versions_a_pick_names_what_your_resume_misses(store, tmp_path):
    assert pick_today(store, Config({}, tmp_path), PROFILE, NOW)[0].reasons[-1] == "Missing from your resume: Go, Kubernetes"


def test_a_resume_that_shows_every_skill_the_job_asks_for_adds_no_reason(store, tmp_path):
    profile = Profile(text="Python, Go and Kubernetes developer", skills=["python"])
    reasons = pick_today(store, Config({}, tmp_path), profile, NOW)[0].reasons
    assert not any(reason.startswith(("Missing", "Best resume")) for reason in reasons)


def test_a_version_that_cant_be_read_does_not_stop_the_picks(store, tmp_path, caplog):
    config = Config({"resume": "resume.txt", "resumes": ["gone.pdf"]}, tmp_path)
    with caplog.at_level(logging.WARNING, logger="hirejutsu.fit"):
        matches = pick_today(store, config, PROFILE, NOW)
    assert matches[0].reasons[-1] == "Missing from your resume: Go, Kubernetes"
    assert "gone.pdf" in caplog.text


def test_alerts_name_what_your_resume_misses_too(tmp_path):
    with Store(tmp_path / "alerts.db") as store:
        store.upsert_jobs([Job("lever", "1", "Python Engineer", "Acme", "https://x/1", description=DESCRIPTION)], NOW)
        matches = pick_alerts(store, Config({}, tmp_path), PROFILE, NOW, since=NOW)
    assert matches[0].reasons[-1] == "Missing from your resume: Go, Kubernetes"
