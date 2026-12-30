"""Saved filters, local alerts and new-only agent queries."""

from datetime import datetime, timedelta, timezone

import pytest
from test_agent_jobs import run
from uiclient import AppClient

from hirejutsu import saved_searches, store as storage
from hirejutsu.models import Job
from hirejutsu.store import Store

URL = "/api/jobs/searches"
NOW = datetime.now(timezone.utc)


def job(key, remote=True, hours=1):
    return Job("demo", str(key), f"Backend {key}", "Lab", f"https://example.org/{key}", remote=remote,
               posted_at=NOW - timedelta(hours=hours))


@pytest.fixture
def client(tmp_path):
    with AppClient(tmp_path) as app:
        yield app


def test_filters_persist_and_only_new_discoveries_count(client, tmp_path):
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job("old")], NOW)
        filters = {"status": "new", "q": "backend lab", "remote": "1", "age": "posted24", "open": "1"}
        assert client.post(URL, {"name": "Team Lab", **filters}) == {"id": 1}
        assert client.post(URL, {"name": "Data", "q": "Data"}) == {"id": 2}
        assert saved_searches.unread(store) == {}
        store.upsert_jobs([job("old"), job("onsite", False), job("expired", hours=30), job("closed"),
                           job("saved"), job("recent")], NOW)
        # SQLite can consume sequence numbers for updates. Read the real IDs.
        ids = {item.external_id: item.id for item in store.find_jobs()}
        store.set_status(ids["saved"], "saved")
        store.record_listings("demo", {"Lab": {item.key for item in store.find_jobs()
                                                if item.external_id != "closed"}}, NOW)
        assert saved_searches.unread(store) == {1: 1}
    first, second = client.get(URL)["searches"]
    assert first["name"] == "Data" and first["new"] == 0
    assert second == {"id": 1, "name": "Team Lab", "filters": filters, "seen": 1, "new": 1,
                      "through": ids["recent"]}
    assert client.get("/api/status")["searches"] == 1
    assert client.get(URL)["searches"] == [first, second]
    client.post(URL + "/1/remove")
    assert client.get(URL)["searches"] == [first]
    assert "searches" not in client.get("/api/status")
    with Store(tmp_path / "hirejutsu.db") as store:
        assert len(store.find_jobs()) == 6


def test_mark_seen_cannot_swallow_a_later_arrival_or_move_back(client, tmp_path):
    client.post(URL, {"name": "Everything"})
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job(1)], NOW)
        first = client.get(URL)["searches"][0]
        store.upsert_jobs([job(2)], NOW)
        assert [row["id"] for row in client.get("/api/jobs?scope=all&through=1")["jobs"]] == [1]
        client.post(URL + "/1/seen", {"through": first["through"]})
        assert saved_searches.unread(store) == {1: 1}
        assert [row["id"] for row in client.get("/api/jobs?scope=all&since=1")["jobs"]] == [2]
        client.post(URL + "/1/seen", {"through": 2})
        client.post(URL + "/1/seen", {"through": first["through"]})
        assert saved_searches.unread(store) == {}
        assert all(item.status == "new" for item in store.find_jobs())


def test_agent_reads_only_counts_and_cursor_pages_of_ids(client, tmp_path, capsys):
    client.post(URL, {"name": "Private search", "q": "Backend", "age": "posted7", "status": "new"})
    assert run(tmp_path, capsys, "searches") == {}
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job(i, hours=i) for i in range(1, 53)], NOW)
        assert run(tmp_path, capsys, "searches") == {"1": 52}
        args = ("searches", "1", "--after")
        first = run(tmp_path, capsys, *args, "0")
        assert first["ids"] == list(range(1, 51))
        for number in first["ids"]:
            store.set_status(number, "saved")
        assert run(tmp_path, capsys, *args, first["next_after"]) == {"ids": [51, 52]}
        assert run(tmp_path, capsys, "searches") == {"1": 2}
        assert run(tmp_path, capsys, "searches", "2", code=1) == {"error": "unknown_search"}
        assert run(tmp_path, capsys, "searches", "--after", "0", code=1) == {"error": "missing_search_id"}


@pytest.mark.parametrize("fields", [
    {"name": "  "}, {"name": "a" * 61}, {"remote": True}, {"open": "yes"}, {"status": "bad"},
    {"age": "never"}, {"q": "x" * 257}, {"q": ["backend"]}, {"name": "  LAB  "},
])
def test_rejects_invalid_or_duplicate_searches(client, fields):
    client.post(URL, {"name": "Lab"})
    assert client.send("POST", URL, {"name": "New", **fields}).status == 400
    assert len(client.get(URL)["searches"]) == 1


@pytest.mark.parametrize("through", [None, True, -1, 2, 10**19, "1"])
def test_invalid_marks_leave_alerts_untouched(client, tmp_path, through):
    client.post(URL, {"name": "Lab"})
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job(1)], NOW)
        assert client.send("POST", URL + "/1/seen", {"through": through}).status == 400
        assert saved_searches.unread(store) == {1: 1}


def test_migration_keeps_jobs_and_starts_without_alerts(tmp_path, monkeypatch):
    path = tmp_path / "jobs.db"
    old = next(i for i, step in enumerate(storage.MIGRATIONS) if "CREATE TABLE saved_searches" in step)
    with monkeypatch.context() as context:
        context.setattr(storage, "MIGRATIONS", storage.MIGRATIONS[:old])
        with Store(path) as store:
            store.upsert_jobs([job(1)], NOW)
            store.set_status(1, "saved")
            before = store.get_job(1)
    with Store(path) as store:
        assert store.get_job(1) == before
        assert saved_searches.unread(store) == {}
