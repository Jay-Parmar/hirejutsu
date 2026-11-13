"""What the Jobs screen gets: the jobs you marked, filtered by status and searched."""

from datetime import datetime, timedelta, timezone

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
