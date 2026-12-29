import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pytest

from hirejutsu import store as store_module
from hirejutsu.errors import HirejutsuError
from hirejutsu.models import Job
from hirejutsu.store import Store


NOW = datetime(2026, 12, 29, tzinfo=timezone.utc)
REVIEW = {"status": "ready_for_review", "filled": 3}
INTERRUPTED = {"status": "needs_user", "reason": "interrupted"}


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "hirejutsu.db"
    jobs = [
        Job("lever", "backend", "Backend Engineer", "Acme", "https://jobs.lever.co/acme/backend"),
        Job("lever", "frontend", "Frontend Engineer", "Acme", "https://jobs.lever.co/acme/frontend"),
    ]
    with Store(path) as store:
        store.upsert_jobs(jobs, NOW)
        plans = {
            job.id: {"url": job.url + "/apply", "resume": f"{job.external_id}.docx"}
            for job in store.find_jobs()
        }
    return path, plans


def test_repeat_preparation_preserves_the_result_and_role_specific_plan(database):
    path, plans = database
    with Store(path) as store:
        for job_id, plan in plans.items():
            assert store.prepare_application(job_id, plan)["result"] == {"status": "prepared"}
        job_id = next(iter(plans))
        assert store.claim_application(job_id, plans[job_id])
        store.finish_application(job_id, REVIEW)
        store.release_application(job_id)

    with Store(path) as store:
        same_plan = dict(reversed(list(plans[job_id].items())))
        assert store.prepare_application(job_id, same_plan) == {
            "job_id": job_id, "plan": same_plan, "result": REVIEW, "running": False,
        }
        assert {record["job_id"]: record["plan"] for record in store.application_plans()} == plans
        assert store.get_job(job_id).status == "new"
        assert store.history(job_id) == []


def test_claim_checks_revision_and_preserves_a_running_plan(database):
    path, plans = database
    job_id, plan = next(iter(plans.items()))
    changed = {**plan, "resume": "new-version.docx"}
    with Store(path) as store:
        store.prepare_application(job_id, plan)
        store.prepare_application(job_id, changed)
        assert not store.claim_application(job_id, plan)
        assert store.claim_application(job_id, changed)
        with pytest.raises(HirejutsuError, match="still running"):
            store.prepare_application(job_id, plan)
        store.release_application(job_id)
        assert store.application(job_id)["result"] == INTERRUPTED
        assert store.prepare_application(job_id, plan)["result"] == {"status": "prepared"}


def test_only_one_runner_can_hold_either_job_even_after_reporting_review(database):
    path, plans = database
    with Store(path) as store:
        for job_id, plan in plans.items():
            store.prepare_application(job_id, plan)

    barrier = Barrier(len(plans), timeout=5)

    def claim(job_id):
        with Store(path) as candidate:
            barrier.wait()
            return candidate.claim_application(job_id, plans[job_id])

    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = dict(zip(plans, pool.map(claim, plans)))

    assert sum(claims.values()) == 1
    owner = next(job_id for job_id in plans if claims[job_id])
    other = next(job_id for job_id in plans if not claims[job_id])
    with Store(path) as store:
        store.finish_application(owner, REVIEW)
        assert store.application(owner)["running"]
        assert not store.claim_application(other, plans[other])
        store.release_application(owner)
        assert store.claim_application(other, plans[other])


@pytest.mark.parametrize("result", [
    None, REVIEW, {"status": "needs_input", "questions": [{"label": "Why Acme?"}]},
    {"status": "blocked", "reason": "plan_changed"},
])
def test_recovery_preserves_a_published_result_and_allows_retry(database, result):
    path, plans = database
    job_id, plan = next(iter(plans.items()))
    with Store(path) as store:
        store.prepare_application(job_id, plan)
        assert store.claim_application(job_id, plan)
        if result:
            store.finish_application(job_id, result)

    with Store(path) as store:
        assert store.recover_applications() == 1
        assert store.recover_applications() == 0
        assert store.application(job_id)["result"] == (result or INTERRUPTED)
        assert not store.application(job_id)["running"]
        assert store.claim_application(job_id, plan)


def test_claim_rechecks_status_and_posting_closure(database):
    path, plans = database
    first, second = plans
    with Store(path) as store:
        for job_id, plan in plans.items():
            store.prepare_application(job_id, plan)
        store.set_status(first, "applied")
        store.record_listings("lever", {"Acme": {store.get_job(first).key}}, NOW)
        assert not store.claim_application(first, plans[first])
        assert not store.claim_application(second, plans[second])


def test_prune_keeps_jobs_with_an_application_plan(database):
    path, plans = database
    first, second = plans
    with Store(path) as store:
        store.prepare_application(first, plans[first])
        assert store.prune(NOW + timedelta(days=1)) == 1
        assert store.get_job(second) is None
        assert store.application(first)["plan"] == plans[first]


def test_active_plans_include_a_running_job_until_release(database):
    path, plans = database
    first, second = plans
    with Store(path) as store:
        for job_id, plan in plans.items():
            store.prepare_application(job_id, plan)
        assert store.claim_application(first, plans[first])
        store.set_status(first, "applied")
        store.set_status(second, "saved")
        assert [record["job_id"] for record in store.application_plans(active_only=True)] == [first, second]
        store.record_listings("lever", {"Acme": {store.get_job(first).key}}, NOW)
        assert [record["job_id"] for record in store.application_plans(active_only=True)] == [first]
        store.release_application(first)
        assert store.application_plans(active_only=True) == []
        assert [record["job_id"] for record in store.application_plans()] == [first, second]


@pytest.mark.parametrize("old_version", [0, 3])
def test_two_stores_can_upgrade_the_same_database_at_startup(tmp_path, monkeypatch, old_version):
    path = tmp_path / "old.db"
    migrations = store_module.MIGRATIONS
    with monkeypatch.context() as old:
        old.setattr(store_module, "MIGRATIONS", migrations[:old_version])
        with Store(path):
            pass

    barrier = Barrier(2, timeout=5)

    def start():
        barrier.wait()
        with Store(path) as store:
            assert store.application_plans() == []
            return store.conn.execute("PRAGMA user_version").fetchone()[0]

    with ThreadPoolExecutor(max_workers=2) as pool:
        starts = [pool.submit(start) for _ in range(2)]
        assert [startup.result() for startup in starts] == [len(migrations)] * 2


def test_a_failed_migration_rolls_back_the_schema_and_version(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    migrations = store_module.MIGRATIONS
    with monkeypatch.context() as broken:
        broken.setattr(store_module, "MIGRATIONS", [*migrations, "CREATE TABLE sample (id INTEGER); INVALID SQL;"])
        with pytest.raises(sqlite3.OperationalError, match="syntax error"):
            Store(path)

    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 0
        assert connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall() == []
    connection.close()
    with Store(path) as store:
        assert store.application_plans() == []
