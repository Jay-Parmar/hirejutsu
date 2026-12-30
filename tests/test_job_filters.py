"""Rolling time windows and availability filters on the All jobs screen."""

from datetime import datetime, timedelta, timezone

import pytest
from uiclient import AppClient

from hirejutsu import store as storage
from hirejutsu.models import Job
from hirejutsu.store import Store
from hirejutsu.ui.api import jobs

ALL = "/api/jobs?scope=all"
NOW = datetime(2026, 11, 10, 20, 15, 30, 123456, tzinfo=timezone.utc)
DAY = timedelta(days=1)
TICK = timedelta(microseconds=1)


def job(key, posted=NOW, **fields):
    return Job("demo", key, "Backend Engineer", f"Team {key}", f"https://x/{key}", posted_at=posted, **fields)


@pytest.fixture
def client(tmp_path, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    monkeypatch.setattr(jobs, "datetime", Clock)
    with AppClient(tmp_path) as client:
        yield client


def ids(client, filters=""):
    return [row["id"] for row in client.get(ALL + filters)["jobs"]]


def test_posted_windows_use_real_instants_and_break_ties_by_id(client, tmp_path):
    eastern = timezone(timedelta(hours=5, minutes=30))
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([
            job("now"), job("older", NOW - DAY - TICK), job("day", (NOW - DAY).astimezone(eastern)),
            job("week", NOW - 7 * DAY), job("old", NOW - 7 * DAY - TICK),
            job("future", NOW + TICK), job("unknown", None), job("tie"),
        ], NOW)
    assert ids(client, "&age=posted24") == [8, 1, 3]
    assert ids(client, "&age=posted7") == [8, 1, 3, 2, 4]
    rows = client.get(ALL)["jobs"]
    assert [row["id"] for row in rows] == list(range(8, 0, -1))
    assert rows[0]["posted"] == NOW.astimezone().strftime("%Y-%m-%d %H:%M")
    assert rows[1]["posted"] == ""
    assert client.get(ALL + "&age=&remote=&open=")["jobs"] == rows


def test_seen_window_uses_first_discovery_even_after_a_refresh(client, tmp_path):
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job("old")], NOW - DAY - TICK)
        store.upsert_jobs([job("unknown", None)], NOW)
        store.upsert_jobs([job("day", NOW - 10 * DAY)], NOW - DAY)
        store.upsert_jobs([job("future")], NOW + TICK)
        store.upsert_jobs([job("old")], NOW)
    assert ids(client, "&age=seen24") == [2, 3]


def test_remote_and_open_filter_the_flags_before_search_and_status(client, tmp_path):
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([
            job("city", remote=True, location="Pune"), job("unknown", location="Remote"),
            job("closed", remote=True), job("office", remote=False), job("earlier", NOW - 2 * DAY, remote=True),
        ], NOW)
        store.set_status(1, "saved", at=NOW)
        store.record_listings("demo", {"Team closed": set()}, NOW)
    assert ids(client, "&remote=1") == [5, 3, 1]
    assert ids(client, "&open=1") == [5, 4, 2, 1]
    filters = "&age=posted24&remote=1&open=1"
    assert ids(client, filters + "&status=saved&q=backend+pune") == [1]
    assert ids(client, filters + "&status=new") == []
    assert ids(client, filters + "&q=%233") == []
    assert ids(client, filters + "&q=%235") == []


def test_posted_pages_count_only_matching_rows_and_order_by_posting_time(client, tmp_path):
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job(str(i), NOW - timedelta(minutes=i), remote=True) for i in range(52)], NOW)
        store.upsert_jobs([job("onsite", remote=False), job("undated", None, remote=True)], NOW)
    url = ALL + "&age=posted24&remote=1&open=1"
    first, second, last = (client.get(f"{url}&page={n}") for n in (1, 2, 3))
    assert first["total"] == second["total"] == last["total"] == 52
    assert [row["id"] for row in first["jobs"]] == list(range(1, 51))
    assert [row["id"] for row in second["jobs"]] == [51, 52]
    assert last["jobs"] == []


@pytest.mark.parametrize("age", ["", "posted7"])
def test_cursor_skips_no_matches_after_marking_the_entire_first_page(client, tmp_path, age):
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job(str(i), NOW - timedelta(minutes=i)) for i in range(52)], NOW)
        url = ALL + "&status=new&age=" + age
        first = client.get(url)
        for row in first["jobs"]:
            store.set_status(row["id"], "saved")
        second = client.get(url + "&page=2&after=" + first["next_after"])
    assert [row["id"] for row in second["jobs"]] == ([51, 52] if age else [2, 1])
    assert second["total"] == 2
    assert not {"next_after", "previous_before"}.intersection(second)


def test_previous_returns_the_nearest_newer_rows_even_after_insertions(client, tmp_path):
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job(str(i)) for i in range(102)], NOW)
        first = client.get(ALL)
        second = client.get(ALL + "&after=" + first["next_after"])
        third = client.get(ALL + "&after=" + second["next_after"])
        store.upsert_jobs([job("new")], NOW)
        previous = client.get(ALL + "&before=" + third["previous_before"])
        assert previous["jobs"] == second["jobs"]
        assert previous["next_after"] == second["next_after"]
        assert client.get(ALL + "&before=" + previous["previous_before"])["jobs"] == first["jobs"]


@pytest.mark.parametrize("query", ["after=bad", "before=bad", "before=0", "after=0&before=0",
                                  "after=20260101121212000000.0"])
def test_invalid_cursors_are_rejected(client, query):
    assert client.send("GET", ALL + "&" + query).status == 400


@pytest.mark.parametrize("query", ["age=posted", "age=seen7", "remote=yes", "remote=0", "open=true", "open=2"])
def test_all_jobs_refuses_unsupported_filter_values(client, query):
    response = client.send("GET", ALL + "&" + query)
    assert response.status == 400
    assert query.split("=")[0] in response.json["error"]


def test_date_index_upgrade_preserves_existing_postings_and_outcomes(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    previous = next(i for i, migration in enumerate(storage.MIGRATIONS) if "CREATE INDEX jobs_posted_at" in migration)
    with monkeypatch.context() as old:
        old.setattr(storage, "MIGRATIONS", storage.MIGRATIONS[:previous])
        with Store(path) as store:
            store.upsert_jobs([job("1", remote=True)], NOW)
            store.set_status(1, "applied", "Keep this note", at=NOW)
            before = store.get_job(1), store.history(1), store.receipts(1)

    with Store(path) as store:
        indexes = {row[1] for row in store.conn.execute("PRAGMA index_list(jobs)")}
        assert {"jobs_posted_at", "jobs_first_seen"} <= indexes
        assert (store.get_job(1), store.history(1), store.receipts(1)) == before
