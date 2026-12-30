"""What the Follow-ups screen gets: the day's to-do list with a message for each follow-up due."""

from datetime import datetime, timedelta, timezone

import pytest
from fakes import fixture

from hirejutsu.followups import day_text
from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from uiclient import AppClient

ACME = Job("greenhouse", "1", "Backend Engineer", "Acme", "https://acme.com/jobs/1")
RAZORPAY = Job("lever", "2", "Platform Engineer", "Razorpay", "https://jobs.lever.co/razorpay/2")
GLOBEX = Job("lever", "3", "Data Engineer", "Globex", "javascript:alert(1)")
APPLIED = datetime.now(timezone.utc) - timedelta(days=15)


def days_ago(days):
    return datetime.now(timezone.utc) - timedelta(days=days)


@pytest.fixture
def home(tmp_path):
    """A pick at Razorpay, where you know Priya Sharma, and an application to Acme 15 days ago with an email."""
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\n", encoding="utf-8")
    (tmp_path / "Connections.csv").write_text(fixture("linkedin_connections.csv"), encoding="utf-8")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([ACME, RAZORPAY, GLOBEX], days_ago(60))
        store.record_picks(datetime.now().astimezone().date(), [Match(store.get_job(2), 0.5)])
        store.set_status(1, "applied", at=APPLIED)
        store.add_note(1, "Emailed jobs@acme.com", at=APPLIED)
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home) as client:
        yield client


def test_followups_has_the_days_to_do_list_in_order(client):
    data = client.get("/api/followups")
    day = datetime.now().astimezone()
    assert (data["date"], data["count"], data["unsigned"]) == (f"{day:%A}, {day.day} {day:%B}",
                                                               "4 things to do today", False)
    assert data["apply"] == [{"number": 1, "id": 2, "title": "Platform Engineer", "company": "Razorpay"}]
    assert data["asks"] == [{"id": 2, "title": "Platform Engineer", "company": "Razorpay", "person": "Priya Sharma"}]
    assert [(due["id"], due["title"], due["company"], due["url"]) for due in data["due"]] == [
        (1, "Backend Engineer", "Acme", "https://acme.com/jobs/1"),
    ]
    assert data["quiet"] == []


def test_each_follow_up_due_has_its_message(client):
    applied, emailed = client.get("/api/followups")["due"][0]["steps"]
    assert applied["note"] == f"Applied on {day_text(APPLIED)}. Check the status on the site where you applied."
    assert applied["to"] == applied["subject"] == applied["text"] == ""
    assert applied["key"] != emailed["key"]
    assert applied["target"] == "Application"
    assert emailed["target"] == "jobs@acme.com"
    assert emailed["note"] == f"Emailed jobs@acme.com on {day_text(APPLIED)}."
    assert (emailed["to"], emailed["subject"]) == ("jobs@acme.com", "Re: Backend Engineer role at Acme")
    assert emailed["text"].startswith(f"Hi Acme team,\n\nI wrote to you on {day_text(APPLIED)} about the Backend "
                                      "Engineer role at Acme (https://acme.com/jobs/1).")
    assert emailed["text"].endswith("\n\nThanks,\nAsha Rao")


def test_a_plain_application_gets_an_email_to_the_address_outreach_found(home):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(3, "applied", at=APPLIED)
    (home / "reports").mkdir()
    (home / "reports" / "outreach-2026-11-01.md").write_text(
        "## 1. Data Engineer at Globex\nhttps://globex.com/jobs/3 | via Lever career pages | id 3\n\n"
        "Who to write to:\n- jobs@globex.com (stated): job post\n", encoding="utf-8")
    with AppClient(home) as client:
        due = client.get("/api/followups")["due"]
    assert [item["id"] for item in due] == [1, 3]
    step = due[1]["steps"][0]
    assert step["note"].endswith("Check the status on the site where you applied, or write to jobs@globex.com.")
    assert (step["to"], step["subject"]) == ("jobs@globex.com", "My application for the Data Engineer role at Globex")
    # A link that is not a web link has none.
    assert due[1]["url"] == "#"


def test_followups_says_when_your_name_is_missing_from_the_messages(home):
    (home / "applicant.yaml").unlink()
    with AppClient(home) as client:
        data = client.get("/api/followups")
    assert data["unsigned"] is True
    assert data["due"][0]["steps"][1]["text"].endswith("\n\nThanks,")


def test_an_application_that_went_to_no_reply_today_is_listed(home):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(3, "applied", at=days_ago(40))
        store.add_note(3, "No reply after 21 days")
    with AppClient(home) as client:
        data = client.get("/api/followups")
    assert data["quiet"] == [{"id": 3, "title": "Data Engineer", "company": "Globex"}]
    assert [due["id"] for due in data["due"]] == [1]


def test_reading_the_followups_changes_nothing(home):
    with Store(home / "hirejutsu.db") as store:
        # Long enough ago to go to no reply, which only hirejutsu run and followups note.
        store.set_status(3, "applied", at=days_ago(40))
        before = store.histories()
    with AppClient(home) as client:
        data = client.get("/api/followups")
        assert [due["id"] for due in data["due"]] == [1]
        assert [job["id"] for job in data["quiet"]] == [3]
    with Store(home / "hirejutsu.db") as store:
        assert store.histories() == before
    assert not (home / "reports").exists()


def notes(home, job_id):
    with Store(home / "hirejutsu.db") as store:
        return [note for _, _, note in store.history(job_id) if note]


def test_done_notes_that_you_followed_up_and_the_job_waits_for_an_answer(client, home):
    applied, emailed = client.get("/api/followups")["due"][0]["steps"]
    assert client.post("/api/followups/1/done", {"step": emailed["key"]}) == {
        "id": 1, "note": "Followed up with jobs@acme.com",
    }
    assert notes(home, 1) == ["Emailed jobs@acme.com", "Followed up with jobs@acme.com"]
    assert client.get("/api/followups")["due"][0]["steps"] == [applied]
    client.post("/api/followups/1/done", {"step": applied["key"]})
    data = client.get("/api/followups")
    assert (data["due"], data["count"]) == ([], "2 things to do today")
    with Store(home / "hirejutsu.db") as store:
        assert store.get_job(1).status == "applied"


@pytest.mark.parametrize("body", [{}, {"step": None}, {"step": ""}, {"step": "1", "email": "bad@example.org"}])
def test_done_requires_exactly_one_step(client, home, body):
    assert client.send("POST", "/api/followups/1/done", body).status == 400
    assert notes(home, 1) == ["Emailed jobs@acme.com"]


def test_one_job_includes_snoozed_waiting_and_early_steps_without_stale_drafts(client, home):
    applied, emailed = client.get("/api/followups/1")["steps"]
    until = (datetime.now().astimezone().date() + timedelta(days=4)).isoformat()
    client.post("/api/followups/1/snooze", {"step": applied["key"], "until": until})
    client.post("/api/followups/1/done", {"step": emailed["key"]})
    assert client.get("/api/followups")["due"] == []
    with Store(home / "hirejutsu.db") as store:
        store.add_note(1, "Asked Ravi for a referral")
    later, waiting, early = client.get("/api/followups/1")["steps"]
    assert later["snoozed"] and later["due"] == until
    assert waiting["done"] and not early["snoozed"]
    assert all("text" not in item for item in (later, waiting, early))
    assert client.send("POST", "/api/followups/1/reply", {"step": applied["key"]}).status == 409
    client.post("/api/followups/1/reply", {"step": waiting["key"]})
    assert client.get("/api/followups/1")["steps"] == [later, early]
    assert notes(home, 1)[-1] == "Reply from jobs@acme.com"


def test_stale_or_replayed_step_cannot_modify_a_different_job(client, home):
    key = client.get("/api/followups/1")["steps"][0]["key"]
    assert client.send("POST", "/api/followups/2/done", {"step": key}).status == 409
    client.post("/api/followups/1/reply", {"step": key})
    assert client.send("POST", "/api/followups/1/reply", {"step": key}).status == 409
    assert notes(home, 1).count("Reply from the hiring team") == 1
    assert not notes(home, 2)


def test_done_for_a_job_that_is_not_there(client):
    response = client.send("POST", "/api/followups/99/done", {})
    assert (response.status, response.json) == (404, {"error": "No job with id 99"})


def test_a_day_with_nothing_to_do(tmp_path):
    with AppClient(tmp_path) as client:
        data = client.get("/api/followups")
    assert (data["count"], data["apply"], data["asks"], data["due"], data["quiet"]) == (
        "Nothing to do today", [], [], [], [])
