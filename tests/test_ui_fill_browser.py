"""The app's fill task in headless Microsoft Edge, on the local copy of a Greenhouse form.

Playwright runs in the thread of the task, not the thread that started it. Skipped without Playwright or Edge.
Nothing but the local page may load.
"""

import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

from hirejutsu import browser
from hirejutsu.applicant import Applicant
from hirejutsu.models import Job
from hirejutsu.ui.api.fill import fill
from hirejutsu.ui.tasks import Tasks

PAGES = Path(__file__).parent / "fixtures" / "forms"
DETAILS = Applicant(first_name="Asha", last_name="Rao", email="asha@example.com", phone="9876543210",
                    phone_code="+91")
CHECK = "Check the form, fill in the rest and submit it, then close the window"
# The window as browser.py opens it, kept before the test changes it.
OPEN = browser.open_window
# Seconds Edge may take to open and the form to be filled, with room for a busy PC.
WAIT = 120


@pytest.fixture
def closing(monkeypatch):
    """Set it to close the window. The window is headless, loads only local files, and is closed by the task's own
    thread, as Playwright works only in the thread that opened it."""
    pytest.importorskip("playwright.sync_api")
    closing = threading.Event()

    @contextmanager
    def open_window(settings, headless=False, form=False):
        with OPEN(settings, headless=True, form=form) as page:
            page.context.route("**/*", lambda route: route.continue_() if route.request.url.startswith("file:")
                               else route.abort())
            wait = page.wait

            def close_then_wait(seconds: float) -> None:
                if closing.is_set():
                    page.tab.close()
                wait(seconds)

            page.wait = close_then_wait
            yield page

    monkeypatch.setattr(browser, "open_window", open_window)
    yield closing
    # A test that fails still lets its window close.
    closing.set()


def said(task, line: str) -> None:
    deadline = time.monotonic() + WAIT
    while line not in task.lines and task.running:
        assert time.monotonic() < deadline, f"The task never said {line!r}: {task.lines}"
        time.sleep(0.05)
    if task.error.startswith(("Cannot open", "Playwright is not installed")):
        pytest.skip(task.error)


def test_a_form_is_filled_from_the_background_until_the_window_closes(tmp_path, closing):
    settings = {"browser": "msedge", "profile_folder": tmp_path / "browser", "max_skills": 10}
    job = Job("greenhouse", "1", "Backend Engineer", "Acme", "https://job-boards.greenhouse.io/acme/jobs/1")
    link = (PAGES / "greenhouse.html").as_uri()
    task = Tasks(tmp_path).start(
        "Fill application", lambda app, task: fill(app, task, job, DETAILS, settings, "greenhouse", link), 1
    )
    said(task, CHECK)
    assert task.running
    assert task.lines[-3] == "Greenhouse form: filled 4 fields: First Name, Last Name, Email, Phone"
    closing.set()
    deadline = time.monotonic() + WAIT
    while task.running:
        assert time.monotonic() < deadline, "The task did not end once the window closed"
        time.sleep(0.05)
    assert (task.error, task.result) == ("", {"summary": "Filled 4 fields on the Greenhouse form."})
