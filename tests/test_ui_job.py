"""What the Job screen gets: everything about one job, how it scores, how your resume fits it, and changes to it."""

from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu import applications
from hirejutsu.models import Job
from hirejutsu.store import Store
from uiclient import AppClient

NOW = datetime.now(timezone.utc)
DESCRIPTION = """We build payments on AWS.

Requirements:
- 4+ years with Python and Django
- Kubernetes

Nice to have:
- Go

Apply at https://acme.example/careers."""
CONFIG = "resume: resume.txt\nprofile:\n  titles: [Backend Engineer]\n  years: 5\n  locations: [remote]\n"


@pytest.fixture
def home(tmp_path):
    jobs = [
        Job("lever", "1", "Backend Engineer", "Acme", "https://jobs.lever.co/acme/1", location="Pune", remote=True,
            description=DESCRIPTION, posted_at=NOW - timedelta(days=3), salary_min=1800000, salary_max=2500000,
            salary_currency="INR", salary_period="year", employment_type="Full-time", department="Payments"),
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
    assert data["description"] == DESCRIPTION
    assert data["statuses"] == ["new", "saved", "applied", "interview", "offer", "rejected", "skipped"]


def test_a_job_has_its_history_and_notes_oldest_first(client):
    assert client.get("/api/jobs/1")["history"] == [
        {"at": local(NOW - timedelta(hours=2), "%Y-%m-%d %H:%M"), "status": "applied", "note": ""},
        {"at": local(NOW - timedelta(hours=1), "%Y-%m-%d %H:%M"), "status": "", "note": "Recruiter called back"},
    ]


def test_backdated_submission_displays_before_later_notes_without_changing_state(home, client):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(2, "saved", at=NOW)
        store.add_note(2, "Saved a copy", at=NOW)
        store.set_status(2, "applied", at=NOW - timedelta(days=5))
    job = client.get("/api/jobs/2")
    assert job["status"] == "applied"
    assert [event["status"] for event in job["history"]] == ["applied", "saved", ""]
    assert history(home, 2) == [("saved", ""), (None, "Saved a copy"), ("applied", "")]


def test_a_job_distinguishes_unknown_pay_and_publication_from_first_seen(client):
    data = client.get("/api/jobs/2")
    facts = dict(data["facts"])
    assert list(facts) == ["ID", "Status", "Salary", "Posted", "First seen", "Last seen", "Source", "Link"]
    assert facts["Salary"] == "Not listed"
    assert facts["Posted"] == "Unknown"
    assert facts["First seen"] == local(NOW - timedelta(days=1))
    assert (data["url"], data["history"], data["since"]) == ("#", [], "")


def test_a_job_names_the_form_fill_fills_for_it(client):
    assert client.get("/api/jobs/1")["form"] == "Lever"
    assert client.get("/api/jobs/2")["form"] == ""


def test_the_form_is_the_one_on_the_link_fill_opens(home):
    (home / "companies.yaml").write_text("greenhouse:\n  acme: Acme\n", encoding="utf-8")
    workday = "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Engineer_R1"
    jobs = [
        Job("greenhouse", "4012345", "Backend Engineer", "Acme", "https://www.acme.com/careers/4012345"),
        Job("greenhouse", "77", "Backend Engineer", "Hooli", "https://www.hooli.example/careers/77"),
        Job("workday", "acme:R1", "Engineer", "Acme", workday),
        Job("ashby", "a1", "Engineer", "Acme", "https://jobs.ashbyhq.com/acme/a1"),
        Job("linkedin", "55", "Engineer", "Globex", "https://www.linkedin.com/jobs/view/55"),
        Job("remoteok", "56", "Engineer", "Initech", "file:///C:/careers.html?gh_jid=56"),
    ]
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, NOW)
    with AppClient(home) as client:
        forms = [client.get(f"/api/jobs/{number}")["form"] for number in range(3, 9)]
    assert forms == ["Greenhouse", "", "Workday", "Ashby", "", ""]


def test_a_companies_file_that_cannot_be_read_still_leaves_the_jobs_own_link(home):
    (home / "companies.yaml").write_text("greenhouse: [\n", encoding="utf-8")
    jobs = [
        Job("greenhouse", "4012345", "Backend Engineer", "Acme", "https://www.acme.com/careers/4012345"),
        Job("greenhouse", "4012346", "Backend Engineer", "Acme", "https://www.acme.com/careers?gh_jid=4012346"),
    ]
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, NOW)
    with AppClient(home) as client:
        assert [client.get(f"/api/jobs/{number}")["form"] for number in (3, 4)] == ["", "Greenhouse"]


def test_an_unknown_job_is_not_found(client):
    for path in ("/api/jobs/99", "/api/jobs/99/match"):
        response = client.send("GET", path)
        assert (response.status, response.json) == (404, {"error": "No job with id 99"})


@pytest.fixture
def scored(home):
    (home / "resume.txt").write_text("Asha Rao\nBackend Engineer\n- Built Django services in Python\n",
                                     encoding="utf-8")
    (home / "config.yaml").write_text(CONFIG, encoding="utf-8")
    with AppClient(home) as client:
        yield client


def test_a_job_has_how_it_scores_as_explain_shows_it(scored):
    data = scored.get("/api/jobs/1/match")
    assert 0 < data["score"] <= 1
    assert [(part["name"], part["weight"]) for part in data["parts"]] == [
        ("skills", 0.35), ("text", 0.2), ("title", 0.2), ("seniority", 0.1), ("freshness", 0.1), ("location", 0.05),
    ]
    assert data["parts"][0]["score"] == pytest.approx(1.0)
    assert {"name": "years_asked", "problem": ""} in data["checks"]
    assert data["checks"][-1] == {"name": "shortlist", "problem": ""}
    assert "Title close to Backend Engineer" in data["reasons"]


def test_a_job_says_which_filters_it_fails(home):
    (home / "resume.txt").write_text("Python developer", encoding="utf-8")
    (home / "config.yaml").write_text(CONFIG + "ranking:\n  exclude_title_words: [backend]\n", encoding="utf-8")
    with AppClient(home) as client:
        checks = client.get("/api/jobs/1/match")["checks"]
    assert {"name": "exclude_title_words", "problem": "title has backend"} in checks


def test_a_job_has_how_your_resume_fits_it_as_fit_shows_it(scored):
    data = scored.get("/api/jobs/1/match")
    assert data["resume"].startswith("Resume: resume.txt, fit 0.")
    assert data["shown"][:2] == [
        {"skill": "Python", "line": "Built Django services in Python"},
        {"skill": "Django", "line": "Built Django services in Python"},
    ]
    assert data["missing"] == [
        {"skill": "Kubernetes", "part": "required"},
        {"skill": "AWS", "part": ""},
        {"skill": "Go", "part": "nice to have"},
    ]
    assert data["years"] == "Years: the job asks 4+, you have 5"
    assert data["title"] == "Title: close to your target titles (Backend Engineer)"


def history(home, job_id: int) -> list[tuple[str | None, str]]:
    with Store(home / "hirejutsu.db") as store:
        return [(status, note) for status, _, note in store.history(job_id)]


def test_a_status_change_is_saved(home, client):
    assert client.post("/api/jobs/2/status", {"status": "saved"}) == {"id": 2, "status": "saved"}
    assert client.post("/api/jobs/2/status", {"status": "applied"}) == {"id": 2, "status": "applied"}
    assert history(home, 2) == [("saved", ""), ("applied", "")]


def test_undo_applied_removes_only_the_accidental_receipt(home, client):
    client.post("/api/jobs/2/status", {"status": "applied"})
    client.post("/api/jobs/2/status", {"status": "saved"})
    client.post("/api/jobs/2/notes", {"text": "Keep this"})
    with Store(home / "hirejutsu.db") as store:
        previous = store.get_job(2), store.history(2), store.receipts(2)
    action = client.post("/api/jobs/2/status", {"status": "applied", "undoable": True})
    event = {"event_id": action["event_id"]}
    assert len(client.get("/api/jobs/2")["receipts"]) == 2
    assert client.send("POST", "/api/jobs/1/undo", event).status == 409
    assert client.post("/api/jobs/2/undo", event) == {"id": 2, "status": "saved"}
    with Store(home / "hirejutsu.db") as store:
        assert (store.get_job(2), store.history(2), store.receipts(2)) == previous
    assert client.send("POST", "/api/jobs/2/undo", event).status == 409


@pytest.mark.parametrize(("portal", "url", "alias"), [
    ("Workable", "https://apply.workable.com/acme/j/ABC123/", "apply"),
    ("SmartRecruiters", "https://jobs.smartrecruiters.com/Acme/123", "-engineer"),
    ("Recruitee", "https://acme.recruitee.com/o/engineer", "/c/new"),
])
def test_manual_posting_links_to_the_original_attempt_after_a_reset(home, client, portal, url, alias):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("board", "a", "Engineer", "Acme", url),
                           Job("board", "b", "Engineer", "Acme", url + alias)], NOW)
    first = client.get("/api/jobs/3")
    assert first["manual_portal"] == portal and first["prior_application"] is None
    client.post("/api/jobs/3/status", {"status": "applied"})
    assert client.get("/api/jobs/4")["prior_application"] == 3
    client.post("/api/jobs/3/status", {"status": "saved"})
    reset = client.get("/api/jobs/3")
    assert reset["manual_portal"] == portal and reset["prior_application"] == 3
    client.post("/api/jobs/3/status", {"status": "applied"})
    assert len(client.get("/api/jobs/3")["receipts"]) == 2


def test_undone_submission_does_not_block_first_entry(home, client):
    url = "https://apply.workable.com/acme/j/ABC123/"
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("board", "a", "Engineer", "Acme", url)], NOW)
    action = client.post("/api/jobs/3/status", {"status": "applied", "undoable": True})
    client.post("/api/jobs/3/undo", {"event_id": action["event_id"]})
    assert client.get("/api/jobs/3")["prior_application"] is None


def test_undo_first_application_restores_manual_logging(home, client):
    body = {"title": "Engineer", "company": "Acme", "url": "https://jobs.lever.co/acme/45"}
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("lever", "45", **body)], NOW)
    action = client.post("/api/jobs/3/status", {"status": "applied", "undoable": True})
    client.post("/api/jobs/3/undo", {"event_id": action["event_id"]})
    with Store(home / "hirejutsu.db") as store:
        assert store.get_job(3).status_at is None
        assert not store.history(3) and not store.receipts(3)
    assert client.post("/api/jobs/record-applied", body) == {"id": 3, "recorded": True}


def test_undo_expires_on_another_action_even_if_that_action_is_undone(home, client):
    first = client.post("/api/jobs/2/status", {"status": "saved", "undoable": True})
    latest = client.post("/api/jobs/2/status", {"status": "skipped", "reason": "salary", "undoable": True})
    assert history(home, 2)[-1] == ("skipped", "Skipped: salary")
    assert client.send("POST", "/api/jobs/2/undo", first).status == 409
    assert client.post("/api/jobs/2/undo", latest) == {"id": 2, "status": "saved"}
    assert client.send("POST", "/api/jobs/2/undo", first).status == 409
    assert history(home, 2) == [("saved", "")]


def test_a_later_note_blocks_undo(home, client):
    action = client.post("/api/jobs/2/status", {"status": "applied", "undoable": True})
    client.post("/api/jobs/2/notes", {"text": "Contacted recruiter"})
    assert client.send("POST", "/api/jobs/2/undo", action).status == 409
    assert history(home, 2) == [("applied", ""), (None, "Contacted recruiter")]


def test_undo_requires_an_event_from_today_actions(home, client):
    client.post("/api/jobs/2/status", {"status": "applied"})
    with Store(home / "hirejutsu.db") as store:
        last = store.conn.execute("SELECT MAX(id) FROM events").fetchone()[0]
    assert client.send("POST", "/api/jobs/2/undo", {"event_id": last}).status == 409
    for invalid in (None, True, 0, -2, "1", 2**64):
        assert client.send("POST", "/api/jobs/2/undo", {"event_id": invalid}).status == 400
    assert client.send("POST", "/api/jobs/2/status", {"status": "saved", "undoable": "true"}).status == 400
    assert history(home, 2) == [("applied", "")]


def test_workday_submission_requires_the_open_posting_the_applicant_reviewed(home, client):
    link = "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Engineer_JR42"
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("workday", "42", "Engineer", "Acme", link)], NOW)
    url = "/api/jobs/3/status"
    body = {"status": "applied", "workday_revision": client.get("/api/jobs/3")["workday_revision"]}
    assert body["workday_revision"]
    for changes in ({"status": "saved"}, {"undoable": True}):
        assert client.send("POST", url, {**body, **changes}).status == 400
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("workday", "42", "Senior Engineer", "Acme", link)], NOW)
    assert client.send("POST", url, body).status == 409
    assert history(home, 3) == []
    body["workday_revision"] = client.get("/api/jobs/3")["workday_revision"]
    assert client.post(url, body) == {"id": 3, "status": "applied"}
    assert client.send("POST", url, body).status == 409
    assert len(client.get("/api/jobs/3")["receipts"]) == 1
    client.post(url, {"status": "new"})
    assert client.send("POST", url, body).status == 409


def test_workday_submission_rejects_a_closed_job(home, client):
    link = "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Engineer_JR42"
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("workday", "42", "Engineer", "Acme", link)], NOW)
        body = {"status": "applied", "workday_revision": client.get("/api/jobs/3")["workday_revision"]}
        store.record_listings("workday", {"Acme": set()}, NOW + timedelta(hours=1))
        assert store.get_job(3).closed_at
    assert client.send("POST", "/api/jobs/3/status", body).status == 409
    assert not client.get("/api/jobs/3")["receipts"]


def test_confirming_files_is_bound_to_the_plan_shown_to_the_applicant(home, client):
    plan = {"portal": "lever", "url": "https://jobs.lever.co/acme/1/apply", "job_key": "lever:1",
            "resume": {"path": "private/document.pdf", "sha256": "a" * 64}}
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "new")
        store.prepare_application(1, plan)
        assert store.claim_application(1, plan)
        store.finish_application(1, {"status": "needs_input"})
        store.release_application(1)
    url = "/api/jobs/1/status"
    stale = {"status": "applied", "confirm_plan": "old"}
    assert client.send("POST", url, stale).status == 400
    assert client.get("/api/jobs/1")["status"] == "new"
    confirmed = {"status": "applied", "confirm_plan": applications.revision(plan)}
    assert client.post(url, confirmed) == {"id": 1, "status": "applied"}
    first, second = client.get("/api/jobs/1")["receipts"]
    assert not first["confirmed"]
    assert (second["attempt"], second["confirmed"], second["channel"]) == (2, True, "lever")
    assert second["url"] == plan["url"]
    assert second["attachments"]["resume"] == {"name": "document.pdf", "sha256": "a" * 64}
    assert "private" not in str(second)
    assert client.send("POST", url, confirmed).status == 400


def test_receipts_do_not_link_unsafe_destinations(client):
    client.post("/api/jobs/2/status", {"status": "applied"})
    assert client.get("/api/jobs/2")["receipts"][0]["url"] == "#"


def test_a_skip_keeps_its_reason_as_a_note_as_skip_reason_does(home, client):
    client.post("/api/jobs/2/status", {"status": "skipped", "reason": "  too senior "})
    assert history(home, 2) == [("skipped", ""), (None, "Skipped: too senior")]


def test_a_skip_without_a_reason_has_no_note(home, client):
    client.post("/api/jobs/2/status", {"status": "skipped", "reason": " "})
    client.post("/api/jobs/2/status", {"status": "applied", "reason": "only skips have reasons"})
    assert history(home, 2) == [("skipped", ""), ("applied", "")]


def test_an_unknown_status_is_refused(home, client):
    response = client.send("POST", "/api/jobs/2/status", {"status": "hired"})
    assert (response.status, response.json["error"]) == (400, "Unknown status 'hired'. Use one of: new, saved, "
                                                              "applied, interview, offer, rejected, skipped")
    assert client.send("POST", "/api/jobs/99/status", {"status": "saved"}).status == 404
    assert history(home, 2) == []


def test_a_status_change_needs_the_app(home, client):
    response = client.send("POST", "/api/jobs/2/status", {"status": "applied"}, X_Hirejutsu_Token=None)
    assert response.status == 403
    assert history(home, 2) == []


def test_a_note_is_added_without_changing_the_status(home, client):
    assert client.post("/api/jobs/2/notes", {"text": " call on Tuesday \n"}) == {"id": 2}
    assert history(home, 2) == [(None, "call on Tuesday")]
    with Store(home / "hirejutsu.db") as store:
        assert (store.get_job(2).status, store.get_job(2).note) == ("new", "call on Tuesday")


def test_a_note_needs_some_text(home, client):
    for body, error in (({"text": "  "}, "Write the note first"), ({}, "Write the note first"),
                        ({"text": 5}, "text must be text")):
        response = client.send("POST", "/api/jobs/2/notes", body)
        assert (response.status, response.json) == (400, {"error": error})
    assert client.send("POST", "/api/jobs/99/notes", {"text": "hello"}).status == 404
    assert history(home, 2) == []


def test_a_job_is_not_scored_without_a_resume(client):
    response = client.send("GET", "/api/jobs/1/match")
    assert response.status == 400
    assert response.json["error"].startswith("Resume not found at ")
