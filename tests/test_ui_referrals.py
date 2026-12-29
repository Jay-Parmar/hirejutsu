"""What the People screen gets for referrals: who you know at the day's picks, with a message to each."""

import re
import time
from datetime import datetime, timezone

import pytest
from fakes import FakeClient, fixture

from hirejutsu.app import App
from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from uiclient import AppClient

RAZORPAY = Job("greenhouse", "1", "Backend Engineer", "Razorpay Software Private Limited",
               "https://razorpay.com/jobs/1")
INITECH = Job("lever", "2", "Platform Engineer", "Initech", "https://jobs.lever.co/initech/2")
PRIYA = (
    "Hi Priya,\n\nI hope you are doing well.\n"
    "I would like to apply for the Backend Engineer role at Razorpay Software Private Limited "
    "(https://razorpay.com/jobs/1).\n"
    "I have 6 years of experience, much of it with Python, which the role asks for.\n"
    "Would you be open to referring me? I would be happy to send you my resume.\n\nThanks,\nAsha Rao"
)


@pytest.fixture
def home(tmp_path):
    """Two picks, at Razorpay, where Priya Sharma is a connection, and at Initech, where you know nobody."""
    (tmp_path / "resume.txt").write_text("Backend Engineer, Acme, 2018 - 2024\nPython developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\n", encoding="utf-8")
    (tmp_path / "Connections.csv").write_text(fixture("linkedin_connections.csv"), encoding="utf-8")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([RAZORPAY, INITECH], datetime.now(timezone.utc))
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


def test_referrals_has_each_pick_with_a_message_to_everyone_you_know_there(client):
    data = client.get("/api/referrals")
    day = datetime.now().astimezone()
    assert (data["date"], data["count"], data["unsigned"]) == (f"{day:%A}, {day.day} {day:%B}", "1 person to ask",
                                                               False)
    first, second = data["picks"]
    assert first == {
        "number": 1, "id": 1, "title": "Backend Engineer", "company": "Razorpay Software Private Limited",
        "url": "https://razorpay.com/jobs/1", "source": "Greenhouse career pages", "asked": [], "closed": False,
        "asks": [{
            "name": "Priya Sharma", "position": "SDE 2", "how": "LinkedIn connection",
            "link": "https://www.linkedin.com/in/priya-sharma-1a2b3c", "email": "",
            "subject": "Referral for the Backend Engineer role at Razorpay Software Private Limited", "text": PRIYA,
        }],
    }
    assert (second["number"], second["company"], second["asks"], second["asked"]) == (2, "Initech", [], [])


def test_referrals_counts_your_connections(client):
    assert client.get("/api/referrals")["connections"] == {"count": 3, "how": ""}


def test_closed_picks_are_not_drafted_or_searched_but_keep_referral_notes(client, home, web, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    search_with_tavily(home)
    web.routes["https://api.tavily.com/search"] = fixture("tavily_alumni.json")
    with Store(home / "hirejutsu.db") as store:
        store.record_listings("greenhouse", {RAZORPAY.company: set()}, datetime.now(timezone.utc))
    data = client.get("/api/referrals")
    assert [pick["number"] for pick in data["picks"]] == [2]
    assert data["count"] == "Nobody to ask yet"
    assert search_alumni(client)["error"] == ""
    assert [call[3]["query"].split()[0] for call in web.calls] == ["Initech"]
    client.post("/api/referrals/1/asked", {"name": "Former contact"})
    closed = client.get("/api/referrals")["picks"][0]
    assert (closed["number"], closed["closed"], closed["asks"], closed["asked"]) == (1, True, [], ["Former contact"])


@pytest.mark.parametrize("status", ["interview", "offer", "rejected", "skipped"])
def test_inactive_picks_keep_earlier_asks_but_skip_drafts_and_searches(client, home, web, monkeypatch, status):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    search_with_tavily(home)
    web.routes["https://api.tavily.com/search"] = fixture("tavily_alumni.json")
    with Store(home / "hirejutsu.db") as store:
        store.add_note(1, "Asked Former Contact for a referral")
        store.set_status(1, status)
    first, second = client.get("/api/referrals")["picks"]
    assert first["asked"] == ["Former Contact"]
    assert first["asks"] == []
    assert second["number"] == 2
    assert search_alumni(client)["error"] == ""
    assert [call[3]["query"].split()[0] for call in web.calls] == ["Initech"]


def test_without_connections_it_says_how_to_get_them(home):
    (home / "Connections.csv").unlink()
    (home / "people.yaml").write_text("- {name: Rahul Verma, company: Initech, how: worked together}\n",
                                      encoding="utf-8")
    with AppClient(home) as client:
        data = client.get("/api/referrals")
    assert data["connections"] == {"count": 0, "how": (
        "On LinkedIn open Settings > Data privacy > Get a copy of your data and ask for Connections. When the email "
        f"comes, download the archive and copy Connections.csv from it to {home / 'Connections.csv'}."
    )}
    assert [[ask["name"] for ask in pick["asks"]] for pick in data["picks"]] == [[], ["Rahul Verma"]]
    assert data["picks"][1]["asks"][0]["how"] == "worked together"


def test_someone_you_asked_is_not_drafted_again_for_the_job(home):
    with Store(home / "hirejutsu.db") as store:
        store.add_note(1, "Asked Priya Sharma for a referral")
    with AppClient(home) as client:
        data = client.get("/api/referrals")
    assert (data["picks"][0]["asks"], data["picks"][0]["asked"]) == ([], ["Priya Sharma"])
    assert data["count"] == "Nobody to ask yet"


def notes(home, job_id):
    with Store(home / "hirejutsu.db") as store:
        return [note for _, _, note in store.history(job_id)]


def test_asked_notes_who_you_asked_and_they_are_not_drafted_again(client, home):
    assert client.post("/api/referrals/1/asked", {"name": " Priya  Sharma "}) == {"id": 1, "name": "Priya Sharma"}
    assert notes(home, 1) == ["Asked Priya Sharma for a referral"]
    pick = client.get("/api/referrals")["picks"][0]
    assert (pick["asks"], pick["asked"]) == ([], ["Priya Sharma"])


def test_asked_needs_a_name_and_a_job_that_is_there(client, home):
    for body in ({}, {"name": "  "}):
        response = client.send("POST", "/api/referrals/1/asked", body)
        assert (response.status, response.json) == (400, {"error": "Say who you asked"})
    response = client.send("POST", "/api/referrals/99/asked", {"name": "Priya Sharma"})
    assert (response.status, response.json) == (404, {"error": "No job with id 99"})
    assert notes(home, 1) == []


def test_referrals_says_when_your_name_is_missing_from_the_messages(home):
    (home / "applicant.yaml").unlink()
    with AppClient(home) as client:
        data = client.get("/api/referrals")
    assert data["unsigned"] is True
    assert data["picks"][0]["asks"][0]["text"].endswith("\n\nThanks,")


def test_a_day_without_picks_needs_no_resume(home):
    (home / "resume.txt").unlink()
    with Store(home / "hirejutsu.db") as store, store.conn:
        store.conn.execute("DELETE FROM picks")
    with AppClient(home) as client:
        data = client.get("/api/referrals")
    assert (data["picks"], data["count"]) == ([], "Nobody to ask yet")


def test_a_mistake_in_people_yaml_says_what_is_wrong(home):
    (home / "people.yaml").write_text("- {name: Anita Rao}\n", encoding="utf-8")
    with AppClient(home) as client:
        response = client.send("GET", "/api/referrals")
    assert (response.status, response.json) == (
        400, {"error": f"Each person in {home / 'people.yaml'} needs a name and company"})


def search_with_tavily(home, schools: bool = True):
    (home / "config.yaml").write_text("resume: resume.txt\nreferrals:\n  search: tavily\n", encoding="utf-8")
    if schools:
        with (home / "applicant.yaml").open("a", encoding="utf-8") as file:
            file.write("education:\n  - {school: Rungta College of Engineering and Technology}\n")


def search(home) -> dict:
    with AppClient(home) as client:
        return client.get("/api/referrals")["search"]


def test_the_alumni_search_is_ready_with_its_key_and_your_schools(home, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    search_with_tavily(home)
    assert search(home) == {"ready": True, "note": (
        "Looks for people who went to your school or worked where you did, at up to 5 of the companies. Each takes "
        "a Tavily search.")}


def test_the_alumni_search_says_why_it_cannot_run(home, monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    search_with_tavily(home, schools=False)
    assert search(home) == {"ready": False, "note": (
        "referrals.search is tavily, but TAVILY_API_KEY is not set, so there is no search for alumni.")}
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    assert search(home) == {"ready": False, "note": (
        "Add your schools and past jobs in Your details for the alumni search.")}


def search_alumni(client) -> dict:
    """What the alumni search came to, once it has finished."""
    assert client.post("/api/referrals/search")["task"]["name"] == "Search for alumni"
    return finish(client)


def test_the_alumni_search_finds_people_from_your_school_in_the_background(client, home, web, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    search_with_tavily(home)
    web.routes["https://api.tavily.com/search"] = fixture("tavily_alumni.json")
    task = search_alumni(client)
    assert (task["error"], task["lines"]) == ("", ["Looking for alumni at up to 5 companies"])
    assert task["result"] == {"summary": "Found 1 person at the 2 companies searched."}
    assert [call[3]["query"] for call in web.calls] == [
        'Razorpay Software Private Limited "Rungta College of Engineering and Technology"',
        'Initech "Rungta College of Engineering and Technology"',
    ]
    data = client.get("/api/referrals")
    assert re.fullmatch(r"\d\d:\d\d", data["searched"])
    priya, rohan = data["picks"][0]["asks"]
    assert (rohan["name"], rohan["position"], rohan["how"], rohan["link"]) == (
        "Rohan Mehta", "Software Engineer", "Went to Rungta College of Engineering and Technology too",
        "https://in.linkedin.com/in/rohan-mehta-5c6d7e")
    assert rohan["text"].startswith("Hi Rohan,\n\nLike you, I went to Rungta College of Engineering and Technology.\n")
    assert data["count"] == "2 people to ask"


def test_what_the_alumni_search_found_is_kept_for_the_day(client, home, web, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    search_with_tavily(home)
    web.routes["https://api.tavily.com/search"] = fixture("tavily_alumni.json")
    search_alumni(client)
    calls = len(web.calls)
    with AppClient(home) as again:
        asks = again.get("/api/referrals")["picks"][0]["asks"]
    assert [ask["name"] for ask in asks] == ["Priya Sharma", "Rohan Mehta"]
    assert len(web.calls) == calls


def test_the_alumni_search_says_why_it_did_not_run(client, home, web, monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    search_with_tavily(home)
    assert search_alumni(client)["error"] == (
        "referrals.search is tavily, but TAVILY_API_KEY is not set, so there is no search for alumni.")
    (home / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    assert search_alumni(client)["error"] == "The alumni search is off. Turn it on in Settings."
    assert web.calls == []


def test_a_kept_search_that_cannot_be_read_counts_as_none(client, home):
    day = datetime.now().astimezone().date().isoformat()
    (home / "reports").mkdir()
    (home / "reports" / f"alumni-{day}.json").write_text('{"at": "2026-11-13T09:00:00+05:30", "found": {"x": [1]}}',
                                                          encoding="utf-8")
    data = client.get("/api/referrals")
    assert (data["searched"], [ask["name"] for ask in data["picks"][0]["asks"]]) == ("", ["Priya Sharma"])
