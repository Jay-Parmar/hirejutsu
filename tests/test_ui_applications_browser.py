"""Applications in the desktop app, with a local stand-in for the job board."""

import json
import re
from datetime import date, datetime, timezone
from threading import Event

from hirejutsu import lever_application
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
    expect(backend).to_have_count(0)
    with Store(home / "hirejutsu.db") as store:
        assert store.get_job(1).status == "applied"


def test_questions_are_text_and_an_interrupted_fill_can_retry(page, home, client, monkeypatch):
    label = "<b>Describe your work</b> " + "x" * 100

    def incomplete(settings, url, details, resume, letter, handoff):
        questions = [{"label": label, "id": "work", "kind": "text"}]
        handoff({"status": "needs_input", "reason": "required_fields", "filled": 1, "questions": questions})

    monkeypatch.setattr(lever_application, "run", incomplete)
    client.post("/api/applications/1/prepare")
    with Store(home / "hirejutsu.db") as store:
        assert store.claim_application(1, store.application(1)["plan"])
    page.set_viewport_size({"width": 360, "height": 700})
    backend = open_inbox(page, home).filter(has_text="Backend Engineer")
    backend.get_by_role("button", name="Fill again").click()
    expect(backend.get_by_role("listitem")).to_have_text(label)
    expect(backend.get_by_role("button", name="Fill again")).to_be_enabled()
    expect(backend.get_by_role("button", name="Mark applied")).to_have_count(0)
    assert page.locator("main").evaluate("main => main.scrollWidth <= main.clientWidth")
    page.evaluate("navigator.clipboard.writeText = async text => { window.copied = text; }")
    backend.get_by_role("button", name="Copy questions").click()
    expect(page.locator(".toast").last).to_have_text("Copied")
    assert json.loads(page.evaluate("window.copied")) == {
        "job_id": 1, "title": "Backend Engineer", "company": "Acme",
        "questions": [{"id": "work", "kind": "text", "label": label}],
    }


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
