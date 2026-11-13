"""Background tasks and the Run screen in a real browser, on a test data folder. Skipped without Playwright or Edge."""

import re
import threading
import time
from datetime import datetime, timezone

import pytest

from hirejutsu import sources
from hirejutsu.errors import HirejutsuError
from hirejutsu.models import Job, Match
from hirejutsu.sources import Source
from hirejutsu.ui import api
from hirejutsu.ui.api import shell
from uiclient import AppClient

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

# Milliseconds a page may take to show something, with room for a busy PC.
TIMEOUT = 20000
expect.set_options(timeout=TIMEOUT)
# The app's routes, found before the fake sources leave pkgutil nothing to find.
ROUTES = api.routes()


class Demo(Source):
    name = "demo"

    def fetch(self):
        return [
            Job("demo", str(n), f"Python Engineer {n}", f"Company {n}", f"https://x/{n}", description="python")
            for n in range(3)
        ]


@pytest.fixture(autouse=True)
def registry(monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {"demo": Demo})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])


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
    (tmp_path / "resume.txt").write_text("Python developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\nprofile:\n  skills: [python]\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home, ROUTES) as client:
        yield client
        # No task may outlive the fake sources.
        task, deadline = client.server.tasks.last, time.monotonic() + 15
        while task and task.running and time.monotonic() < deadline:
            time.sleep(0.02)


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


def held(said: str):
    """Work for a task that says a line, then waits until go is set. It gives the work and the events."""
    ready, go = threading.Event(), threading.Event()

    def work(app, task):
        task.say(said)
        ready.set()
        go.wait(10)
        return {"summary": "Added 3 picks."}

    return work, ready, go


def test_the_header_says_how_a_task_goes_while_it_runs(page, client):
    expect(page.locator("#status")).to_have_text("No jobs fetched yet")
    work, ready, go = held("Fetching from 2 sources")
    client.server.tasks.start("Run now", work)
    ready.wait(10)
    # The window looks at the task when it opens and each time you come back to it.
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator("#status")).to_have_text("Run now: Fetching from 2 sources")
    go.set()
    expect(page.locator("#status")).to_have_text("No jobs fetched yet")


def test_once_a_task_ends_a_toast_says_what_it_came_to_and_today_shows_new_picks(page, client):
    expect(page.locator(".empty h2")).to_have_text("No picks for today yet")
    ready, go = threading.Event(), threading.Event()

    def work(app, task):
        task.say("Picking today's best")
        ready.set()
        go.wait(10)
        app.store.upsert_jobs([Job("demo", "1", "Python Engineer", "Acme", "https://x/1")], datetime.now(timezone.utc))
        app.store.record_picks(datetime.now().astimezone().date(), [Match(app.store.get_job(1), 0.7, [])])
        return {"summary": "Added 1 pick."}

    client.server.tasks.start("Run now", work)
    ready.wait(10)
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator("#status")).to_have_text("Run now: Picking today's best")
    go.set()
    expect(page.locator(".toast span")).to_have_text("Run now: Added 1 pick.")
    expect(page.locator(".pick h2")).to_have_text("Python Engineer")


def test_a_toast_says_why_a_task_failed(page, client):
    ready, go = threading.Event(), threading.Event()

    def work(app, task):
        ready.set()
        go.wait(10)
        raise HirejutsuError("Resume not found at resume.txt")

    client.server.tasks.start("Run now", work)
    ready.wait(10)
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator("#status")).to_have_text("Run now: starting")
    go.set()
    expect(page.locator(".toast.error span")).to_have_text("Run now failed: Resume not found at resume.txt")


def show_run(page):
    page.get_by_role("link", name="Run", exact=True).click()
    expect(page.locator("h1")).to_have_text("Run")


def test_run_offers_each_way_to_run(page):
    show_run(page)
    assert texts(page, ".runs button") == ["Run now", "Pick again without fetching", "Check for new jobs"]
    assert page.locator('#nav a[aria-current="page"]').inner_text() == "Run"
    expect(page.locator(".task")).to_have_count(0)


def test_run_now_shows_each_step_as_it_goes(page):
    show_run(page)
    page.get_by_role("button", name="Run now").click()
    task = page.locator(".task")
    expect(task.locator("h2")).to_have_text("Run now")
    expect(task.locator(".sub")).to_have_text(re.compile(r"^Done at \d\d:\d\d$"))
    assert texts(task, ".lines li") == [
        "Fetching from 1 source", "Fetched demo, 1 of 1", "Found 3 jobs, 3 new", "Picking today's best",
        "Writing the reports",
    ]


def test_a_task_goes_on_when_you_leave_the_screen_and_the_buttons_wait_for_it(page, client):
    work, ready, go = held("Fetching from 2 sources")
    show_run(page)
    client.server.tasks.start("Run now", work)
    ready.wait(10)
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.get_by_role("button", name="Run now")).to_be_disabled()
    page.get_by_role("link", name="Today").click()
    expect(page.locator("h1")).to_have_text("Today")
    show_run(page)
    expect(page.locator(".task .sub")).to_have_text(re.compile(r"^Started at \d\d:\d\d$"))
    assert texts(page, ".task .lines li") == ["Fetching from 2 sources"]
    expect(page.get_by_role("button", name="Check for new jobs")).to_be_disabled()
    go.set()
    expect(page.get_by_role("button", name="Run now")).to_be_enabled()


def test_a_task_that_failed_says_why_on_the_screen(page, home):
    (home / "resume.txt").unlink()
    show_run(page)
    page.get_by_role("button", name="Pick again without fetching").click()
    expect(page.locator(".task .sub")).to_have_text(re.compile(r"^Failed at \d\d:\d\d$"))
    expect(page.locator(".task .failed")).to_have_text(re.compile(r"^Resume not found at .*resume\.txt"))
