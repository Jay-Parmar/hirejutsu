"""The Insights screen in a real browser, on a test data folder. Skipped without Playwright or Microsoft Edge."""

import queue
import re
from datetime import datetime, timedelta, timezone

import pytest
from fakes import fixture

from hirejutsu.models import Job
from hirejutsu.skips import skipped_note
from hirejutsu.store import Store
from hirejutsu.ui.api import shell, tailor
from test_application_receipts import JOB, PLAN, review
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


@pytest.fixture(autouse=True)
def edited(monkeypatch):
    """The files the app opened in your editor, which it does on a thread of its own. None opens for real."""
    found = queue.Queue()
    monkeypatch.setattr(tailor, "edit_file", found.put)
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
        ["posting date unknown", "10", "4", "40%"],
    ]
    expect(answers.locator("tbody")).to_have_count(2)
    # A group too small to tell has no bar.
    bars = answers.locator(".share span")
    expect(bars).to_have_count(2)
    assert [bar.evaluate("bar => bar.style.width") for bar in bars.all()] == ["50%", "40%"]


def test_today_links_to_optional_daily_goals(page, home):
    with Store(home / "hirejutsu.db") as store:
        apply(store, "first", "lever", days=0)
    page.get_by_role("link", name="Set daily goals").click()
    goals = card(page, "Daily goals")
    goals.get_by_role("button", name="Set goals").click()
    goals.get_by_label("Picks reviewed").fill("5")
    goals.get_by_label("Applications recorded").fill("2")
    goals.get_by_role("button", name="Save goals").click()
    expect(goals.get_by_role("progressbar", name="Applications recorded")).to_have_attribute("value", "1")
    goals.get_by_role("link", name="Go to Today").click()
    page.get_by_role("link", name="Daily goals · 0/5 reviewed · 1/2 applied").click()
    goals.get_by_role("button", name="Edit goals").click()
    goals.get_by_label("Picks reviewed").fill("")
    goals.get_by_label("Applications recorded").fill("")
    goals.get_by_role("button", name="Save goals").click()
    expect(goals.get_by_role("button", name="Set goals")).to_be_visible()
    expect(goals.get_by_role("progressbar")).to_have_count(0)


def test_what_works_counts_the_applications_of_each_week(applied, page):
    show_insights(page)
    weeks = card(page, "Applications per week")
    expect(weeks.locator("tbody tr")).to_have_count(8)
    counts = [int(cell) for cell in texts(weeks, "td:nth-child(2)")]
    assert sum(counts) == 10 and counts.count(10) == 1
    assert [sum(map(int, texts(weeks, f"td:nth-child({column})"))) for column in (4, 5, 6)] == [2, 1, 1]
    expect(weeks.locator("tr").last).to_contain_text("(so far)")
    widths = [bar.evaluate("bar => bar.style.width") for bar in weeks.locator(".share span").all()]
    assert sorted(widths) == ["0%"] * 7 + ["100%"]
    assert texts(page, ".head .sub") == ["10 applications"]


def test_equal_windows_keep_the_full_resume_history_available(page, home):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([JOB], NOW)
        review(store)
        store.set_status(1, "applied", at=NOW, confirm_plan=PLAN)
        store.set_status(1, "interview", at=NOW)
        for number in range(5):
            apply(store, f"page{number}", "lever", answer="offer" if number < 2 else None, days=32)
    show_insights(page)
    channels = card(page, "Interviews and offers")
    assert texts(channels, "td") == ["on a career page", "5 / 6", "0 (0%)", "2 (40%)", "2 (40%)"]
    versions = card(page, "Resume versions")
    expect(versions).to_contain_text("first 30 days")
    assert texts(versions, ".table:first-of-type td")[:5] == ["one.pdf aaaaaaaa", "0 / 1", "0", "0", "0"]
    versions.get_by_text("All confirmed submissions").click()
    expect(versions.locator("details table")).to_be_visible()
    assert texts(versions, "details td") == ["one.pdf aaaaaaaa", "1", "0", "1", "0"]
    page.set_viewport_size({"width": 390, "height": 844})
    for table in page.locator(".insight-table .table").all():
        assert table.evaluate("el => el.scrollWidth <= el.clientWidth")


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


def test_skill_gaps_link_to_jobs_without_inserting_posting_markup(page, home):
    with Store(home / "hirejutsu.db") as store:
        found = Job("lever", "one", "<b>Engineer</b>", "Acme", "https://x/one",
                    description="Required:\nPython and K8s")
        store.upsert_jobs([found], NOW)
        store.set_status(1, "saved")
    show_insights(page)
    gaps = card(page, "Skill gaps")
    expect(gaps.locator("summary")).to_have_text("Kubernetes")
    gaps.locator("summary").click()
    link = gaps.get_by_role("link", name="<b>Engineer</b> at Acme")
    expect(link).to_have_attribute("href", "#/jobs/1")
    expect(link.locator("b")).to_have_count(0)
    link.click()
    expect(page.locator("h1")).to_have_text("<b>Engineer</b>")


def show_resume(page):
    show_insights(page)
    page.get_by_role("link", name="Your resume").click()
    expect(card(page, "What hirejutsu read")).to_have_count(1)


def test_the_tabs_lead_to_your_resume_and_back(page):
    show_insights(page)
    assert texts(page, ".tabs a") == ["What works", "Your resume", "Automation"]
    assert page.locator('.tabs a[aria-current="page"]').inner_text() == "What works"
    page.get_by_role("link", name="Your resume").click()
    expect(page.locator('.tabs a[aria-current="page"]')).to_have_text("Your resume")
    assert page.url.endswith("#/insights?part=resume")
    assert page.locator('#nav a[aria-current="page"]').inner_text() == "Insights"
    page.go_back()
    expect(card(page, "Applications")).to_have_count(1)
    page.get_by_role("link", name="Automation", exact=True).click()
    expect(card(page, "Model usage")).to_have_count(1)
    expect(card(page, "Form handoffs")).to_contain_text("0 of 0")
    expect(page.get_by_text("No attempts yet", exact=True)).to_be_visible()
    expect(card(page, "Recent picks")).to_contain_text("0 supported")


def test_automation_breaks_down_stops_and_links_to_open_cases(page, home):
    from hirejutsu import usage

    with Store(home / "hirejutsu.db") as store:
        usage.handoff(store, "lever", {"status": "ready_for_review"}, 1)
        usage.handoff(store, "lever", {"status": "needs_input", "reason": "required_fields"}, 1)
    page.goto(page.url.split("#")[0] + "#/insights?part=automation")
    expect(page.locator(".handoff-metrics")).to_contain_text("50%")
    stops = card(page, "Where forms stopped")
    expect(stops).to_contain_text("Review unanswered questions")
    stops.get_by_role("link").click()
    expect(page.get_by_role("heading", name="Applications", exact=True)).to_be_visible()
    assert page.url.endswith("applications?stage=attention")


def test_your_resume_shows_what_hirejutsu_read_from_it(page, home):
    show_resume(page)
    read = card(page, "What hirejutsu read")
    assert texts(read, "dt") == ["Resume", "Skills (6)", "Titles", "Years of experience", "Places"]
    assert texts(read, "dd")[0] == f"{home / 'resume.txt'} ({len(RESUME)} characters)"
    assert texts(read, ".skills li") == ["SQL", "Python", "Tableau", "Excel", "Power BI", "Business Intelligence"]
    assert texts(read, "dd")[2:] == ["Senior Data Analyst", "5", "remote"]
    assert texts(page, ".head .sub") == ["resume.txt"]
    expect(read.get_by_text("Few skills were found")).to_have_count(0)


def test_few_skills_lead_to_settings(page, home):
    (home / "resume.txt").write_text("Python developer", encoding="utf-8")
    show_resume(page)
    read = card(page, "What hirejutsu read")
    assert texts(read, "dd")[1:3] == ["Python", "none found"]
    expect(read.locator(".more").first).to_have_text("Few skills were found. Add yours as Extra skills in Settings.")
    read.get_by_role("link", name="Settings").first.click()
    expect(page.locator("h1")).to_have_text("Settings")


def test_a_resume_that_cannot_be_read_leads_to_the_setup(page, home):
    (home / "resume.txt").unlink()
    show_resume(page)
    read = card(page, "What hirejutsu read")
    problem = f"Resume not found at {home / 'resume.txt'}. Set 'resume' in the config."
    expect(read.locator(".none")).to_have_text(problem)
    expect(read.get_by_role("link", name="setup")).to_have_attribute("href", "#/setup")
    assert loose_text(page.locator(".head .sub")) == []


def test_your_resume_lists_the_other_versions_with_their_skills(page, home):
    (home / "backend.md").write_text("Go and Kubernetes", encoding="utf-8")
    (home / "config.yaml").write_text("resume: resume.txt\nresumes: [backend.md, data.pdf]\n", encoding="utf-8")
    show_resume(page)
    assert texts(card(page, "Other versions"), "li") == [
        "backend.md: 2 skills: Go, Kubernetes",
        f"data.pdf: Resume version not found at {home / 'data.pdf'}. Fix 'resumes' in the config.",
    ]


def test_without_other_versions_it_says_how_to_add_them(page):
    show_resume(page)
    expect(card(page, "Other versions").locator(".none")).to_have_text(
        "None. List them under resumes in config.yaml, like [backend.pdf, data.pdf].")


BANK = """
work:
  - title: Senior Engineer
    company: Globex
    bullets:
      - Built payment APIs in Python and Django.
      - Ran the book club.
"""


def test_without_a_bullet_bank_start_it_from_your_resume(page, home, edited):
    (home / "resume.txt").write_text(fixture("resume_sample.txt"), encoding="utf-8")
    show_resume(page)
    bank = card(page, "Bullet bank")
    expect(bank.locator("p").nth(1)).to_have_text(
        "No resume.yaml yet. Start it from your resume, then check where each line went.")
    bank.get_by_role("button", name="Start from my resume").click()
    expect(page.locator(".toast span")).to_have_text("Started resume.yaml from your resume")
    expect(bank.locator("p").nth(1)).to_have_text(re.compile(r"^Created .*resume\.yaml from your resume: 4 jobs"))
    expect(bank.locator("p").last).to_have_text(
        "Where each line went is a guess, so check the file before you tailor a resume.")
    assert (home / "resume.yaml").exists()
    bank.get_by_role("button", name="Open resume.yaml").click()
    expect(page.locator(".toast span").last).to_have_text("Opened resume.yaml in your editor")
    assert edited.get(timeout=10) == home / "resume.yaml"


def test_your_bullet_bank_says_what_is_in_it(page, home, edited):
    (home / "resume.yaml").write_text(BANK, encoding="utf-8")
    show_resume(page)
    bank = card(page, "Bullet bank")
    assert texts(bank, "p")[1:] == ["1 job, 2 bullets, 0 projects and 0 schools in resume.yaml."]
    bank.get_by_role("button", name="Open resume.yaml").click()
    assert edited.get(timeout=10) == home / "resume.yaml"


def test_a_bank_with_a_mistake_says_what_it_is_and_opens_to_fix_it(page, home):
    (home / "resume.yaml").write_text("jobs: []\n", encoding="utf-8")
    show_resume(page)
    bank = card(page, "Bullet bank")
    expect(bank.locator(".none")).to_have_text(re.compile(r"^Unknown section 'jobs' in "))
    expect(bank.get_by_role("button", name="Open resume.yaml")).to_be_enabled()
