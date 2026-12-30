"""Tracked jobs and the searchable list of all postings."""

import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus

import pytest

from hirejutsu.models import Job
from hirejutsu.store import Store
from uiclient import AppClient


def job(external_id, **fields):
    values = {"title": f"Engineer {external_id}", "company": f"Company {external_id}",
              "url": f"https://x/{external_id}"}
    values.update(fields)
    return Job("lever", external_id, **values)


@pytest.fixture
def client(tmp_path):
    now = datetime.now(timezone.utc)
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([
            job("a", title="Backend Engineer", company="Acme", location="Pune"),
            job("b", title="Data Engineer", company="Globex", remote=True),
            job("c", title="Backend Developer", company="Initech", location="Bengaluru"),
            job("d"),
        ], now)
        store.set_status(1, "applied", note="via referral", at=now - timedelta(days=2))
        store.set_status(2, "skipped", at=now - timedelta(days=1))
        store.set_status(3, "saved", at=now)
    with AppClient(tmp_path) as client:
        yield client


def ids(client, path: str) -> list[int]:
    return [row["id"] for row in client.get(path)["jobs"]]


def test_jobs_lists_the_jobs_you_marked_latest_change_first(client):
    data = client.get("/api/jobs")
    assert [row["id"] for row in data["jobs"]] == [3, 2, 1]
    assert data["jobs"][2] == {
        "id": 1, "title": "Backend Engineer", "company": "Acme", "place": "Pune", "status": "applied",
        "since": (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d"), "note": "via referral",
    }
    assert data["jobs"][1]["place"] == "Remote"
    assert data["statuses"] == ["saved", "applied", "interview", "offer", "rejected", "skipped"]


def test_jobs_can_be_filtered_by_status(client):
    assert ids(client, "/api/jobs?status=applied") == [1]
    assert ids(client, "/api/jobs?status=offer") == []


def test_jobs_can_be_searched_by_title_company_or_place(client):
    assert ids(client, "/api/jobs?q=backend") == [3, 1]
    assert ids(client, "/api/jobs?q=GLOBEX") == [2]
    assert ids(client, "/api/jobs?q=backend%20pune") == [1]
    assert ids(client, "/api/jobs?q=remote") == [2]
    assert ids(client, "/api/jobs?status=saved&q=backend") == [3]
    assert ids(client, "/api/jobs?q=nothing") == []


def test_an_unknown_status_is_refused(client):
    for status in ("nope", "new"):
        response = client.send("GET", f"/api/jobs?status={status}")
        assert response.status == 400
        assert response.json == {
            "error": f"Unknown status '{status}'. Use one of: saved, applied, interview, offer, rejected, skipped"
        }


def test_all_jobs_includes_new_and_closed_postings(client, tmp_path):
    with Store(tmp_path / "hirejutsu.db") as store:
        store.record_listings("lever", {"Acme": set()}, datetime.now(timezone.utc))
        first_seen = store.get_job(4).first_seen.astimezone().strftime("%Y-%m-%d")
    data = client.get("/api/jobs?scope=all")
    assert data["statuses"] == ["new", "saved", "applied", "interview", "offer", "rejected", "skipped"]
    assert [row["id"] for row in data["jobs"]] == [4, 3, 2, 1]
    assert data["jobs"][0] == {
        "id": 4, "title": "Engineer d", "company": "Company d", "place": "", "status": "new",
        "since": first_seen, "note": "", "closed": False, "posted": "",
    }
    assert data["jobs"][-1] == {**client.get("/api/jobs?status=applied")["jobs"][0], "closed": True, "posted": ""}
    assert ids(client, "/api/jobs?scope=all&status=new") == [4]


def test_all_jobs_search_matches_words_and_the_displayed_place(client, tmp_path):
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job("e", title="Développeur", company="100% Tech", location="Zürich", remote=True,
                               description="hidden")], datetime.now(timezone.utc))
    url = "/api/jobs?scope=all&q="
    assert ids(client, url + quote_plus("ZÜRICH déve %")) == [5]
    assert ids(client, url + "remote") == [2]
    assert ids(client, url + "backend+pune") == [1]
    assert ids(client, url + "backend&status=saved") == [3]
    assert ids(client, url + "hidden") == []


def test_all_jobs_can_find_an_exact_id(client):
    assert ids(client, "/api/jobs?scope=all&q=%234") == [4]
    assert ids(client, "/api/jobs?scope=all&q=%234&status=saved") == []
    assert ids(client, "/api/jobs?scope=all&q=%2340") == []
    assert ids(client, "/api/jobs?scope=all&q=%23" + "9" * 100) == []


def test_all_jobs_pages_filtered_results_by_first_seen_then_id(client, tmp_path):
    now = datetime.now(timezone.utc)
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job(str(i)) for i in range(50)], now + timedelta(days=1))
        store.upsert_jobs([job("old")], now - timedelta(days=1))
    url = "/api/jobs?scope=all&status=new"
    first = client.get(url)
    assert (first["page"], first["page_size"], first["total"]) == (1, 50, 52)
    assert [row["id"] for row in first["jobs"]] == list(range(54, 4, -1))
    second = client.get(url + "&page=2")
    assert (second["page"], second["total"]) == (2, 52)
    assert [row["id"] for row in second["jobs"]] == [4, 55]
    last = client.get(url + "&page=3")
    assert last["jobs"] == [] and last["total"] == 52


@pytest.mark.parametrize("query", [
    "page=0", "page=-1", "page=1.5", "page=9999999999999999999", "status=unknown",
    pytest.param("q=" + "a" * 257, id="long-search"),
])
def test_all_jobs_refuses_invalid_filters(client, query):
    assert client.send("GET", "/api/jobs?scope=all&" + query).status == 400


def test_job_search_skips_descriptions(tmp_path):
    def authorize(action, table, column, *args):
        if action == sqlite3.SQLITE_READ and table == "jobs" and column == "description":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    with Store(tmp_path / "jobs.db") as store:
        store.upsert_jobs([job("a", description="Details")], datetime.now(timezone.utc))
        store.conn.set_authorizer(authorize)
        jobs, total = store.search_jobs("engineer", "", limit=50, offset=0)
        assert len(jobs) == total == 1


@pytest.mark.parametrize("selected", [False, "1", 1, 999, None])
def test_changed_or_unknown_selected_job_cannot_create_an_unrelated_receipt(client, selected):
    body = {"title": "Engineer", "company": "Acme", "url": "https://apply.workable.com/acme/j/ABC123/",
            "job_id": selected}
    assert client.send("POST", "/api/jobs/record-applied", body).status == 400
    assert ids(client, "/api/jobs") == [3, 2, 1]


def test_log_a_job_application_once_and_preserve_its_original_note(client):
    path = "/api/jobs/record-applied"
    body = {"title": "Platform engineer", "company": "Example", "url": "https://example.org/jobs/42"}
    result = client.post(path, {**body, "note": "Via referral"})
    assert result["recorded"] is True
    assert client.post(path, {**body, "note": "Duplicate"}) == {"id": result["id"], "recorded": False}
    row = client.get("/api/jobs?status=applied&q=Example")["jobs"]
    assert [(item["id"], item["note"]) for item in row] == [(result["id"], "Via referral")]


@pytest.mark.parametrize("change", [{"title": None}, {"company": ""}, {"note": ["text"]},
                                    {"channel": "invalid"}, {"date": "9999-12-31"}, {"date": 1},
                                    {"url": "file:///private"}, {"url": "https://example.org/?token=secret"}])
def test_log_refuses_incomplete_or_private_links_without_changing_history(client, change):
    body = {"title": "Engineer", "company": "Example", "url": "https://example.org/jobs/42"}
    response = client.send("POST", "/api/jobs/record-applied", {**body, **change})
    assert response.status == 400
    assert ids(client, "/api/jobs") == [3, 2, 1]
