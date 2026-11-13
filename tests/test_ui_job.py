"""What the Job screen gets: everything about one job, how it scores, how your resume fits it, and changes to it."""

from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.models import Job
from hirejutsu.store import Store
from uiclient import AppClient

NOW = datetime.now(timezone.utc)


@pytest.fixture
def home(tmp_path):
    jobs = [
        Job("lever", "1", "Backend Engineer", "Acme", "https://jobs.lever.co/acme/1", location="Pune", remote=True,
            description="We use Python and Django.\nApply at https://acme.example/careers.",
            posted_at=NOW - timedelta(days=3), salary_min=1800000, salary_max=2500000, salary_currency="INR",
            salary_period="year", employment_type="Full-time", department="Payments"),
        Job("remoteok", "2", "Data Engineer", "Globex", "javascript:alert(1)"),
    ]
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, NOW - timedelta(days=1))
        store.set_status(1, "applied", at=NOW - timedelta(hours=2))
        store.add_note(1, "Recruiter called back", at=NOW - timedelta(hours=1))
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home) as client:
        yield client


def local(at: datetime, fmt: str = "%Y-%m-%d") -> str:
    return at.astimezone().strftime(fmt)


def test_a_job_has_what_show_prints(client):
    data = client.get("/api/jobs/1")
    assert {key: data[key] for key in ("id", "title", "company", "url", "status", "since")} == {
        "id": 1, "title": "Backend Engineer", "company": "Acme", "url": "https://jobs.lever.co/acme/1",
        "status": "applied", "since": local(NOW - timedelta(hours=2)),
    }
    assert data["facts"] == [
        ["ID", "1"],
        ["Status", f"applied since {local(NOW - timedelta(hours=2))}"],
        ["Location", "Pune"],
        ["Remote", "yes"],
        ["Salary", "INR 18,00,000 - 25,00,000 / year"],
        ["Type", "Full-time"],
        ["Department", "Payments"],
        ["Posted", local(NOW - timedelta(days=3))],
        ["First seen", local(NOW - timedelta(days=1))],
        ["Last seen", local(NOW - timedelta(days=1))],
        ["Source", "Lever career pages"],
        ["Link", "https://jobs.lever.co/acme/1"],
    ]
    assert data["description"] == "We use Python and Django.\nApply at https://acme.example/careers."
    assert data["statuses"] == ["new", "saved", "applied", "interview", "offer", "rejected", "skipped"]


def test_a_job_has_its_history_and_notes_oldest_first(client):
    assert client.get("/api/jobs/1")["history"] == [
        {"at": local(NOW - timedelta(hours=2), "%Y-%m-%d %H:%M"), "status": "applied", "note": ""},
        {"at": local(NOW - timedelta(hours=1), "%Y-%m-%d %H:%M"), "status": "", "note": "Recruiter called back"},
    ]


def test_a_job_leaves_out_what_is_not_known(client):
    data = client.get("/api/jobs/2")
    assert [label for label, value in data["facts"]] == ["ID", "Status", "First seen", "Last seen", "Source", "Link"]
    assert (data["url"], data["history"], data["since"]) == ("#", [], "")


def test_an_unknown_job_is_not_found(client):
    response = client.send("GET", "/api/jobs/99")
    assert (response.status, response.json) == (404, {"error": "No job with id 99"})
