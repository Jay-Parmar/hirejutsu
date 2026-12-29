"""What the People screen gets for recruiter emails: who to write to at the day's picks, and the email to each."""

import json
import re
import time
from datetime import datetime, timezone

import pytest
from fakes import CLAUDE_URL, FakeClient, claude_reply, fixture

from hirejutsu import ai
from hirejutsu.app import App
from hirejutsu.cli import main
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
TAVILY = "https://api.tavily.com/search"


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


@pytest.fixture(autouse=True)
def web(monkeypatch):
    """The sites the app would read, answered by a fake, so no test reaches the internet."""
    fake = FakeClient()
    monkeypatch.setattr(App, "client", property(lambda app: fake))
    return fake


@pytest.fixture
def client(home):
    with AppClient(home) as client:
        yield client
        # No task may outlive the fakes.
        finish(client)


def finish(client) -> dict:
    """The last task as the app sees it, once it has finished."""
    deadline = time.monotonic() + 10
    while True:
        task = client.get("/api/task")["task"]
        if not task or not task["running"]:
            return task
        assert time.monotonic() < deadline, f"{task['name']} did not finish"
        time.sleep(0.02)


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
                                "to": "jobs@acme.com, jane@acme.com", "closed": False}]


def test_closed_picks_are_not_drafted_or_searched_but_keep_sent_mail(client, home, web):
    with Store(home / "hirejutsu.db") as store:
        store.record_listings("greenhouse", {"Acme": set()}, datetime.now(timezone.utc))
    data = client.get("/api/outreach")
    assert [draft["number"] for draft in data["drafts"]] == [3]
    assert data["left_out"].endswith("Skipped 1 closed pick.")
    assert find(client)["error"] == ""
    assert not any("acme.com" in call[1] for call in web.calls)
    day = datetime.now().astimezone().date()
    page = (home / "reports" / f"outreach-{day}.md").read_text(encoding="utf-8")
    assert "## 3. Platform Engineer at Initech" in page
    assert "Acme" not in page
    client.post("/api/outreach/1/sent", {"addresses": "jobs@acme.com"})
    sent, = client.get("/api/outreach")["emailed"]
    assert (sent["number"], sent["closed"], sent["to"]) == (1, True, "jobs@acme.com")


@pytest.mark.parametrize("status", ["interview", "offer", "rejected", "skipped"])
def test_inactive_picks_keep_sent_mail_but_skip_searches_and_rewrites(client, home, web, status):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, status)
        store.add_note(3, "Emailed j@example.org")
        store.set_status(3, status)
    data = client.get("/api/outreach")
    assert data["drafts"] == []
    assert [item["id"] for item in data["emailed"]] == [3]
    assert "Left out 2 picks you moved on from" in data["left_out"]
    assert find(client)["error"] == ""
    assert web.calls == []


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


def test_outreach_says_what_finding_recruiters_does(home, monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    with AppClient(home) as client:
        data = client.get("/api/outreach")
        assert (data["finding"], data["problem"], data["looked"]) == (
            "Reads the site of each company for hiring addresses like careers@.", "", "")
        (home / "config.yaml").write_text("resume: resume.txt\noutreach:\n  search: tavily\n  ai: true\n",
                                          encoding="utf-8")
        data = client.get("/api/outreach")
        assert data["problem"] == ("outreach.search is tavily, but TAVILY_API_KEY is not set, so there is no search "
                                   "for recruiters.")
        monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
        assert client.get("/api/outreach")["finding"] == (
            "Reads the site of each company for hiring addresses like careers@ and searches for its recruiters with "
            "Tavily, and the AI rewrites each email.")


def find(client) -> dict:
    """What looking for who to write to came to, once it has finished."""
    started = client.post("/api/outreach/find")["task"]
    assert started["name"] == "Find recruiters"
    task = finish(client)
    assert task["error"] == ""
    return task


def test_find_reads_the_site_of_each_company_in_the_background(client, home, web):
    web.routes["https://acme.com/careers"] = "<a href='mailto:careers@acme.com'>Write to us</a>"
    task = find(client)
    assert task["lines"] == ["Looking at Acme, 1 of 2", "Looking at Initech, 2 of 2", "Saving the drafts"]
    assert task["result"]["summary"] == "Found who to write to for 1 of 2 picks."
    day = datetime.now().astimezone().date().isoformat()
    assert task["result"]["files"] == [str(home / "reports" / f"outreach-{day}.md"),
                                       str(home / "reports" / f"outreach-{day}.html")]
    assert {url for _, url, _, _ in web.calls} == {"https://acme.com/", "https://acme.com/careers",
                                                   "https://acme.com/jobs", "https://acme.com/contact"}
    data = client.get("/api/outreach")
    assert re.fullmatch(r"\d\d:\d\d", data["looked"])
    acme, initech = data["drafts"]
    assert acme["contacts"] == [
        {"addresses": ["jobs@acme.com"], "sure": "stated", "found": "job post"},
        {"addresses": ["careers@acme.com"], "sure": "site", "found": "https://acme.com/careers"},
    ]
    assert (acme["looked"], initech["looked"], initech["contacts"]) == (True, True, [])
    page = (home / "reports" / f"outreach-{day}.md").read_text(encoding="utf-8")
    assert "- careers@acme.com (site): https://acme.com/careers" in page


def test_find_searches_for_recruiters_with_the_key(client, home, web, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    (home / "config.yaml").write_text("resume: resume.txt\noutreach:\n  search: tavily\n", encoding="utf-8")
    web.routes[TAVILY] = fixture("tavily_people.json")
    find(client)
    acme = client.get("/api/outreach")["drafts"][0]
    assert acme["contacts"][1] == {
        "addresses": ["jane.doe@acme.com", "jane@acme.com", "janedoe@acme.com", "jdoe@acme.com"], "sure": "guess",
        "found": "Jane Doe, Talent Acquisition Partner",
    }
    assert acme["people"][0] == {"name": "Jane Doe", "role": "Talent Acquisition Partner",
                                 "link": "https://in.linkedin.com/in/jane-doe-4a1b2c"}


def test_find_lets_the_ai_rewrite_the_emails_when_outreach_ai_is_on(client, home, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    (home / "config.yaml").write_text("resume: resume.txt\noutreach:\n  ai: true\n", encoding="utf-8")
    ai_client = FakeClient({CLAUDE_URL: claude_reply("I saw your role. My Python work fits it.")})
    monkeypatch.setattr(ai, "make_client", lambda settings: ai_client)
    assert find(client)["lines"][-2:] == ["Asking the AI to rewrite the drafts", "Saving the drafts"]
    text = client.get("/api/outreach")["drafts"][0]["text"]
    assert text == "Hi Acme team,\n\nI saw your role. My Python work fits it.\n\nBest regards,\nAsha Rao\n9876543210"
    assert len(ai_client.calls) == 2


def test_after_the_ai_fails_the_emails_keep_the_template(client, home, monkeypatch):
    (home / "config.yaml").write_text("resume: resume.txt\noutreach:\n  ai: true\n", encoding="utf-8")
    monkeypatch.setattr(ai, "make_client", lambda settings: FakeClient())
    lines = find(client)["lines"]
    assert lines[-2].startswith("The AI could not rewrite the drafts, so they stay as written: ")
    assert client.get("/api/outreach")["drafts"][0]["text"] == EMAIL


def test_what_find_found_is_kept_for_the_day(client, home, web):
    web.routes["https://acme.com/careers"] = "careers@acme.com"
    find(client)
    web.routes.clear()
    with AppClient(home) as again:
        contacts = again.get("/api/outreach")["drafts"][0]["contacts"]
    assert [group["addresses"] for group in contacts] == [["jobs@acme.com"], ["careers@acme.com"]]
    day = datetime.now().astimezone().date().isoformat()
    saved = json.loads((home / "reports" / f"outreach-{day}.json").read_text(encoding="utf-8"))
    assert saved["found"]["1"]["contacts"][1] == {"address": "careers@acme.com", "found": "https://acme.com/careers",
                                                 "confidence": "site", "name": ""}


def test_a_kept_file_that_cannot_be_read_counts_as_not_looked(client, home):
    day = datetime.now().astimezone().date().isoformat()
    (home / "reports").mkdir()
    (home / "reports" / f"outreach-{day}.json").write_text("{not json", encoding="utf-8")
    data = client.get("/api/outreach")
    assert (data["looked"], [draft["looked"] for draft in data["drafts"]]) == ("", [False, False])


def test_find_without_picks_to_write_about(client, home):
    with Store(home / "hirejutsu.db") as store, store.conn:
        store.conn.execute("DELETE FROM picks")
    assert find(client)["result"] == {"summary": "No picks to write about."}


@pytest.mark.parametrize("cache", [True, False])
def test_rewrites_follow_the_current_resume_and_cache_setting(client, home, monkeypatch, cache):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    config = f"resume: resume.txt\noutreach:\n  ai: true\nai:\n  cache_replies: {cache}\n"
    (home / "config.yaml").write_text(config, encoding="utf-8")
    model = FakeClient({CLAUDE_URL: claude_reply("My Python work fits.")})
    monkeypatch.setattr(ai, "make_client", lambda settings: model)
    find(client)
    find(client)
    assert "My Python work fits." in client.get("/api/outreach")["drafts"][0]["text"]
    (home / "resume.txt").write_text("Java developer", encoding="utf-8")
    assert "My Python work fits." not in client.get("/api/outreach")["drafts"][0]["text"]
    assert len(model.calls) == (2 if cache else 4)
    model.routes[CLAUDE_URL] = claude_reply("My Java work fits.")
    find(client)
    assert "My Java work fits." in client.get("/api/outreach")["drafts"][0]["text"]
    assert len(model.calls) == (4 if cache else 6)


def test_recruiter_replies_are_shared_by_the_cli_and_desktop(client, home, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    (home / "config.yaml").write_text("resume: resume.txt\noutreach:\n  ai: true\n", encoding="utf-8")
    model = FakeClient({CLAUDE_URL: claude_reply("Original draft.")})
    monkeypatch.setattr(ai, "make_client", lambda settings: model)
    find(client)
    command = ["--home", str(home), "outreach"]
    model.routes[CLAUDE_URL] = claude_reply("Updated draft.")
    assert main(command) == 0
    assert len(model.calls) == 2
    assert main([*command, "--refresh"]) == 0
    assert "Updated draft." in client.get("/api/outreach")["drafts"][0]["text"]
    assert len(model.calls) == 4
