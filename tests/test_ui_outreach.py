"""What the People screen gets for recruiter emails: who to write to at the day's picks, and the email to each."""

from datetime import datetime, timezone

import pytest

from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from uiclient import AppClient

ACME = Job("greenhouse", "1", "Backend Engineer", "Acme", "https://acme.com/jobs/1", description="Mail jobs@acme.com")
GLOBEX = Job("remoteok", "2", "Python Developer", "Globex", "https://remoteok.com/remote-jobs/2")
INITECH = Job("lever", "3", "Platform Engineer", "Initech", "https://jobs.lever.co/initech/3")
EMAIL = (
    "Hi Acme team,\n\n"
    "I saw the Backend Engineer role at Acme (https://acme.com/jobs/1) and wanted to write to you directly.\n"
    "I have 6 years of experience, much of it with Python, which the role asks for.\n"
    "Could you pass my profile to the hiring manager, or would you have time for a short call?\n"
    "Thank you for your time.\n\n"
    "Best regards,\nAsha Rao\n9876543210"
)


@pytest.fixture
def home(tmp_path):
    """Picks at Acme, whose post gives an address, Globex, from a job board, and Initech."""
    (tmp_path / "resume.txt").write_text("Backend Engineer, Acme, 2018 - 2024\nPython developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\nphone: 9876543210\n", encoding="utf-8")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([ACME, GLOBEX, INITECH], datetime.now(timezone.utc))
        store.record_picks(datetime.now().astimezone().date(),
                           [Match(job, 0.5, ["Skills: Python (1 of 3)"]) for job in store.find_jobs()])
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home) as client:
        yield client


def test_outreach_drafts_an_email_about_each_career_page_pick(client):
    data = client.get("/api/outreach")
    day = datetime.now().astimezone()
    assert (data["date"], data["unsigned"], data["emailed"]) == (f"{day:%A}, {day.day} {day:%B}", False, [])
    assert data["left_out"] == ("Left out 1 of 3 picks because they come from job boards. Add their sources to "
                                "outreach.sources to write about them too.")
    acme, initech = data["drafts"]
    assert {key: acme[key] for key in ("number", "id", "title", "company", "url", "source")} == {
        "number": 1, "id": 1, "title": "Backend Engineer", "company": "Acme", "url": "https://acme.com/jobs/1",
        "source": "Greenhouse career pages",
    }
    assert acme["contacts"] == [{"addresses": ["jobs@acme.com"], "sure": "stated", "found": "job post"}]
    assert (acme["to"], acme["subject"], acme["text"]) == ("jobs@acme.com", "Backend Engineer role at Acme", EMAIL)
    assert [search["label"] for search in acme["searches"]] == ["Web search", "LinkedIn people search"]
    assert acme["searches"][1]["url"].startswith("https://www.linkedin.com/search/results/people/?keywords=Acme")
    assert (initech["number"], initech["contacts"], initech["to"]) == (3, [], "")
    assert initech["text"].startswith("Hi Initech team,\n\n")


def test_a_pick_you_emailed_about_is_not_drafted_again(home):
    with Store(home / "hirejutsu.db") as store:
        store.add_note(1, "Emailed jobs@acme.com, jane@acme.com")
    with AppClient(home) as client:
        data = client.get("/api/outreach")
    assert [draft["id"] for draft in data["drafts"]] == [3]
    assert data["emailed"] == [{"number": 1, "id": 1, "title": "Backend Engineer", "company": "Acme",
                                "url": "https://acme.com/jobs/1", "source": "Greenhouse career pages",
                                "to": "jobs@acme.com, jane@acme.com"}]


def notes(home, job_id):
    with Store(home / "hirejutsu.db") as store:
        return [note for _, _, note in store.history(job_id)]


def test_sent_notes_who_you_wrote_to_and_the_pick_is_not_drafted_again(client, home):
    assert client.post("/api/outreach/1/sent", {"addresses": "jobs@acme.com,  jane@acme.com"}) == {
        "id": 1, "to": "jobs@acme.com, jane@acme.com"}
    assert notes(home, 1) == ["Emailed jobs@acme.com, jane@acme.com"]
    data = client.get("/api/outreach")
    assert ([draft["id"] for draft in data["drafts"]], [pick["id"] for pick in data["emailed"]]) == ([3], [1])


def test_sent_needs_email_addresses_and_a_job_that_is_there(client, home):
    for addresses, error in (("", "Say who you wrote to"), ("jobs@acme.com Jane", "Jane is not an email address")):
        response = client.send("POST", "/api/outreach/1/sent", {"addresses": addresses})
        assert (response.status, response.json) == (400, {"error": error})
    response = client.send("POST", "/api/outreach/99/sent", {"addresses": "jobs@acme.com"})
    assert (response.status, response.json) == (404, {"error": "No job with id 99"})
    assert notes(home, 1) == []


def test_outreach_says_when_your_name_is_missing_from_the_emails(home):
    (home / "applicant.yaml").unlink()
    with AppClient(home) as client:
        data = client.get("/api/outreach")
    assert data["unsigned"] is True
    assert data["drafts"][0]["text"].endswith("Thank you for your time.\n\nBest regards,")


def test_a_day_without_picks_needs_no_resume(home):
    (home / "resume.txt").unlink()
    with Store(home / "hirejutsu.db") as store, store.conn:
        store.conn.execute("DELETE FROM picks")
    with AppClient(home) as client:
        data = client.get("/api/outreach")
    assert (data["drafts"], data["emailed"], data["left_out"]) == ([], [], "")
