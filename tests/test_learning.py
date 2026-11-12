from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.learning import load_applications
from hirejutsu.models import Job
from hirejutsu.store import Store

NOW = datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc)


def job(name, source="lever", **kwargs):
    fields = {"title": f"Engineer {name}", "company": name, "url": f"https://x/{name}"}
    fields.update(kwargs)
    return Job(source, name, **fields)


def days_ago(days):
    return NOW - timedelta(days=days)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def ids(store):
    return {stored.external_id: stored.id for stored in store.find_jobs()}


def test_each_application_knows_when_you_applied_and_when_they_answered(store):
    store.upsert_jobs([job("a"), job("b"), job("c")], days_ago(30))
    found = ids(store)
    store.set_status(found["a"], "saved", at=days_ago(20))
    store.set_status(found["a"], "applied", at=days_ago(19))
    store.set_status(found["a"], "interview", at=days_ago(10))
    store.set_status(found["a"], "rejected", at=days_ago(5))
    store.set_status(found["b"], "applied", at=days_ago(3))
    store.set_status(found["c"], "skipped", at=days_ago(3))
    applications = load_applications(store)
    assert [(application.job.external_id, application.applied, application.answered)
            for application in applications] == [("a", days_ago(19), days_ago(10)), ("b", days_ago(3), None)]


def test_a_rejection_is_an_answer(store):
    store.upsert_jobs([job("a")], days_ago(30))
    store.set_status(ids(store)["a"], "applied", at=days_ago(9))
    store.set_status(ids(store)["a"], "rejected", at=days_ago(2))
    [application] = load_applications(store)
    assert application.answered == days_ago(2)
