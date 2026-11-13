"""The Schedule screen in a real browser, with a stand-in for Task Scheduler. Skipped without Playwright or Edge."""

import subprocess
from pathlib import Path

import pytest

from hirejutsu import schedule
from uiclient import AppClient

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

# Milliseconds a page may take to show something, with room for a busy PC.
TIMEOUT = 20000
expect.set_options(timeout=TIMEOUT)
# What schtasks says about a task that has not run yet.
LISTING = """\
Next Run Time:                        14-11-2026 09:00:00
Last Run Time:                        30-11-1999 00:00:00
Last Result:                          267011
"""


class Scheduler:
    """Task Scheduler as hirejutsu sees it: the tasks it was given, by name. It runs nothing."""

    def __init__(self):
        self.tasks: dict[str, str] = {}

    def __call__(self, args, input=None, **kwargs):
        name = args[args.index("/TN") + 1]
        if args[1] == "/Create":
            self.tasks[name] = Path(args[args.index("/XML") + 1]).read_text(encoding="utf-16")
        elif name not in self.tasks:
            return subprocess.CompletedProcess(args, 1, "", "ERROR: The system cannot find the file specified.\n")
        elif args[1] == "/Delete":
            del self.tasks[name]
        return subprocess.CompletedProcess(args, 0, LISTING if args[1] == "/Query" else "", "")


@pytest.fixture(autouse=True)
def scheduler(monkeypatch):
    """A Windows PC whose Task Scheduler is the stand-in above."""
    fake = Scheduler()
    monkeypatch.setattr(schedule.subprocess, "run", fake)
    monkeypatch.setattr(schedule, "WINDOWS", True)
    monkeypatch.setenv("USERDOMAIN", "PC")
    monkeypatch.setenv("USERNAME", "jay")
    return fake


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
def client(tmp_path):
    with AppClient(tmp_path) as client:
        yield client


@pytest.fixture
def problems():
    """Errors of the page and its console. A test that expects some empties the list."""
    return []


@pytest.fixture
def page(browser, client, problems):
    """The app, opened the way its window opens it, on the Schedule screen. Nothing but the app may load."""
    context = browser.new_context()
    context.set_default_timeout(TIMEOUT)
    app = f"http://127.0.0.1:{client.server.port}/"
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(app) else route.abort())
    page = context.new_page()
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda message: problems.append(message.text) if message.type == "error" else None)
    page.goto(client.server.start_url)
    page.get_by_role("link", name="Schedule").click()
    expect(page.locator("h1")).to_have_text("Schedule")
    yield page
    context.close()
    assert problems == []


def card(page, title: str):
    return page.locator(".card").filter(has=page.get_by_role("heading", name=title, exact=True))


def test_schedule_says_when_nothing_is_scheduled(page):
    for title in ("Daily run", "Watch"):
        expect(card(page, title).locator(".none")).to_have_text("Not scheduled.")
        expect(card(page, title).get_by_role("button", name="Remove")).to_be_disabled()
    assert page.locator('#nav a[aria-current="page"]').inner_text() == "Schedule"


def test_the_daily_run_is_scheduled_from_its_card(page, scheduler):
    daily = card(page, "Daily run")
    daily.get_by_label("Time").fill("07:30")
    daily.get_by_label("Weekdays only").check()
    daily.get_by_role("button", name="Schedule").click()
    expect(page.locator(".toast span")).to_have_text("hirejutsu will run every weekday at 07:30.")
    expect(daily.locator("dd")).to_have_text(["14-11-2026 09:00:00", "never"])
    expect(daily.get_by_label("Time")).to_have_value("07:30")
    task = scheduler.tasks["hirejutsu"]
    assert "T07:30:00</StartBoundary>" in task and "<Friday />" in task and "<WakeToRun>false</WakeToRun>" in task


def test_the_daily_run_can_wake_the_pc(page, scheduler):
    daily = card(page, "Daily run")
    daily.get_by_label("Wake the PC to run").check()
    daily.get_by_role("button", name="Schedule").click()
    expect(page.locator(".toast span")).to_have_text("hirejutsu will run every day at 09:00.")
    assert "<WakeToRun>true</WakeToRun>" in scheduler.tasks["hirejutsu"]


def test_a_preview_shows_what_would_be_added_until_a_field_changes(page, scheduler):
    watch = card(page, "Watch")
    watch.get_by_label("Every").fill("2")
    watch.get_by_role("button", name="Preview").click()
    expect(watch.locator(".preview")).to_contain_text("<Interval>PT2H</Interval>")
    watch.get_by_label("From").fill("07:00")
    expect(watch.locator(".preview")).to_be_hidden()
    assert scheduler.tasks == {}


def test_the_watch_is_removed_once_you_are_sure(page, scheduler):
    watch = card(page, "Watch")
    watch.get_by_role("button", name="Schedule").click()
    expect(watch.locator("dt")).to_have_text(["Next run", "Last run"])
    watch.get_by_role("button", name="Remove").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("h2")).to_have_text("Remove the watch?")
    dialog.get_by_role("button", name="Cancel").click()
    assert "hirejutsu-watch" in scheduler.tasks
    watch.get_by_role("button", name="Remove").click()
    dialog.get_by_role("button", name="Remove").click()
    expect(page.locator(".toast span").last).to_have_text("Removed the watch.")
    expect(watch.locator(".none")).to_have_text("Not scheduled.")
    assert scheduler.tasks == {}


def test_settings_that_are_no_good_say_why(page, scheduler, problems):
    watch = card(page, "Watch")
    watch.get_by_label("From").fill("21:00")
    watch.get_by_label("To").fill("08:00")
    watch.get_by_role("button", name="Schedule").click()
    expect(page.locator(".toast.error span")).to_have_text("To has to be later than from")
    assert scheduler.tasks == {}
    # The browser notes the answer 400 itself.
    problems.clear()


def test_the_end_of_the_newest_log_shows(page, client):
    logs = client.server.home / "logs"
    logs.mkdir()
    (logs / "run-2026-11-13.log").write_text("--- 2026-11-13 09:00:04 ---\nSaved reports\n", encoding="utf-8")
    page.reload()
    log = card(page, "Newest log")
    expect(log.locator("p")).to_have_text("run-2026-11-13.log")
    expect(log.locator("pre")).to_have_text("--- 2026-11-13 09:00:04 ---\nSaved reports")
