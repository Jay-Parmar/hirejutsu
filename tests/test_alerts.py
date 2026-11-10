import sqlite3
from datetime import datetime, timezone

import pytest

from hirejutsu.models import Job
from hirejutsu.store import MIGRATIONS, Store

NOW = datetime(2026, 10, 17, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def test_the_store_remembers_alerted_jobs(store):
    store.upsert_jobs([Job("lever", "1", "Engineer", "Acme", "https://x/1"),
                       Job("lever", "2", "Designer", "Acme", "https://x/2")], NOW)
    first, _ = store.find_jobs()
    assert store.alerted_job_ids() == set()
    store.record_alerts([first.id], NOW)
    assert store.alerted_job_ids() == {first.id}


def test_an_older_database_gets_the_alerts_table(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    for script in MIGRATIONS[:3]:
        conn.executescript(script)
    conn.execute("PRAGMA user_version = 3")
    conn.close()
    with Store(path) as store:
        assert store.alerted_job_ids() == set()
