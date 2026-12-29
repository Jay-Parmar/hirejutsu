"""Applications in the desktop app, with a local stand-in for the job board."""

from datetime import date
from threading import Event

from hirejutsu import lever_application
from hirejutsu.models import Match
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
