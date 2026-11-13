"""The Insights screen in a real browser, on a test data folder. Skipped without Playwright or Microsoft Edge."""

from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.models import Job
from hirejutsu.skips import skipped_note
from hirejutsu.store import Store
from hirejutsu.ui.api import shell
from uiclient import AppClient

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

# Milliseconds a page may take to show something, with room for a busy PC.
TIMEOUT = 20000
expect.set_options(timeout=TIMEOUT)
NOW = datetime.now(timezone.utc)
RESUME = "Senior Data Analyst, Acme, 2015 - 2020\nSQL, Python, Tableau, Excel and Power BI\n"


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as driver:
        try:
            edge = driver.chromium.launch(channel="msedge", headless=True)
        except sync_api.Error as exc:
            pytest.skip(f"Cannot open Microsoft Edge: {exc}")
        yield edge
        edge.close()


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text(RESUME, encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home) as client:
        yield client


@pytest.fixture(autouse=True)
def opened(monkeypatch):
    """The links the app opened in your own browser. No test opens one for real."""
    found = []
    monkeypatch.setattr(shell, "open_url", found.append)
    return found


@pytest.fixture
def problems():
    """Errors of the page and its console. A test that expects some empties the list."""
    return []


@pytest.fixture
def page(browser, client, problems):
    """The app, opened the way its window opens it. Nothing but the app itself may load."""
    context = browser.new_context()
    context.set_default_timeout(TIMEOUT)
    app = f"http://127.0.0.1:{client.server.port}/"
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(app) else route.abort())
    page = context.new_page()
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda message: problems.append(message.text) if message.type == "error" else None)
    page.goto(client.server.start_url)
    yield page
    context.close()
    assert problems == []


def texts(page, selector: str) -> list[str]:
    return [text.strip() for text in page.locator(selector).all_inner_texts()]


def loose_text(locator) -> list[str]:
    """Text right in an element, outside the elements in it, like a 0 left by an empty list."""
    return locator.evaluate("(element) => [...element.childNodes].filter((node) => node.nodeType === Node.TEXT_NODE)"
                            ".map((node) => node.textContent)")


def card(page, title: str):
    return page.locator(".card").filter(has=page.get_by_role("heading", name=title, exact=True))


def show_insights(page):
    page.get_by_role("link", name="Insights", exact=True).click()
    expect(page.locator("h1")).to_have_text("Insights")


def apply(store, name, source, answer=None, days=10):
    """Save a job and apply to it days ago. An answer comes two days later."""
    store.upsert_jobs([Job(source, name, f"Engineer {name}", name, f"https://x/{name}")], NOW - timedelta(days=days))
    job_id = max(job.id for job in store.find_jobs())
    store.set_status(job_id, "applied", at=NOW - timedelta(days=days))
    if answer:
        store.set_status(job_id, answer, at=NOW - timedelta(days=days - 2))


@pytest.fixture
def applied(home):
    """Six applications on career pages, three of them answered, and four on job boards, one of them answered."""
    with Store(home / "hirejutsu.db") as store:
        for number, answer in enumerate(["interview", "offer", "rejected", None, None, None]):
            apply(store, f"page{number}", "greenhouse", answer)
        for number, answer in enumerate(["interview", None, None, None]):
            apply(store, f"board{number}", "remoteok", answer)


def test_what_works_before_any_application(page):
    show_insights(page)
    assert page.locator('#nav a[aria-current="page"]').inner_text() == "Insights"
    expect(card(page, "Applications").locator(".none")).to_have_text(
        "No applications yet. Mark the jobs you apply to on Today or on their own screen.")
    assert texts(page, ".head .sub") == ["0 applications"]
    assert texts(card(page, "Applications"), "p")[1:] == ["Picks shown: 0"]
    assert texts(card(page, "Jobs by status"), "td:first-child") == [
        "new", "saved", "applied", "interview", "offer", "rejected", "skipped",
    ]
    expect(card(page, "What gets answers")).to_have_count(0)
    expect(card(page, "Skip reasons")).to_have_count(0)
    assert loose_text(page.locator(".columns")) == []
    assert loose_text(card(page, "Applications")) == []


def test_what_works_shows_the_response_rate_and_what_gets_answers(applied, page):
    show_insights(page)
    applications = card(page, "Applications")
    expect(applications.locator(".total")).to_have_text("30% response rate")
    assert texts(applications, "p")[1:3] == ["3 of 10 applications got an interview or offer", "Picks shown: 0"]
    answers = card(page, "What gets answers")
    assert texts(answers, "th") == ["Applied", "Jobs", "Answers", "Rate"]
    assert [texts(row, "td") for row in answers.locator("tbody tr").all()] == [
        ["on a career page", "6", "3", "50%"],
        ["on a job board", "4", "1", "too few to tell"],
        ["within a day of posting", "10", "4", "40%"],
    ]
    expect(answers.locator("tbody")).to_have_count(2)
    # A group too small to tell has no bar.
    bars = answers.locator(".share span")
    expect(bars).to_have_count(2)
    assert [bar.evaluate("bar => bar.style.width") for bar in bars.all()] == ["50%", "40%"]


def test_what_works_counts_the_applications_of_each_week(applied, page):
    show_insights(page)
    weeks = card(page, "Applications per week")
    expect(weeks.locator("tbody tr")).to_have_count(8)
    counts = [int(cell) for cell in texts(weeks, "td:nth-child(2)")]
    assert sum(counts) == 10 and counts.count(10) == 1
    widths = [bar.evaluate("bar => bar.style.width") for bar in weeks.locator(".share span").all()]
    assert sorted(widths) == ["0%"] * 7 + ["100%"]
    assert texts(page, ".head .sub") == ["10 applications"]


def test_skip_reasons_come_with_a_setting_to_try(page, home):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("lever", str(number), "Lead", "Acme", f"https://x/{number}") for number in "abc"], NOW)
        for job in store.find_jobs():
            store.set_status(job.id, "skipped")
            store.add_note(job.id, skipped_note("too senior"))
    show_insights(page)
    skips = card(page, "Skip reasons")
    assert texts(skips, "th") == ["Reason", "Skips", "Setting to try"]
    assert texts(skips, "tbody td") == ["too senior", "3", "try ranking.max_years_over: 2"]
    skips.get_by_role("link", name="Settings").click()
    expect(page.locator("h1")).to_have_text("Settings")
