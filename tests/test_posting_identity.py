"""The same hosted vacancy can arrive from a board, a feed and the company itself."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pytest

from hirejutsu import applications
from hirejutsu.alerts import pick_alerts
from hirejutsu.app import App
from hirejutsu.config import Config
from hirejutsu.daily import candidates, pick_today
from hirejutsu.models import Job, Match, Profile
from hirejutsu.store import Store
from test_applications_command import home, run


NOW = datetime(2026, 12, 29, 9, tzinfo=timezone.utc)
YESTERDAY = NOW - timedelta(days=1)
URL = "https://jobs.lever.co/acme/backend"
PROFILE = Profile(skills=["python"])


def alias():
    return Job("linkedin", "other", "Python Engineer", "Acme", URL + "/apply?source=linkedin", description="Python")


@pytest.mark.parametrize("status", ["saved", "applied", "interview", "offer", "rejected", "skipped"])
def test_a_new_alias_of_a_tracked_posting_stays_out_of_picks_and_alerts(tmp_path, status):
    config = Config({}, tmp_path)
    with Store(config.db_path) as store:
        store.upsert_jobs([Job("lever", "backend", "Engineer", "Acme", URL)], YESTERDAY)
        store.set_status(1, status)
        store.upsert_jobs([alias()], NOW)
        assert candidates(store, NOW) == []
        assert pick_alerts(store, config, PROFILE, NOW, since=NOW) == []
        assert pick_today(store, config, PROFILE, NOW) == []


def test_aliases_of_an_earlier_pick_stay_out_of_new_picks(tmp_path):
    config = Config({}, tmp_path)
    with Store(config.db_path) as store:
        store.upsert_jobs([alias()], YESTERDAY)
        store.record_picks(YESTERDAY.date(), [Match(store.get_job(1), 0.8)])
        store.upsert_jobs([Job("lever", "backend", "Engineer", "Acme", URL, description="Python")], NOW)
        assert candidates(store, NOW) == []


def test_only_one_alias_can_have_an_open_plan(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([alias()], NOW)
    assert run(home, capsys, "prepare", "1")[0] == 0
    assert run(home, capsys, "prepare", "4") == (
        1, {"job_id": 4, "status": "blocked", "reason": "duplicate_application"},
    )
    with Store(home / "hirejutsu.db") as store:
        assert store.application(4) is None


def test_filling_rechecks_status_on_other_boards(home, capsys, monkeypatch):
    assert run(home, capsys, "prepare", "1")[0] == 0
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([alias()], NOW)
        store.set_status(4, "applied")
    monkeypatch.setattr(applications.lever_application, "run", lambda *args: pytest.fail("opened browser"))
    for action in ("prepare", "fill"):
        assert run(home, capsys, action, "1") == (
            1, {"job_id": 1, "status": "blocked", "reason": "duplicate_application"},
        )


def test_concurrent_preparations_do_not_create_duplicate_plans(home, monkeypatch):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([alias()], NOW)
    both = Barrier(2, timeout=10)
    original = applications.make_plan

    def synchronized(*args):
        plan = original(*args)
        both.wait()
        return plan

    def prepare(job_id):
        app = App(home)
        with app.store:
            try:
                return applications.prepare(app, job_id)["result"]["status"]
            except applications.ApplicationBlocked as exc:
                return exc.reason

    monkeypatch.setattr(applications, "make_plan", synchronized)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(prepare, [1, 4])) == ["duplicate_application", "prepared"]
    with Store(home / "hirejutsu.db") as store:
        assert len(store.application_plans()) == 1


def test_a_receipt_protects_the_original_destination_when_a_source_link_changes(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "applied")
        changed = Job("lever", "backend", "Other", "Acme", "https://careers.example.org/acme/changed")
        store.upsert_jobs([changed, alias()], NOW)
        assert all(job.id != 4 for job in candidates(store, NOW))
    assert run(home, capsys, "prepare", "4") == (
        1, {"job_id": 4, "status": "blocked", "reason": "duplicate_application"},
    )


def test_explicitly_resetting_the_original_job_allows_a_new_attempt(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "applied")
        store.set_status(1, "new")
    assert run(home, capsys, "prepare", "1")[0] == 0
