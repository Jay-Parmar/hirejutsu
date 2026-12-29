"""Fill from the Job screen: the job's application form in a browser window of its own, filled in the background.

No test opens a browser: each window is a fake page, open until the test closes it.
"""

import sys
import threading
import time
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from docx import Document
from fakes import FakePage

from hirejutsu import browser, tailor
from hirejutsu.applicant import load_applicant
from hirejutsu.bank import Bank
from hirejutsu.config import load_config
from hirejutsu.errors import HirejutsuError
from hirejutsu.forms import Field, WindowClosed
from hirejutsu.models import Job
from hirejutsu.store import Store
from uiclient import AppClient

DETAILS = "first_name: Asha\nlast_name: Rao\nemail: asha@example.com\nphone: 9876543210\n"
LEVER = "https://jobs.lever.co/acme/9a746e68-0858-4190-9144-54b19a2cbf2c"
WORKDAY = "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Platform-Engineer_R1"
CHECK = "Check the form, fill in the rest and submit it, then close the window"
# What tells whether Playwright is installed, kept before the tests fake it.
PLAYWRIGHT = browser.playwright


class Form(FakePage):
    """Stands in for the window of a one-page form, which stays open until closed is set."""

    def __init__(self, fields=()):
        super().__init__(fields)
        self.closed = threading.Event()

    def wait(self, seconds: float) -> None:
        if self.closed.wait(0.01):
            raise WindowClosed


def lever() -> Form:
    """A Lever form with a name, an email and a question."""
    return Form([
        Field(1, ("name",), "Full name", required=True),
        Field(2, ("email",), "Email", required=True),
        Field(3, ("cards[a][field0]",), "Why Acme?", "textarea", required=True),
    ])


class Windows:
    """Stands in for the browser: a window opens on page, and how each one was opened is kept."""

    def __init__(self):
        self.page = lever()
        self.opened = []

    @contextmanager
    def open_window(self, settings, headless=False, form=False):
        self.opened.append((settings, form))
        yield self.page

    def close(self) -> None:
        if isinstance(self.page, Form):
            self.page.closed.set()


@pytest.fixture
def windows(monkeypatch):
    found = Windows()
    monkeypatch.setattr(browser, "open_window", found.open_window)
    monkeypatch.setattr(browser, "playwright", lambda: None)
    return found


@pytest.fixture
def home(tmp_path):
    (tmp_path / "applicant.yaml").write_text(DETAILS, encoding="utf-8")
    jobs = [
        Job("lever", LEVER.rsplit("/", 1)[1], "Platform Engineer", "Acme", LEVER, description="Kubernetes, Terraform"),
        Job("workday", "acme:R1", "Platform Engineer", "Acme", WORKDAY),
        Job("linkedin", "55", "Data Engineer", "Globex", "https://www.linkedin.com/jobs/view/55"),
    ]
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, datetime.now(timezone.utc))
    return tmp_path


@pytest.fixture
def client(home, windows):
    with AppClient(home) as client:
        yield client
        # No task may outlive the fake browser.
        windows.close()
        finish(client)


def finish(client) -> dict:
    """The last task as the app sees it, once it has finished."""
    deadline = time.monotonic() + 10
    while True:
        task = client.get("/api/task")["task"]
        if not task or not task["running"]:
            return task
        assert time.monotonic() < deadline, f"{task['name']} did not finish: {task['lines']}"
        time.sleep(0.02)


def said(client, line: str) -> dict:
    """The task, once it has said line."""
    deadline = time.monotonic() + 10
    while True:
        task = client.get("/api/task")["task"]
        if line in task["lines"]:
            return task
        assert time.monotonic() < deadline, f"{task['name']} never said {line!r}: {task['lines']}"
        time.sleep(0.02)


def filled(client, windows) -> dict:
    """What a fill came to once the form is filled and you closed the window."""
    said(client, CHECK)
    windows.close()
    task = finish(client)
    assert task["error"] == ""
    return task


def test_fill_opens_the_jobs_form_in_a_window_of_its_own_and_fills_it(client, windows, home):
    started = client.post("/api/jobs/1/fill")["task"]
    assert (started["name"], started["job"], started["running"]) == ("Fill application", 1, True)
    task = filled(client, windows)
    assert task["lines"] == [
        f"Resume not found at {home / 'resume.pdf'}. Set 'resume' in the config. The resume upload is left for you.",
        f"Opening {LEVER}/apply in Microsoft Edge",
        "Waiting for the Lever form. Click Apply if the page asks you to.",
        "Lever form: filled 2 fields: Full name, Email",
        "Left for you: Why Acme? (required)",
        CHECK,
    ]
    assert task["result"] == {"summary": "Filled 2 fields on the Lever form."}
    assert (windows.page.url, windows.page.value(1), windows.page.value(2)) == (
        f"{LEVER}/apply", "Asha Rao", "asha@example.com")
    assert (windows.opened[0][0]["profile_folder"], windows.opened[0][1]) == (home.resolve() / "browser", True)


def test_the_task_runs_until_you_close_the_window(client, windows):
    client.post("/api/jobs/1/fill")
    said(client, CHECK)
    time.sleep(0.2)
    assert client.get("/api/task")["task"]["running"]
    windows.close()
    assert not finish(client)["running"]


def test_closing_the_window_before_the_form_shows(client, windows):
    windows.page = Form()
    windows.page.closed.set()
    client.post("/api/jobs/1/fill")
    task = finish(client)
    assert task["lines"][-1] == "Waiting for the Lever form. Click Apply if the page asks you to."
    assert task["result"] == {"summary": "The window was closed before the form was filled."}


def write_docx(path: Path, text: str) -> None:
    document = Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    document.save(path)


def tailor_files(home, job_id):
    config = load_config(home)
    with Store(config.db_path) as store:
        job = store.get_job(job_id)
    resume = tailor.resume_for(job, Bank(), load_applicant(config), 52)
    return tailor.save(resume, tailor.cover_note(resume, 5), config, date(2026, 11, 12))


def test_what_tailor_wrote_for_the_posting_is_uploaded(client, windows, home):
    tailor_files(home, 1)
    tailor_files(home, 2)
    windows.page = Form([Field(1, ("resume",), "Resume/CV", "file"),
                         Field(2, ("cover_letter",), "Cover Letter", "file")])
    client.post("/api/jobs/1/fill")
    task = filled(client, windows)
    assert task["lines"][:2] == ["Resume: Asha_Rao_Resume_Acme_2026-11-12.docx, tailored for Acme",
                                 "Cover letter: Asha_Rao_Cover_Note_Acme_2026-11-12.docx, tailored for Acme"]
    assert (Path(windows.page.value(1)).name, Path(windows.page.value(2)).name) == (
        "Asha_Rao_Resume_Acme_2026-11-12.docx", "Asha_Rao_Cover_Note_Acme_2026-11-12.docx")


def test_updated_details_require_new_documents_before_a_browser_opens(client, windows, home):
    tailor_files(home, 1)
    client.post("/api/applications/1/prepare")
    (home / "applicant.yaml").write_text(DETAILS.replace("asha@", "updated@"), encoding="utf-8")
    response = client.send("POST", "/api/applications/1/prepare", {})
    assert response.status == 400 and "tailor your resume again" in response.json["error"]
    client.post("/api/jobs/1/fill")
    assert "Tailor the documents" in finish(client)["error"]
    assert windows.opened == []
    tailor_files(home, 1)
    assert client.post("/api/applications/1/prepare") == {}


def test_the_version_of_your_resume_that_fits_the_job_best_is_uploaded(client, windows, home):
    write_docx(home / "resume.docx", "Asha Rao\nBackend Engineer\nPython, Django")
    write_docx(home / "platform.docx", "Asha Rao\nPlatform Engineer\nPython, Kubernetes, Terraform")
    (home / "config.yaml").write_text("resume: resume.docx\nresumes: [platform.docx]\n", encoding="utf-8")
    windows.page = Form([Field(1, ("resume",), "Resume/CV", "file")])
    client.post("/api/jobs/1/fill")
    task = filled(client, windows)
    assert task["lines"][0] == "Resume: platform.docx, the version that fits Platform Engineer at Acme best"
    assert Path(windows.page.value(1)).name == "platform.docx"


def test_a_resume_forms_cannot_read_is_left_for_you(client, windows, home):
    (home / "resume.txt").write_text("Asha Rao\nBackend Engineer\nPython\n", encoding="utf-8")
    (home / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    client.post("/api/jobs/1/fill")
    task = filled(client, windows)
    assert task["lines"][0] == "Forms take a PDF or DOCX resume, so resume.txt is left for you to upload"


def test_a_workday_job_is_filled_step_by_step(client, windows, home):
    fields = [Field(1, ("legalName--firstName",), "Given Name(s)", required=True)]
    windows.page = FakePage(fields, steps=["current step 2 of 3 My Information", "current step 3 of 3 Review"])
    client.post("/api/jobs/2/fill")
    task = finish(client)
    assert task["lines"][1:] == [
        f"Opening {WORKDAY} in Microsoft Edge",
        "Click Apply and sign in yourself. hirejutsu fills each step when it shows.",
        "My Information: filled 1 field: Given Name(s)",
        "Check the page, then click Save and Continue yourself",
        "Filled 1 field on 1 step. Check the Review step and submit it, then close the window",
    ]
    assert task["result"] == {"summary": "Filled 1 field on 1 step."}
    assert (windows.page.url, windows.page.value(1), windows.opened[0][1]) == (WORKDAY, "Asha", False)


def test_workday_leaves_the_cover_letter_for_you(client, windows, home):
    tailor_files(home, 2)
    windows.page = FakePage(steps=["current step 3 of 3 Review"])
    client.post("/api/jobs/2/fill")
    assert finish(client)["lines"][2] == (
        "hirejutsu uploads no cover letter on Workday, so Asha_Rao_Cover_Note_Acme_2026-11-12.docx is left for you")


def test_a_window_that_does_not_open_says_why(client, windows, monkeypatch):
    @contextmanager
    def broken(settings, headless=False, form=False):
        raise HirejutsuError("Cannot open Microsoft Edge: not installed")
        yield

    monkeypatch.setattr(browser, "open_window", broken)
    client.post("/api/jobs/1/fill")
    assert finish(client)["error"] == "Cannot open Microsoft Edge: not installed"


def refused(client, path: str) -> tuple[int, dict]:
    response = client.send("POST", path, {})
    return response.status, response.json


def test_a_job_on_another_site_is_refused_with_its_link(client, windows):
    assert refused(client, "/api/jobs/3/fill") == (
        400, {"error": "https://www.linkedin.com/jobs/view/55 is not a job on Greenhouse, Lever, Ashby or Workday"})
    assert refused(client, "/api/jobs/99/fill") == (404, {"error": "No job with id 99"})
    assert (client.get("/api/task"), windows.opened) == ({"task": None}, [])


def test_only_a_web_link_opens_in_the_window(client, windows, home):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("remoteok", "56", "Engineer", "Initech", "file:///C:/careers.html?gh_jid=56")],
                          datetime.now(timezone.utc))
    assert refused(client, "/api/jobs/4/fill") == (
        400, {"error": "file:///C:/careers.html?gh_jid=56 is not a job on Greenhouse, Lever, Ashby or Workday"})
    assert (client.get("/api/task"), windows.opened) == ({"task": None}, [])


def test_fill_needs_your_details(client, windows, home):
    (home / "applicant.yaml").unlink()
    assert refused(client, "/api/jobs/1/fill") == (400, {"error": "Add your details for forms first, in Your details"})
    assert (client.get("/api/task"), windows.opened) == ({"task": None}, [])


def test_without_playwright_you_are_told_how_to_get_it(client, windows, monkeypatch):
    monkeypatch.setattr(browser, "playwright", PLAYWRIGHT)
    monkeypatch.setitem(sys.modules, "playwright", None)
    error = 'Playwright is not installed. Run: pip install -e ".[workday]"'
    assert refused(client, "/api/jobs/1/fill") == (400, {"error": error})
    assert (client.get("/api/task"), windows.opened) == ({"task": None}, [])


def test_one_window_at_a_time(client, windows):
    client.post("/api/jobs/1/fill")
    said(client, CHECK)
    error = "Fill application is still running. Wait for it to finish."
    assert refused(client, "/api/jobs/1/fill") == (409, {"error": error})
    windows.close()
    finish(client)


def test_filling_is_a_change_from_the_app(client, windows):
    assert client.send("GET", "/api/jobs/1/fill").status == 405
    assert client.send("POST", "/api/jobs/1/fill", {}, X_Hirejutsu_Token=None).status == 403
    assert (client.get("/api/task"), windows.opened) == ({"task": None}, [])
