"""The Job screen's tailored resume, prep pack and form in a real browser, on a test data folder.

Skipped without Playwright or Microsoft Edge. Nothing is opened for real: the files, pages and windows the app
would open are kept instead.
"""

import queue
import re
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest
from fakes import FakePage, fixture

from hirejutsu import browser as forms_browser
from hirejutsu.forms import Field, WindowClosed
from hirejutsu.models import Job
from hirejutsu.store import Store
from hirejutsu.ui.api import files, prep, shell, tailor
from uiclient import AppClient

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

# Milliseconds a page may take to show something, with room for a busy PC.
TIMEOUT = 20000
expect.set_options(timeout=TIMEOUT)
LEVER = "https://jobs.lever.co/acme/9a746e68-0858-4190-9144-54b19a2cbf2c"
BANK = """
summaries:
  - Backend engineer who builds payment APIs in Python.
skills:
  Languages: [Go, Python]
work:
  - title: Senior Engineer
    company: Globex
    start: 2021-04
    end:
    bullets:
      - Built payment APIs in Python and Django.
      - Ran the book club.
"""
CHECK = "Check the form, fill in the rest and submit it, then close the window"


class Form(FakePage):
    """Stands in for the window of a one-page form, which stays open until closed is set."""

    def __init__(self, fields=()):
        super().__init__(fields)
        self.closed = threading.Event()

    def wait(self, seconds: float) -> None:
        if self.closed.wait(0.01):
            raise WindowClosed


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
    (tmp_path / "resume.txt").write_text("Backend Engineer, Globex, 2018 - 2024\nPython developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\nemail: asha@example.com\n",
                                             encoding="utf-8")
    (tmp_path / "resume.yaml").write_text(BANK, encoding="utf-8")
    jobs = [
        Job("lever", "9a746e68", "Backend Engineer", "Acme", LEVER, description="Python, Django and Kafka."),
        Job("linkedin", "55", "Data Engineer", "Globex", "https://www.linkedin.com/jobs/view/55"),
        Job("greenhouse", "77", "Platform Engineer", "Initech", "https://boards.greenhouse.io/initech/jobs/77"),
        Job("remoteok", "11", "QA Engineer", "Acme", "https://acme.example/jobs?gh_jid=11"),
        Job("remoteok", "12", "QA Engineer", "Globex", "https://globex.example/jobs?gh_jid=12"),
    ]
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, datetime.now(timezone.utc))
    return tmp_path


@pytest.fixture(autouse=True)
def window(monkeypatch):
    """The window a form is filled in: a fake page, open until the test closes it. No test opens a browser."""
    page = Form([Field(1, ("name",), "Full name", required=True), Field(2, ("email",), "Email", required=True),
                 Field(3, ("cards[a][field0]",), "Why Acme?", "textarea", required=True)])

    @contextmanager
    def open_window(settings, headless=False, form=False):
        yield page

    monkeypatch.setattr(forms_browser, "open_window", open_window)
    monkeypatch.setattr(forms_browser, "playwright", lambda: None)
    return page


@pytest.fixture
def client(home, window):
    with AppClient(home) as client:
        yield client
        # No task may outlive the fake window.
        window.closed.set()
        task, deadline = client.server.tasks.last, time.monotonic() + 15
        while task and task.running and time.monotonic() < deadline:
            time.sleep(0.02)


@pytest.fixture(autouse=True)
def opened(monkeypatch):
    """What the app opened in your own programs, and how. No test opens anything for real."""
    found = queue.Queue()
    monkeypatch.setattr(shell, "open_url", lambda url: found.put(("browser", url)))
    monkeypatch.setattr(files, "open_url", lambda url: found.put(("browser", url)))
    monkeypatch.setattr(files, "open_file", lambda path: found.put(("file", path)))
    monkeypatch.setattr(files, "edit_file", lambda path: found.put(("editor", path)))
    monkeypatch.setattr(tailor, "edit_file", lambda path: found.put(("editor", path)))
    monkeypatch.setattr(prep, "open_url", lambda url: found.put(("browser", url)))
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


def show_job(page, job_id: int) -> None:
    page.goto(page.url.split("#")[0] + f"#/jobs/{job_id}")
    page.wait_for_selector(".screen h1")


def card(page, title: str):
    return page.locator(".card").filter(has=page.get_by_role("heading", name=title, exact=True))


def today() -> str:
    return datetime.now().astimezone().date().isoformat()


def test_tailor_writes_a_resume_and_says_what_it_chose(page, home):
    show_job(page, 1)
    expect(page.locator(".made")).to_be_hidden()
    page.get_by_role("button", name="Tailor resume").click()
    expect(page.locator(".toast span")).to_have_text("Wrote a resume and cover note")
    tailored = card(page, "Resume and cover note")
    assert texts(tailored, "p")[:4] == [
        "Skills matched: Backend Development, Python, Django (3 of the job's 4)",
        "Not on the resume: Apache Kafka",
        "Senior Engineer at Globex: 2 of 2 bullets",
        "About 14 of 52 lines",
    ]
    assert texts(tailored, ".files li") == [
        f"Asha_Rao_Resume_Acme_{today()}.docx", f"Asha_Rao_Resume_Acme_{today()}.md",
        f"Asha_Rao_Cover_Note_Acme_{today()}.txt", f"Asha_Rao_Cover_Note_Acme_{today()}.docx",
    ]
    expect(tailored.locator(".folder span")).to_have_text(f"In {home / 'tailored'}")
    assert len(list((home / "tailored").iterdir())) == 4


def test_a_file_opens_with_a_click_on_its_name_and_so_does_its_folder(page, home, opened):
    show_job(page, 1)
    page.get_by_role("button", name="Tailor resume").click()
    tailored = card(page, "Resume and cover note")
    tailored.get_by_role("button", name=f"Asha_Rao_Resume_Acme_{today()}.docx").click()
    expect(page.locator(".toast span").last).to_have_text(f"Opened Asha_Rao_Resume_Acme_{today()}.docx")
    assert opened.get(timeout=10) == ("file", home / "tailored" / f"Asha_Rao_Resume_Acme_{today()}.docx")
    tailored.get_by_role("button", name=f"Asha_Rao_Cover_Note_Acme_{today()}.txt").click()
    assert opened.get(timeout=10) == ("editor", home / "tailored" / f"Asha_Rao_Cover_Note_Acme_{today()}.txt")
    tailored.get_by_role("button", name="Open folder").click()
    expect(page.locator(".toast span").last).to_have_text("Opened the folder")
    assert opened.get(timeout=10) == ("file", home / "tailored")


def test_what_tailor_wrote_stays_when_the_job_shows_again(page, home):
    show_job(page, 1)
    page.get_by_role("button", name="Tailor resume").click()
    expect(card(page, "Resume and cover note")).to_be_visible()
    page.get_by_label("Note").fill("Sent the tailored resume")
    page.get_by_role("button", name="Add note").click()
    expect(page.locator(".history .note")).to_have_text("Sent the tailored resume")
    expect(card(page, "Resume and cover note").locator(".files li")).to_have_count(4)


def test_tailoring_again_shows_the_new_files(page, home):
    show_job(page, 1)
    page.get_by_role("button", name="Tailor resume").click()
    expect(card(page, "Resume and cover note").locator(".files li").first).to_have_text(
        f"Asha_Rao_Resume_Acme_{today()}.docx")
    page.get_by_role("button", name="Tailor resume").click()
    expect(card(page, "Resume and cover note").locator(".files li").first).to_have_text(
        f"Asha_Rao_Resume_Acme_{today()}_2.docx")
    expect(page.locator(".made .card")).to_have_count(1)


def test_a_bank_with_a_mistake_says_what_it_is(page, home, problems):
    (home / "resume.yaml").write_text("jobs: []\n", encoding="utf-8")
    show_job(page, 1)
    page.get_by_role("button", name="Tailor resume").click()
    expect(page.locator(".toast.error span")).to_contain_text("Unknown section 'jobs' in ")
    expect(page.get_by_role("button", name="Tailor resume")).to_be_enabled()
    expect(page.locator(".made")).to_be_hidden()
    # The browser notes the answer 400 itself.
    problems.clear()


def test_without_a_bank_tailor_offers_to_start_it_from_your_resume(page, home, opened):
    (home / "resume.yaml").unlink()
    (home / "resume.txt").write_text(fixture("resume_sample.txt"), encoding="utf-8")
    show_job(page, 1)
    page.get_by_role("button", name="Tailor resume").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("h2")).to_have_text("Start your bullet bank?")
    expect(dialog.locator("p")).to_have_text(
        f"Tailoring picks from the bullets in {home / 'resume.yaml'}, which is not there yet. "
        "Start it from your resume?")
    dialog.get_by_role("button", name="Start from my resume").click()
    started = card(page, "Resume and cover note")
    expect(started.locator("p").last).to_have_text(
        "Where each line went is a guess, so check the file before you tailor a resume.")
    expect(started.locator("p").first).to_have_text(re.compile(r"^Created .*resume\.yaml from your resume: 4 jobs"))
    started.get_by_role("button", name="Open resume.yaml").click()
    expect(page.locator(".toast span")).to_have_text("Opened resume.yaml in your editor")
    assert opened.get(timeout=10) == ("editor", home / "resume.yaml")
    page.get_by_role("button", name="Tailor resume").click()
    expect(card(page, "Resume and cover note").locator(".files li")).to_have_count(4)


def test_a_bank_you_do_not_start_is_not_written(page, home):
    (home / "resume.yaml").unlink()
    show_job(page, 1)
    page.get_by_role("button", name="Tailor resume").click()
    page.get_by_role("dialog").get_by_role("button", name="Cancel").click()
    expect(page.get_by_role("button", name="Tailor resume")).to_be_enabled()
    expect(page.locator(".made")).to_be_hidden()
    assert not (home / "resume.yaml").exists()


def test_the_prep_pack_opens_in_your_browser_and_shows_in_short(page, home, opened):
    show_job(page, 1)
    page.get_by_role("button", name="Write prep pack").click()
    expect(page.locator(".toast span")).to_have_text("Opened the prep pack in your browser")
    pack = home / "reports" / f"prep-Acme-{today()}.html"
    assert opened.get(timeout=10) == ("browser", pack.as_uri())
    written = card(page, "Prep pack")
    expect(written.locator("p").first).to_have_text(re.compile(r"^Your resume shows \d of the \d skills they ask for$"))
    assert "Years: the job doesn't say, you have 6" in texts(written, "p")
    assert texts(written, ".files li") == [f"prep-Acme-{today()}.md", f"prep-Acme-{today()}.html"]
    written.get_by_role("button", name=pack.name).click()
    assert opened.get(timeout=10) == ("browser", pack.as_uri())


def test_the_prep_pack_shows_under_what_tailor_wrote(page):
    show_job(page, 1)
    page.get_by_role("button", name="Write prep pack").click()
    expect(page.locator(".made .card h2")).to_have_text(["Prep pack"])
    page.get_by_role("button", name="Tailor resume").click()
    expect(page.locator(".made .card h2")).to_have_text(["Resume and cover note", "Prep pack"])


def test_fill_shows_only_for_a_form_hirejutsu_fills(page):
    show_job(page, 1)
    expect(page.get_by_role("button", name="Prepare application")).to_be_visible()
    expect(page.get_by_role("button", name="Fill application")).to_have_count(0)
    show_job(page, 4)
    fill = page.get_by_role("button", name="Fill application")
    expect(fill).to_have_attribute("title", re.compile("Assisted Greenhouse form"))
    show_job(page, 2)
    expect(page.get_by_role("button", name="Tailor resume")).to_be_visible()
    expect(page.get_by_role("button", name="Fill application")).to_have_count(0)


def test_fill_shows_its_steps_here_and_in_the_header_until_you_close_the_window(page, window):
    show_job(page, 4)
    page.get_by_role("button", name="Fill application").click()
    filling = card(page, "Fill application")
    expect(filling.locator(".lines li").last).to_have_text(CHECK)
    assert texts(filling, ".lines li")[-3:-1] == ["Greenhouse form: filled 2 fields: Full name, Email",
                                                  "Left for you: Why Acme? (required)"]
    expect(page.locator("#status")).to_have_text(f"Fill application: {CHECK}")
    expect(page.get_by_role("button", name="Fill application")).to_be_disabled()
    window.closed.set()
    expect(page.locator(".toast span")).to_have_text("Fill application: Filled 2 fields on the Greenhouse form.")
    expect(filling.locator(".summary")).to_have_text("Filled 2 fields on the Greenhouse form.")
    expect(page.get_by_role("button", name="Fill application")).to_be_enabled()


def test_a_fill_for_another_job_shows_in_the_header_and_not_here(page, client, window):
    show_job(page, 5)
    client.post("/api/jobs/4/fill")
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator("#status")).to_have_text(re.compile(r"^Fill application: "))
    expect(page.get_by_role("button", name="Fill application")).to_be_disabled()
    expect(page.locator(".made")).to_be_hidden()
    window.closed.set()
    expect(page.get_by_role("button", name="Fill application")).to_be_enabled()
    expect(page.locator(".made")).to_be_hidden()


def test_the_steps_of_a_fill_show_when_you_come_back_to_the_job(page, window):
    show_job(page, 4)
    page.get_by_role("button", name="Fill application").click()
    expect(card(page, "Fill application").locator(".lines li").last).to_have_text(CHECK)
    show_job(page, 2)
    expect(page.locator(".made")).to_be_hidden()
    show_job(page, 4)
    expect(card(page, "Fill application").locator(".lines li").last).to_have_text(CHECK)


def test_fill_says_what_it_needs_first(page, home, problems):
    (home / "applicant.yaml").unlink()
    show_job(page, 4)
    page.get_by_role("button", name="Fill application").click()
    expect(page.locator(".toast.error span")).to_have_text("Add your details for forms first, in Your details")
    expect(page.get_by_role("button", name="Fill application")).to_be_enabled()
    expect(page.locator(".made")).to_be_hidden()
    # The browser notes the answer 400 itself.
    problems.clear()


def test_in_a_narrow_window_what_tailor_wrote_fits(page):
    page.set_viewport_size({"width": 430, "height": 800})
    show_job(page, 1)
    page.get_by_role("button", name="Tailor resume").click()
    expect(card(page, "Resume and cover note").locator(".files li")).to_have_count(4)
    assert page.evaluate("document.querySelector('main').scrollWidth - document.querySelector('main').clientWidth") == 0
