"""Background tasks and the Run screen in a real browser, on a test data folder. Skipped without Playwright or Edge."""

import re
import threading
import time
from datetime import datetime, timezone

import pytest

from hirejutsu import http, sources
from hirejutsu.errors import HirejutsuError
from hirejutsu.models import Job, Match
from hirejutsu.sources import Source
from hirejutsu.ui import api
from hirejutsu.ui.api import shell
from hirejutsu.ui.api.run import outcome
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
        return outcome("Added 3 picks.")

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


def test_a_line_moves_above_the_status_while_a_task_runs(page, client):
    expect(page.locator("body")).not_to_have_class("busy")
    work, ready, go = held("Fetching from 2 sources")
    client.server.tasks.start("Run now", work)
    ready.wait(10)
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator("body")).to_have_class("busy")
    go.set()
    expect(page.locator("body")).not_to_have_class("busy")


def test_in_a_narrow_window_a_long_step_is_cut_short_in_the_header(page, client):
    page.set_viewport_size({"width": 430, "height": 800})
    work, ready, go = held("Fetched Workable career pages and the boards of 40 more companies, 13 of 14")
    client.server.tasks.start("Run now", work)
    ready.wait(10)
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator("#status")).to_have_text(re.compile(r"^Run now: Fetched Workable"))
    assert page.evaluate("document.documentElement.scrollWidth") <= 430
    box = page.locator("#status").bounding_box()
    assert box["x"] + box["width"] <= 430
    go.set()


def test_quit_says_when_a_task_would_stop_with_the_app(page, client):
    work, ready, go = held("Fetching from 2 sources")
    client.server.tasks.start("Run now", work)
    ready.wait(10)
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator("#status")).to_have_text("Run now: Fetching from 2 sources")
    page.get_by_role("button", name="Quit").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("p")).to_have_text("Run now is still running. Quitting stops it before it ends.")
    dialog.get_by_role("button", name="Cancel").click()
    go.set()
    expect(page.locator("#status")).to_have_text("No jobs fetched yet")
    page.get_by_role("button", name="Quit").click()
    expect(dialog.locator("p")).to_have_text("The app stops until you open it again.")
    dialog.get_by_role("button", name="Cancel").click()
    assert client.thread.is_alive()


def test_once_a_task_ends_a_toast_says_what_it_came_to_and_today_shows_new_picks(page, client):
    expect(page.locator(".empty h2")).to_have_text("No picks for today yet")
    ready, go = threading.Event(), threading.Event()

    def work(app, task):
        task.say("Picking today's best")
        ready.set()
        go.wait(10)
        app.store.upsert_jobs([Job("demo", "1", "Python Engineer", "Acme", "https://x/1")], datetime.now(timezone.utc))
        app.store.record_picks(datetime.now().astimezone().date(), [Match(app.store.get_job(1), 0.7, [])])
        return outcome("Added 1 pick.")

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


def test_today_without_picks_leads_to_run(page):
    expect(page.locator(".empty h2")).to_have_text("No picks for today yet")
    page.get_by_role("link", name="go to Run").click()
    expect(page.locator("h1")).to_have_text("Run")
    expect(page.get_by_role("button", name="Run now")).to_be_enabled()


def test_run_offers_each_way_to_run(page):
    show_run(page)
    assert texts(page, ".runs button") == ["Run now", "Pick again without fetching", "Check for new jobs"]
    assert page.locator('#nav a[aria-current="page"]').inner_text() == "Run"
    expect(page.locator(".task")).to_have_count(0)
    # With no notify channel on, there is nothing to send new picks to.
    expect(page.locator(".runs input")).to_have_count(0)


@pytest.fixture
def posts(home, monkeypatch):
    """Discord turned on, and what the HTTP client would post to it, kept instead of sent."""
    sent = []

    def keep(self, url, json=None, data=None, headers=None):
        sent.append(json["content"])
        return ""

    monkeypatch.setattr(http.Client, "post", keep)
    monkeypatch.setenv("HIREJUTSU_DISCORD_WEBHOOK", "https://discord.com/api/webhooks/1/abc")
    with (home / "config.yaml").open("a", encoding="utf-8") as config:
        config.write("notify:\n  discord:\n    enabled: true\n")
    return sent


def test_new_picks_go_to_the_notify_channels_that_are_on(posts, page):
    show_run(page)
    expect(page.get_by_label("Send new picks to Discord")).to_be_checked()
    page.get_by_role("button", name="Run now").click()
    expect(card(page, "Saved and sent").locator("p").last).to_have_text("Sent to Discord.")
    assert len(posts) == 1


def test_new_picks_go_nowhere_when_you_say_so(posts, page):
    show_run(page)
    page.get_by_label("Send new picks to Discord").uncheck()
    page.get_by_role("button", name="Run now").click()
    expect(page.locator(".task .summary")).to_have_text("Added 3 picks.")
    assert posts == []


def test_run_now_shows_each_step_as_it_goes(page):
    show_run(page)
    page.get_by_role("button", name="Run now").click()
    task = page.locator(".task")
    expect(task.locator("h2")).to_have_text("Run now")
    expect(task.locator(".sub")).to_have_text(re.compile(r"^Done at \d\d:\d\d$"))
    # Once the run is done, its steps fold away under what it came to.
    expect(task.locator(".lines")).to_be_hidden()
    task.get_by_text("Steps").click()
    expect(task.locator(".lines")).to_be_visible()
    assert texts(task, ".lines li") == [
        "Fetching from 1 source", "Fetched demo, 1 of 1", "Found 3 jobs, 3 new", "Picking today's best",
        "Writing the reports",
    ]


def test_the_steps_you_opened_stay_open_when_you_come_back_to_the_window(page):
    show_run(page)
    page.get_by_role("button", name="Pick again without fetching").click()
    expect(page.locator(".task .sub")).to_have_text(re.compile(r"^Done at"))
    page.locator(".task").get_by_text("Steps").click()
    expect(page.locator(".task .lines")).to_be_visible()
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    # The window looks at the task again, which has not changed.
    page.wait_for_timeout(500)
    expect(page.locator(".task .lines")).to_be_visible()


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


def card(page, title: str):
    return page.locator(".card").filter(has=page.get_by_role("heading", name=title, exact=True))


def test_a_run_shows_its_new_picks_with_a_link_to_today(page):
    show_run(page)
    page.get_by_role("button", name="Run now").click()
    expect(page.locator(".task .summary")).to_have_text("Added 3 picks.")
    picks = card(page, "New picks")
    assert texts(picks, "th") == ["#", "Job", "Company", "Location", "Score"]
    assert texts(picks, "td:first-child") == ["1", "2", "3"]
    picks.get_by_role("link", name="See them on Today").click()
    expect(page.locator(".pick")).to_have_count(3)


class Broken(Source):
    name = "broken"

    def fetch(self):
        raise RuntimeError("the board is down")


def test_a_run_shows_how_each_source_did(page, monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {"demo": Demo, "broken": Broken})
    show_run(page)
    page.get_by_role("button", name="Run now").click()
    rows = card(page, "Sources").locator("tbody tr")
    expect(rows).to_have_count(2)
    assert texts(page, ".card th")[5:] == ["Source", "Found", "New", "Seconds", "Note"]
    assert [texts(row, "td")[:3] + texts(row, "td")[4:] for row in rows.all()] == [
        ["broken", "0", "0", "RuntimeError: the board is down"],
        ["demo", "3", "3", ""],
    ]


def test_in_a_narrow_window_the_sources_keep_their_columns_and_scroll_sideways(page, monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {"demo": Demo, "broken": Broken})
    page.set_viewport_size({"width": 430, "height": 800})
    show_run(page)
    page.get_by_role("button", name="Run now").click()
    found = card(page, "Sources")
    expect(found.locator("tbody tr")).to_have_count(2)
    frame = found.locator(".table").bounding_box()
    assert frame["width"] <= 430 and found.locator("table").bounding_box()["width"] > frame["width"]


def test_a_run_says_what_it_saved(page, home):
    show_run(page)
    page.get_by_role("button", name="Run now").click()
    saved = card(page, "Saved and sent")
    expect(saved.locator("p").first).to_have_text(re.compile(r"^Saved .*reports.\d{4}-\d\d-\d\d\.md$"))


def test_starting_a_task_while_another_runs_says_so_and_shows_that_one(page, client, problems):
    work, ready, go = held("Fetching from 2 sources")
    show_run(page)
    client.server.tasks.start("Check for new jobs", work)
    ready.wait(10)
    # The window has not looked at the task yet, so its buttons are still on.
    page.get_by_role("button", name="Run now").click()
    expect(page.locator(".toast.error span")).to_have_text("Check for new jobs is still running. Wait for it to finish.")
    expect(page.locator(".task h2")).to_have_text("Check for new jobs")
    expect(page.get_by_role("button", name="Run now")).to_be_disabled()
    go.set()
    expect(page.get_by_role("button", name="Run now")).to_be_enabled()
    # The browser notes the answer 409 itself.
    problems.clear()


def test_run_shows_what_a_task_of_another_screen_came_to(page, client):
    client.server.tasks.start("Find recruiters", lambda app, task: {"summary": "Found who to write to for 1 of 3."})
    show_run(page)
    expect(page.locator(".task h2")).to_have_text("Find recruiters")
    expect(page.locator(".task .summary")).to_have_text("Found who to write to for 1 of 3.")
    expect(page.locator(".outcome .card")).to_have_count(0)


def test_a_task_that_failed_says_why_on_the_screen(page, home):
    (home / "resume.txt").unlink()
    show_run(page)
    page.get_by_role("button", name="Pick again without fetching").click()
    expect(page.locator(".task .sub")).to_have_text(re.compile(r"^Failed at \d\d:\d\d$"))
    expect(page.locator(".task .failed")).to_have_text(re.compile(r"^Resume not found at .*resume\.txt"))
