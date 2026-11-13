"""What the Companies screen gets: the career pages hirejutsu reads, and adding, checking and starring them."""

import time
from datetime import datetime, timezone

import pytest
import yaml
from fakes import FakeClient, fixture, http_error

from hirejutsu.app import App
from hirejutsu.companies import read_starred
from hirejutsu.models import Job
from hirejutsu.store import Store
from uiclient import AppClient

LEVER = "https://jobs.lever.co/v0/postings"
GREENHOUSE = "https://boards-api.greenhouse.io/v1/boards"


@pytest.fixture(autouse=True)
def sites(monkeypatch):
    """What the job boards answer the tasks, from a dict, so no test reaches a real site."""
    fake = FakeClient()
    monkeypatch.setattr(App, "client", property(lambda app: fake))
    return fake


@pytest.fixture
def client(tmp_path):
    with AppClient(tmp_path) as client:
        yield client
        # No task may outlive the fake sites.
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


def own_companies_only(home, text):
    (home / "config.yaml").write_text("companies:\n  builtin: false\n", encoding="utf-8")
    (home / "companies.yaml").write_text(text, encoding="utf-8")


def user_file(home):
    return yaml.safe_load((home / "companies.yaml").read_text(encoding="utf-8"))


def listed(client) -> list[str]:
    return [company["key"] for company in client.get("/api/companies")["companies"]]


def test_companies_lists_the_built_in_ones_by_name(client):
    data = client.get("/api/companies")
    names = [company["name"] for company in data["companies"]]
    assert len(names) == 629 and names == sorted(names, key=str.lower)
    assert next(company for company in data["companies"] if company["name"] == "Stripe") == {
        "key": "greenhouse:stripe", "name": "Stripe", "ats": "greenhouse", "board": "stripe",
        "page": "https://job-boards.greenhouse.io/stripe", "own": False, "starred": False,
    }
    assert data["atses"][:3] == [["greenhouse", "Greenhouse"], ["lever", "Lever"], ["ashby", "Ashby"]]
    assert ["zohorecruit", "Zoho Recruit"] in data["atses"] and ["breezy", "Breezy HR"] in data["atses"]
    assert data["starred"] == []


def test_your_own_companies_are_marked_as_yours(client, tmp_path):
    (tmp_path / "companies.yaml").write_text("lever:\n  zoox: Zoox\n", encoding="utf-8")
    rows = {company["key"]: company for company in client.get("/api/companies")["companies"]}
    assert len(rows) == 630
    assert rows["lever:zoox"] == {"key": "lever:zoox", "name": "Zoox", "ats": "lever", "board": "zoox",
                                  "page": "https://jobs.lever.co/zoox", "own": True, "starred": False}
    assert rows["greenhouse:stripe"]["own"] is False


def test_only_your_own_companies_when_the_built_in_ones_are_off(client, tmp_path):
    own_companies_only(tmp_path, "workday:\n  - name: Acme\n    url: https://acme.wd3.myworkdayjobs.com/External\n")
    assert client.get("/api/companies")["companies"] == [{
        "key": "workday:acme.wd3/external", "name": "Acme", "ats": "workday", "board": "acme.wd3/External",
        "page": "https://acme.wd3.myworkdayjobs.com/External", "own": True, "starred": False,
    }]


def test_a_removed_company_is_not_listed(client, tmp_path):
    (tmp_path / "companies.yaml").write_text("removed:\n  - greenhouse:stripe\n", encoding="utf-8")
    keys = listed(client)
    assert len(keys) == 628 and "greenhouse:stripe" not in keys


def test_starred_companies_are_marked_whatever_their_spelling(client, tmp_path):
    (tmp_path / "companies.yaml").write_text("starred:\n  - Stripe, Inc.\n  - Goldman Sachs\n", encoding="utf-8")
    data = client.get("/api/companies")
    assert data["starred"] == ["Stripe, Inc.", "Goldman Sachs"]
    assert [company["key"] for company in data["companies"] if company["starred"]] == ["greenhouse:stripe"]


def test_a_companies_file_that_cannot_be_read_says_why(client, tmp_path):
    (tmp_path / "companies.yaml").write_text("- not a mapping\n", encoding="utf-8")
    response = client.send("GET", "/api/companies")
    assert response.status == 400
    assert response.json["error"].endswith("companies.yaml must contain a mapping at the top level")


def test_star_a_company_by_its_name(client, tmp_path):
    data = client.post("/api/companies/star", {"name": "Stripe, Inc."})
    assert data == {"message": "Stripe, Inc. is starred.", "starred": ["Stripe, Inc."], "keys": ["greenhouse:stripe"]}
    assert read_starred(tmp_path) == ["Stripe, Inc."]
    assert client.post("/api/companies/star", {"name": " stripe "})["message"] == "stripe is starred already."
    assert client.get("/api/companies")["starred"] == ["Stripe, Inc."]


def test_any_company_name_can_be_starred(client):
    data = client.post("/api/companies/star", {"name": "Goldman Sachs"})
    assert (data["starred"], data["keys"]) == (["Goldman Sachs"], [])


def test_unstar_a_company_by_another_spelling(client, tmp_path):
    client.post("/api/companies/star", {"name": "Stripe"})
    client.post("/api/companies/star", {"name": "Acme Inc"})
    data = client.post("/api/companies/unstar", {"name": "acme"})
    assert data == {"message": "acme is no longer starred.", "starred": ["Stripe"], "keys": ["greenhouse:stripe"]}
    assert read_starred(tmp_path) == ["Stripe"]


def test_a_star_needs_a_company_name(client):
    for path in ("/api/companies/star", "/api/companies/unstar"):
        response = client.send("POST", path, {"name": " "})
        assert (response.status, response.json) == (400, {"error": "Name the company"})
    response = client.send("POST", "/api/companies/star", {"name": "Inc."})
    assert (response.status, response.json) == (400, {"error": "'Inc.' is not a company name"})


def test_a_company_that_is_not_starred_cannot_be_unstarred(client, tmp_path):
    response = client.send("POST", "/api/companies/unstar", {"name": "Acme"})
    assert (response.status, response.json) == (400, {"error": "Acme is not starred"})
    assert not (tmp_path / "companies.yaml").exists()


def test_remove_a_company_you_added(client, tmp_path):
    (tmp_path / "companies.yaml").write_text("lever:\n  zoox: Zoox\nstarred:\n  - Zoox\n", encoding="utf-8")
    data = client.post("/api/companies/remove", {"keys": ["lever:zoox"]})
    assert data == {"message": "Removed Zoox (lever:zoox). It is listed under removed in companies.yaml."}
    assert user_file(tmp_path) == {"removed": ["lever:zoox"], "starred": ["Zoox"]}
    assert "lever:zoox" not in listed(client)


def test_stop_fetching_built_in_companies(client, tmp_path):
    data = client.post("/api/companies/remove", {"keys": ["lever:cred", "greenhouse:stripe", "lever:cred"]})
    assert data == {"message": "Stopped fetching 2 boards. They are listed under removed in companies.yaml."}
    assert user_file(tmp_path) == {"removed": ["greenhouse:stripe", "lever:cred"]}
    assert len(listed(client)) == 627


def test_only_companies_in_the_list_can_be_removed(client, tmp_path):
    response = client.send("POST", "/api/companies/remove", {"keys": ["greenhouse:stripe", "lever:nobody"]})
    assert (response.status, response.json) == (404, {"error": "lever:nobody is not in the list"})
    for keys in (None, [], "greenhouse:stripe", [1]):
        response = client.send("POST", "/api/companies/remove", {"keys": keys})
        assert (response.status, response.json) == (400, {"error": "keys must be a list of companies, like lever:acme"})
    assert not (tmp_path / "companies.yaml").exists()


def test_add_a_company_from_a_job_link_in_the_background(client, tmp_path, sites):
    sites.routes[f"{LEVER}/zoox"] = fixture("lever.json")
    link = "https://jobs.lever.co/zoox/e8a190f0-7a89-4c11-a6a0-452ff6234749"
    started = client.post("/api/companies/add", {"link": link, "name": " Zoox "})["task"]
    assert (started["name"], started["running"]) == ("Add a company", True)
    task = finish(client)
    assert (task["error"], task["lines"]) == ("", ["Checking lever:zoox"])
    assert task["result"] == {"summary": "Added Zoox (lever:zoox) with 3 open jobs."}
    assert user_file(tmp_path) == {"lever": {"zoox": "Zoox"}}
    assert "lever:zoox" in listed(client)


def test_a_company_added_without_a_name_gets_the_one_its_board_gives(client, tmp_path, sites):
    sites.routes[f"{GREENHOUSE}/acme/jobs"] = fixture("greenhouse_jobs.json")
    client.post("/api/companies/add", {"link": "greenhouse:acme"})
    assert finish(client)["result"]["summary"] == "Added Stripe (greenhouse:acme) with 3 open jobs."
    assert user_file(tmp_path)["greenhouse"] == {"acme": "Stripe"}


def test_a_board_that_lists_no_jobs_is_not_added(client, tmp_path, sites):
    client.post("/api/companies/add", {"link": "https://jobs.lever.co/nobody"})
    task = finish(client)
    assert task["error"].startswith("lever:nobody is not a live job board: 404 Client Error")
    assert task["result"] is None
    assert not (tmp_path / "companies.yaml").exists()
    assert [url for _, url, _, _ in sites.calls] == [f"{LEVER}/nobody", "https://jobs.eu.lever.co/v0/postings/nobody"]


def test_add_needs_a_link_that_names_a_board(client):
    response = client.send("POST", "/api/companies/add", {"link": "https://example.com/careers"})
    assert (response.status, response.json["error"]) == (400, (
        "Cannot tell the job board from 'https://example.com/careers'. "
        "Give its careers page URL or ats:board, like greenhouse:stripe."
    ))
    response = client.send("POST", "/api/companies/add", {"link": " ", "name": "Acme"})
    assert (response.status, response.json) == (400, {"error": "Paste the link to its careers page or one of its jobs"})
    assert client.get("/api/task") == {"task": None}


BOARDS = "lever:\n  zoox: Zoox\n  gone: Gone\n  flaky: Flaky\n"


def test_check_finds_the_boards_that_are_not_live(client, tmp_path, sites):
    own_companies_only(tmp_path, BOARDS)
    sites.routes[f"{LEVER}/zoox"] = fixture("lever.json")
    sites.routes[f"{LEVER}/flaky"] = http_error(503)
    started = client.post("/api/companies/check", {"keys": ["lever:zoox", "lever:gone", "lever:flaky"]})["task"]
    assert started["name"] == "Check pages"
    task = finish(client)
    assert task["lines"] == ["Checking 3 boards", "Checked 3 of 3"]
    assert task["result"]["summary"] == "Checked 3 boards: 1 live, 1 dead, 1 could not be checked."
    boards = task["result"]["boards"]
    assert [(board["key"], board["name"], board["state"]) for board in boards] == [
        ("lever:gone", "Gone", "dead"), ("lever:flaky", "Flaky", "unknown"),
    ]
    assert boards[0]["page"] == "https://jobs.lever.co/gone"
    assert boards[0]["why"].startswith("404 Client Error") and boards[1]["why"].startswith("503 Client Error")
    # A check changes nothing by itself.
    assert (tmp_path / "companies.yaml").read_text(encoding="utf-8") == BOARDS


def test_check_asks_only_the_boards_named(client, tmp_path, sites):
    own_companies_only(tmp_path, BOARDS)
    sites.routes[f"{LEVER}/zoox"] = fixture("lever.json")
    client.post("/api/companies/check", {"keys": ["lever:zoox"]})
    task = finish(client)
    assert (task["result"]["summary"], task["result"]["boards"]) == (
        "Checked 1 board: 1 live, 0 dead, 0 could not be checked.", [],
    )
    assert [url for _, url, _, _ in sites.calls] == [f"{LEVER}/zoox"]


def test_a_long_check_says_how_far_it_got(client, tmp_path):
    own_companies_only(tmp_path, "lever:\n" + "".join(f"  b{number}: B{number}\n" for number in range(26)))
    client.post("/api/companies/check", {"keys": [f"lever:b{number}" for number in range(26)]})
    task = finish(client)
    assert task["lines"] == ["Checking 26 boards", "Checked 25 of 26", "Checked 26 of 26"]
    assert task["result"]["summary"] == "Checked 26 boards: 0 live, 26 dead, 0 could not be checked."


def test_check_names_companies_in_the_list(client):
    response = client.send("POST", "/api/companies/check", {"keys": ["lever:nobody"]})
    assert (response.status, response.json) == (404, {"error": "lever:nobody is not in the list"})
    assert client.get("/api/task") == {"task": None}


def save_jobs(home, *jobs):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, datetime(2026, 10, 17, tzinfo=timezone.utc))


def test_find_companies_adds_the_live_boards_saved_jobs_link_to(client, tmp_path, sites):
    save_jobs(
        tmp_path,
        Job("remoteok", "1", "Engineer", "Zoox", "https://jobs.lever.co/zoox/e8a190f0-7a89-4c11-a6a0-452ff6234749"),
        Job("remoteok", "2", "Engineer", "Ghost", "https://example.com/2",
            description="Apply at https://jobs.lever.co/ghost/123 or https://job-boards.greenhouse.io/stripe."),
        Job("remoteok", "3", "Engineer", "Acme", "https://example.com/3", description="See https://jobs.lever.co/gone"),
    )
    (tmp_path / "companies.yaml").write_text("removed:\n  - lever:gone\n", encoding="utf-8")
    sites.routes[f"{LEVER}/zoox"] = fixture("lever.json")
    assert client.post("/api/companies/discover")["task"]["name"] == "Find companies"
    task = finish(client)
    assert task["lines"] == ["Looking for links to career pages in your saved jobs", "Checking 2 new boards"]
    assert task["result"]["summary"] == "Added 1 company."
    assert task["result"]["added"] == ["Added Zoox (lever:zoox) with 3 open jobs"]
    assert [line.partition(": ")[0] for line in task["result"]["skipped"]] == [
        "Skipped lever:ghost, not a live board",
    ]
    assert user_file(tmp_path) == {"lever": {"zoox": "Zoox"}, "removed": ["lever:gone"]}


def test_find_companies_says_when_no_new_board_lists_jobs(client, tmp_path):
    save_jobs(tmp_path, Job("remoteok", "1", "Engineer", "Ghost", "https://jobs.lever.co/ghost/123"))
    client.post("/api/companies/discover")
    result = finish(client)["result"]
    assert (result["summary"], result["added"], len(result["skipped"])) == (
        "Found 1 new board, but none lists jobs.", [], 1,
    )
    assert not (tmp_path / "companies.yaml").exists()


def test_find_companies_without_new_boards_asks_no_site(client, tmp_path, sites):
    save_jobs(tmp_path, Job("greenhouse", "1", "Engineer", "Stripe", "https://job-boards.greenhouse.io/stripe/jobs/1"))
    client.post("/api/companies/discover")
    task = finish(client)
    assert task["result"] == {"summary": "No new company boards in the saved jobs.", "added": [], "skipped": []}
    assert task["lines"] == ["Looking for links to career pages in your saved jobs"]
    assert sites.calls == []
