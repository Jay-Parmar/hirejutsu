"""What the page shell gets from the server."""

from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.store import Store
from hirejutsu.ui.api import shell
from uiclient import AppClient


@pytest.fixture
def client(tmp_path):
    with AppClient(tmp_path) as client:
        yield client


def test_the_status_says_when_no_jobs_were_fetched(client):
    assert client.get("/api/status") == {"fetched": "No jobs fetched yet"}


def test_the_status_says_when_jobs_were_last_fetched(tmp_path, client):
    now = datetime.now(timezone.utc)
    with Store(tmp_path / "hirejutsu.db") as store:
        store.log_fetch("greenhouse", now, 3.0, 40, 5)
        store.log_fetch("lever", now - timedelta(days=3), 2.0, 10, 1)
    fetched = client.get("/api/status")["fetched"]
    assert fetched.startswith("Jobs fetched ") and fetched.endswith(f" at {now.astimezone():%H:%M}")


def test_fetch_times_read_the_way_you_would_say_them():
    now = datetime(2026, 11, 13, 15, 0).astimezone()
    assert shell.fetched(now.replace(hour=9, minute=2), now) == "Jobs fetched today at 09:02"
    assert shell.fetched(now - timedelta(days=1), now) == "Jobs fetched yesterday at 15:00"
    assert shell.fetched(now - timedelta(days=3), now) == "Jobs fetched on 10 November at 15:00"
