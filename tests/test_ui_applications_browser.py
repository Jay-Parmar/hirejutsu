"""Applications in the desktop app, with a local stand-in for the job board."""

import json
import re
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from threading import Event

from fakes import FakePage

from hirejutsu import applications, lever_application
from hirejutsu import browser as forms
from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from test_applications_command import home
from test_ui_browser import browser, client, expect, page, problems


def open_inbox(page, home):
    with Store(home / "hirejutsu.db") as store:
        picks = [Match(store.get_job(number), 0.8, []) for number in (1, 2, 3)]
        store.record_picks(date.today(), picks)
    page.get_by_role("link", name="Applications", exact=True).click()
    return page.locator(".applications .card")


def test_today_links_to_a_single_pick_and_the_changed_queue(page, home, client):
    client.post("/api/applications/1/prepare")
    with Store(home / "hirejutsu.db") as store:
        job = store.get_job(1)
        job.title = "Senior Backend Engineer"
        store.upsert_jobs([job], datetime.now(timezone.utc))
        store.record_picks(date.today(), [Match(store.get_job(number), 0.8) for number in (1, 2, 3)])
    page.reload()
    stages = page.get_by_role("navigation", name="Application queue")
    expect(stages.locator("a.changed strong")).to_have_text("1")
    expect(stages.locator("a.review")).to_have_count(0)
    expect(page.locator(".pick-title .stage")).to_have_text(["Plan changed", "To prepare", "Manual"])
    page.locator(".pick-title .stage").nth(1).click()
    expect(page.get_by_role("searchbox", name="Search applications")).to_have_value("#2")
    expect(page.locator(".applications h2")).to_have_text("Frontend Engineer")
    page.go_back()
    stages.get_by_role("link", name="Changed").click()
    expect(page.locator(".inbox-tools button[aria-pressed=true]")).to_contain_text("Changed")
    expect(page.locator(".applications h2")).to_have_text("Senior Backend Engineer")
    expect(page.get_by_role("button", name="Prepare again")).to_be_enabled()


def test_today_can_resume_application_review_without_new_picks(page, home, client):
    client.post("/api/applications/1/prepare")
    with Store(home / "hirejutsu.db") as store:
        assert store.claim_application(1, store.application(1)["plan"])
        store.finish_application(1, {"status": "ready_for_review", "reason": "form_filled"})
        store.release_application(1)
    page.set_viewport_size({"width": 320, "height": 720})
    page.reload()
    expect(page.locator(".queue-heading")).to_contain_text("1 from earlier")
    expect(page.locator(".resume-applications a")).to_have_attribute("href", "#/applications?q=%231")
    expect(page.locator(".resume-applications .stage")).to_have_text("Ready for review")
    assert page.locator("main").evaluate("main => main.scrollWidth <= main.clientWidth")
    page.locator(".queue-stages a.review").click()
    expect(page.locator(".applications h2")).to_have_text("Backend Engineer")
    expect(page.get_by_role("button", name="Mark applied")).to_be_enabled()
    with Store(home / "hirejutsu.db") as store:
        assert not store.receipts(1)


def test_workday_asks_after_review_and_only_records_the_confirmed_job(page, home, monkeypatch):
    url = "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Engineer_R1"
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("workday", "acme:R1", "Platform Engineer", "Acme", url)], datetime.now(timezone.utc))
        store.record_picks(date.today(), [Match(store.get_job(4), 0.8)])
    windows = iter([FakePage(), FakePage(steps=["Review"]), FakePage(steps=["Review"])])
    monkeypatch.setattr(forms, "open_window", lambda *args, **kwargs: nullcontext(next(windows)))
    page.set_viewport_size({"width": 320, "height": 720})
    page.get_by_role("link", name="Applications", exact=True).click()
    start = page.get_by_role("button", name="Fill Workday form")
    start.click()
    expect(page.locator(".toast").last).to_contain_text("The window was closed")
    expect(start).to_be_enabled()
    dialog = page.get_by_role("dialog", name="Did you submit on Workday?")
    expect(dialog).to_have_count(0)
    with page.expect_request("**/api/jobs/4/fill") as fill:
        start.click()
    expect(dialog).to_contain_text("Platform Engineer at Acme · #4")
    expect(dialog.get_by_role("checkbox")).to_have_count(0)
    later = dialog.get_by_role("button", name="Continue later")
    expect(later).to_be_focused()
    assert dialog.evaluate("dialog => dialog.scrollWidth <= dialog.clientWidth")
    later.click()
    expect(start).to_be_enabled()
    with Store(home / "hirejutsu.db") as store:
        assert not store.receipts(4)
    start.click()
    with page.expect_request("**/api/jobs/4/status") as sent:
        dialog.get_by_role("button", name="I submitted", exact=True).click()
    revision = fill.value.post_data_json["workday_revision"]
    assert sent.value.post_data_json == {"status": "applied", "workday_revision": revision}
    expect(start).to_have_count(0)
    with Store(home / "hirejutsu.db") as store:
        assert len(store.receipts(4)) == 1
        assert not store.receipts(1)


def test_prepare_one_or_all_and_mark_only_after_review(page, home, monkeypatch):
    closed = Event()

    def review(settings, url, details, resume, letter, handoff):
        handoff({"status": "ready_for_review", "reason": "form_filled", "filled": 4, "questions": []})
        closed.wait(30)

    monkeypatch.setattr(lever_application, "run", review)
    cards = open_inbox(page, home)
    backend = cards.filter(has_text="Backend Engineer")
    expect(cards).to_have_count(3)
    expect(cards.filter(has_text="Data Engineer")).to_contain_text("Unsupported")
    expect(cards.filter(has_text="Data Engineer").get_by_role("button")).to_have_count(0)
    backend.get_by_role("button", name="Prepare", exact=True).click()
    expect(backend).to_contain_text("resume.pdf")
    page.get_by_role("button", name="Prepare today's picks").click()
    expect(cards.filter(has_text="Frontend Engineer")).to_contain_text("resume.pdf")
    try:
        backend.get_by_role("button", name="Fill application").click()
        expect(backend).to_contain_text("Check the form in the browser")
        expect(backend.get_by_role("button")).to_have_count(0)
    finally:
        closed.set()
    expect(backend.get_by_role("button", name="Fill again")).to_be_enabled()
    with Store(home / "hirejutsu.db") as store:
        assert store.get_job(1).status == "new"
    backend.get_by_role("button", name="Mark applied").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("resume.pdf")
    dialog.get_by_role("checkbox").check()
    with page.expect_request("**/api/jobs/1/status") as sent:
        dialog.get_by_role("button", name="Record submission").click()
    expect(backend).to_have_count(0)
    with Store(home / "hirejutsu.db") as store:
        assert store.get_job(1).status == "applied"
        revision = applications.revision(store.application(1)["plan"])
        assert sent.value.post_data_json == {"status": "applied", "confirm_plan": revision}


def test_questions_are_text_and_an_interrupted_fill_can_retry(page, home, client, monkeypatch):
    label = "<b>Describe your work</b> " + "x" * 100

    def incomplete(settings, url, details, resume, letter, handoff):
        questions = [{"label": label, "id": "work", "kind": "text"}]
        handoff({"status": "needs_input", "reason": "required_fields", "filled": 1, "questions": questions,
                 "answer_sources": [{"label": "Expected annual salary in USD", "confirmed_on": "2025-01-01"}]})

    monkeypatch.setattr(lever_application, "run", incomplete)
    client.post("/api/applications/1/prepare")
    with Store(home / "hirejutsu.db") as store:
        assert store.claim_application(1, store.application(1)["plan"])
    page.set_viewport_size({"width": 360, "height": 700})
    backend = open_inbox(page, home).filter(has_text="Backend Engineer")
    backend.get_by_role("button", name="Fill again").click()
    expect(backend.get_by_role("listitem")).to_have_text("Writing · " + label)
    expect(backend.get_by_role("button", name="Fill again")).to_be_enabled()
    expect(backend.get_by_role("button", name="Mark applied")).to_have_count(0)
    backend.get_by_text("Check application details").click()
    expect(backend).to_contain_text("Confirmed 2025-01-01")
    expect(backend).to_contain_text("Expected annual salary in USD")
    assert page.locator("main").evaluate("main => main.scrollWidth <= main.clientWidth")
    page.evaluate("navigator.clipboard.writeText = async text => { window.copied = text; }")
    backend.get_by_role("button", name="Copy questions").click()
    expect(page.locator(".toast").last).to_have_text("Copied")
    assert json.loads(page.evaluate("window.copied")) == {
        "job_id": 1, "title": "Backend Engineer", "company": "Acme",
        "questions": [{"id": "work", "kind": "text", "label": label}],
    }
    submitted = backend.get_by_role("button", name="I submitted this application")
    submitted.click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("checkbox")).not_to_be_checked()
    dialog.get_by_role("button", name="Continue later").click()
    with Store(home / "hirejutsu.db") as store:
        assert store.get_job(1).status == "new"
    submitted.click()
    with page.expect_request("**/api/jobs/1/status") as sent:
        dialog.get_by_role("button", name="Record submission").click()
    assert sent.value.post_data_json == {"status": "applied"}
    expect(backend).to_have_count(0)


def test_inbox_search_and_stage_follow_the_queue_and_survive_back(page, home):
    cards = open_inbox(page, home)
    stages = page.get_by_role("group", name="Application stage")
    prepare = stages.get_by_role("button", name=re.compile("^To prepare"))
    prepare.click()
    expect(cards).to_have_count(2)
    page.keyboard.press("/")
    search = page.get_by_role("searchbox", name="Search applications")
    expect(search).to_be_focused()
    search.fill("BACKend")
    expect(cards).to_have_count(1)
    expect(page.get_by_role("button", name="Prepare today's picks")).to_have_count(0)
    cards.get_by_role("button", name="Prepare", exact=True).click()
    expect(cards).to_have_count(0)
    expect(prepare.locator("span")).to_have_text("0")
    stages.get_by_role("button", name=re.compile("^To fill")).click()
    expect(cards).to_contain_text("resume.pdf")
    cards.get_by_role("link", name="Backend Engineer").click()
    page.get_by_role("link", name="Back", exact=True).click()
    expect(search).to_have_value("BACKend")
    expect(cards).to_have_count(1)
    search.fill("Lever")
    expect(cards).to_have_count(1)
    stages.get_by_role("button", name=re.compile("^Manual")).click()
    page.get_by_role("button", name="Clear filters").click()
    expect(cards).to_have_count(3)
    expect(search).to_have_value("")


def test_page_clamps_after_filter_and_open_details_survive_refresh(page, home, client):
    with Store(home / "hirejutsu.db") as store:
        jobs = [Job("lever", str(i), f"Designer {i}", "Studio", f"https://jobs.lever.co/studio/{i}")
                for i in range(20)]
        store.upsert_jobs(jobs, datetime.now(timezone.utc))
        store.record_picks(date.today(), [Match(store.get_job(n), 0.8) for n in range(1, 24)])
    page.get_by_role("link", name="Applications", exact=True).click()
    page.get_by_role("button", name="Next").first.click()
    expect(page.locator(".job-pager span")).to_have_text(["Page 2 of 2"])
    cards = page.locator(".applications .card")
    expect(cards).to_have_count(3)
    cards.first.locator("summary").click()
    expect(cards.first.locator("details a")).to_have_text("https://jobs.lever.co/studio/17/apply")
    client.post("/api/applications/23/prepare")
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(cards.last).to_contain_text("resume.pdf")
    expect(cards.first.locator("details a")).to_be_visible()
    page.get_by_role("searchbox").fill("#23")
    expect(cards).to_have_count(1)
    expect(cards.first).to_contain_text("Designer 19")
    expect(page.locator(".job-pager")).to_have_count(0)


def test_review_compares_changed_postings_as_text_before_preparing_again(page, home, client):
    client.post("/api/applications/1/prepare")
    with Store(home / "hirejutsu.db") as store:
        job = store.get_job(1)
        job.title = "Senior Backend Engineer"
        job.location = "Pune"
        job.description = "Requirements: <b>Python</b> and Django"
        store.upsert_jobs([job], datetime.now(timezone.utc))
    page.set_viewport_size({"width": 320, "height": 850})
    page.get_by_role("link", name="Applications", exact=True).click()
    changes = page.locator(".posting-change")
    expect(changes.first.locator("dd")).to_have_text(["Backend Engineer", "Senior Backend Engineer"])
    expect(changes.nth(1).locator("dd")).to_have_text(["Not listed", "Pune"])
    expect(changes.last.locator("dd")).to_have_text(["Not listed", job.description])
    expect(changes.locator("b")).to_have_count(0)
    assert page.locator("main").evaluate("main => main.scrollWidth <= main.clientWidth")
    expect(page.get_by_role("button", name="Fill application")).to_have_count(0)
    page.get_by_role("button", name="Prepare again").click()
    expect(changes).to_have_count(0)
    expect(page.get_by_role("button", name="Fill application")).to_be_enabled()


def test_only_hosted_ashby_postings_with_a_job_id_can_be_prepared(page, home):
    posting = "14e40315-7f38-4723-b87b-54b104ccb147"
    job = Job("ashby", posting, "Security Engineer", "Acme", f"https://jobs.ashbyhq.com/acme/{posting}")
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([job], datetime.now(timezone.utc))
        store.record_picks(date.today(), [Match(store.get_job(number), 0.8) for number in (3, 4)])
    page.get_by_role("link", name="Applications", exact=True).click()
    page.get_by_role("searchbox", name="Search applications").fill("ashby")
    cards = page.locator(".applications .card")
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text("Security Engineer")
    cards.get_by_role("button", name="Prepare", exact=True).click()
    expect(cards.get_by_role("button", name="Fill application")).to_be_enabled()


def test_prepare_a_job_outside_today_and_find_the_exact_plan(page, client, home):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("lever", str(i), f"Designer {i}", "Acme", f"https://jobs.lever.co/acme/{i}")
                           for i in range(7)], datetime.now(timezone.utc))
    client.post("/api/applications/10/prepare")
    page.keyboard.press("Control+k")
    page.keyboard.type("backend")
    page.keyboard.press("Enter")
    page.get_by_role("link", name=re.compile("Backend Engineer")).click()
    page.get_by_role("button", name="Prepare application").click()
    expect(page.get_by_role("searchbox", name="Search applications")).to_have_value("#1")
    cards = page.locator(".applications .card")
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text("Backend Engineer")
    expect(cards).to_contain_text("resume.pdf")
    expect(cards.get_by_role("button", name="Fill application")).to_be_enabled()
    page.get_by_role("button", name="Show all applications").click()
    expect(cards).to_have_count(2)
    with Store(home / "hirejutsu.db") as store:
        assert store.get_job(1).status == "new"
        assert store.application(1)["result"]["status"] == "prepared"


def test_only_open_supported_unreviewed_jobs_offer_preparation(page, home, client):
    with Store(home / "hirejutsu.db") as store:
        store.record_listings("lever", {"Acme": {"lever:frontend"}}, datetime.now(timezone.utc))
    assert not client.get("/api/jobs/1")["can_prepare"]
    assert not client.get("/api/jobs/3")["can_prepare"]
    page.goto(page.url.split("#")[0] + "#/jobs/1")
    expect(page.locator(".head")).to_contain_text("Closed")
    expect(page.get_by_role("button", name="Fill application")).to_have_count(0)
    prepare = page.get_by_role("button", name="Prepare application")
    expect(prepare).to_have_count(0)
    page.goto(page.url.split("#")[0] + "#/jobs/2")
    expect(prepare).to_be_enabled()
    page.get_by_label("Status").select_option("applied")
    page.get_by_role("button", name="Set status").click()
    expect(page.locator(".head .badge")).to_have_text("applied")
    expect(prepare).to_have_count(0)


def test_manual_handoff_keeps_the_posting_and_waits_for_confirmation(page, home):
    url = "https://apply.workable.com/acme/j/ABC123/"
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("workable", "ABC123", "Engineer", "Acme", url)], datetime.now(timezone.utc))
        page.goto(page.url.split("#")[0] + "#/jobs/4")
        expect(page.get_by_role("button", name="Open Workable")).to_be_visible()
        expect(page.get_by_role("button", name="Fill application")).to_have_count(0)
        page.get_by_role("button", name="Log submission").click()
        dialog = page.get_by_role("dialog", name="Log an application")
        expect(dialog.get_by_label("Public job URL")).to_have_value(url)
        expect(dialog.get_by_label("Company")).to_have_value("Acme")
        expect(dialog.get_by_label("Job title")).not_to_be_editable()
        dialog.get_by_label("How you applied").select_option("career")
        assert not store.receipts(4)
        dialog.get_by_role("button", name="Save as applied").click()
        expect(page.locator(".head .badge")).to_have_text("applied")
        expect(page.get_by_role("button", name="Log submission")).to_have_count(0)
        [receipt] = store.receipts(4)
        assert receipt["channel"] == "career" and not receipt["confirmed"]


def test_log_an_application_from_inbox_or_jobs_without_submitting_a_form(page, home, client):
    page.set_viewport_size({"width": 320, "height": 620})
    open_inbox(page, home)
    add = page.get_by_role("button", name="Log an application")
    add.click()
    dialog = page.get_by_role("dialog", name="Log an application")
    expect(dialog).to_be_visible()
    assert dialog.evaluate("element => element.scrollWidth <= element.clientWidth")
    dialog.get_by_label("Company").fill("Example")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    assert client.get("/api/jobs?status=applied")["jobs"] == []

    applied = date.today() - timedelta(days=8)
    for screen in ("Applications", "Jobs"):
        if screen == "Jobs":
            page.get_by_role("link", name="Jobs", exact=True).click()
            expect(page.locator("h1")).to_have_text("Jobs")
        add.click()
        dialog.get_by_label("Company").fill("Example")
        dialog.get_by_label("Job title").fill("Systems engineer")
        if screen == "Applications":
            dialog.get_by_label("Applied on").fill(applied.isoformat())
            dialog.get_by_label("How you applied").select_option("email")
            dialog.get_by_label("Public job URL").fill("https://careers.example.org/" + "x" * 2048)
            dialog.get_by_role("button", name="Save as applied").click()
            expect(dialog.get_by_role("alert")).to_contain_text("2048")
            assert client.get("/api/jobs?status=applied")["jobs"] == []
        dialog.get_by_label("Public job URL").fill("https://careers.example.org/42")
        dialog.get_by_label("Note (optional)").fill(screen)
        dialog.get_by_role("button", name="Save as applied").click()
        expect(page.locator("h1")).to_have_text("Systems engineer")
        [job] = client.get("/api/jobs?status=applied")["jobs"]
        assert job["note"] == "Applications"
        with Store(home / "hirejutsu.db") as store:
            [receipt] = store.receipts(job["id"])
            assert receipt["channel"] == "email" and receipt["at"].astimezone().date() == applied
