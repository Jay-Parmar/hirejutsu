"""The Health screen in a real browser, on a test data folder. Skipped without Playwright or Microsoft Edge."""

from datetime import datetime, timezone

import pytest

from hirejutsu import http, schedule, sources
from hirejutsu.models import Job
from hirejutsu.sources import Source
from hirejutsu.store import Store
from hirejutsu.ui import api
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
        return [Job("demo", "1", "Python Engineer", "Acme", "https://x/1", description="python")]


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    """One source, and a PC with nothing scheduled, whose real scheduler no test asks."""
    monkeypatch.setattr(sources, "SOURCES", {"demo": Demo})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])
    monkeypatch.setattr(schedule, "status", lambda: None)
    monkeypatch.setattr(schedule, "watch_status", lambda: None)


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
    (tmp_path / "resume.txt").write_text("Backend Engineer\nPython, Django, PostgreSQL, Docker, AWS", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home, ROUTES) as client:
        yield client


@pytest.fixture
def problems():
    """Errors of the page and its console. A test that expects some empties the list."""
    return []


@pytest.fixture
def page(browser, client, problems):
    """The app, opened the way its window opens it, on the Health screen. Nothing but the app may load."""
    context = browser.new_context()
    context.set_default_timeout(TIMEOUT)
    app = f"http://127.0.0.1:{client.server.port}/"
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(app) else route.abort())
    page = context.new_page()
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda message: problems.append(message.text) if message.type == "error" else None)
    page.goto(client.server.start_url)
    page.get_by_role("link", name="Health").click()
    expect(page.locator("h1")).to_have_text("Health")
    yield page
    context.close()
    assert problems == []


def row(page, part: str):
    """The line of the check of a part, like schedule."""
    return page.locator(".health li").filter(has=page.locator("strong", has_text=part))


def test_health_lists_every_check_with_its_status(page):
    expect(page.locator(".health li")).to_have_count(13)
    expect(row(page, "python").locator(".badge")).to_have_text("ok")
    expect(row(page, "sources").locator("p")).to_have_text("1 on: demo")
    expect(row(page, "schedule").locator(".badge")).to_have_text("warn")
    assert page.locator('#nav a[aria-current="page"]').inner_text() == "Health"


def test_a_check_another_screen_fixes_links_there(page):
    row(page, "schedule").get_by_role("link", name="Go to Schedule").click()
    expect(page.locator("h1")).to_have_text("Schedule")
    page.go_back()
    row(page, "last fetch").get_by_role("link", name="Go to Run").click()
    expect(page.locator("h1")).to_have_text("Run")
    page.go_back()
    row(page, "applicant").get_by_role("link", name="Go to Your details").click()
    expect(page.locator("h1")).to_have_text("Your details")
    page.go_back()
    row(page, "referrals").get_by_role("link", name="Go to People").click()
    expect(page.locator("h1")).to_have_text("People")
    page.go_back()
    row(page, "tailor").get_by_role("link", name="Go to Your resume").click()
    expect(page.locator("h1")).to_have_text("Insights")
    assert page.url.endswith("#/insights?part=resume")
    page.go_back()
    expect(row(page, "python").locator("a")).to_have_count(0)


def test_check_again_shows_what_changed(page, home):
    expect(row(page, "last fetch").locator(".badge")).to_have_text("warn")
    with Store(home / "hirejutsu.db") as store:
        store.log_fetch("demo", datetime.now(timezone.utc), 1.0, 1, 1)
    page.get_by_role("button", name="Check again").click()
    expect(row(page, "last fetch").locator(".badge")).to_have_text("ok")
    expect(row(page, "last fetch").locator("a")).to_have_count(0)


def test_retry_only_appears_for_a_failed_source(page, home):
    with Store(home / "hirejutsu.db") as store:
        store.log_fetch("demo", datetime.now(timezone.utc), 1.0, 0, 0, "offline")
    page.get_by_role("button", name="Check again").click()
    history = card(page, "Source history")
    expect(history.locator(".badge")).to_have_text("failed")
    retry = page.get_by_role("button", name="Retry failed sources")
    retry.click()
    expect(history.locator(".badge")).to_have_text("ok")
    expect(retry).to_have_count(0)
    expect(row(page, "last fetch").locator(".badge")).to_have_text("ok")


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


def card(page, title: str):
    return page.locator(".card").filter(has=page.get_by_role("heading", name=title, exact=True))


def test_a_test_message_goes_to_the_notify_channels(posts, page):
    page.get_by_role("button", name="Send a test message").click()
    expect(card(page, "Notifications").locator("p").last).to_have_text("Sent to Discord.")
    assert posts == ["hirejutsu: test message\n\nIf you can read this, hirejutsu can reach you here."]


def test_a_test_message_says_how_to_turn_a_channel_on(page, problems):
    page.get_by_role("button", name="Send a test message").click()
    expect(page.locator(".toast.error span")).to_have_text(
        "Nothing sent. Turn on a channel under notify in config.yaml with enabled: true."
    )
    expect(page.get_by_role("button", name="Send a test message")).to_be_enabled()
    # The browser notes the answer 400 itself.
    problems.clear()


def test_the_head_counts_the_checks_that_failed_and_the_warnings(page, client, home):
    warned = sum(check["status"] == "warn" for check in client.get("/api/health")["checks"])
    expect(page.locator(".head .sub")).to_have_text(f"{warned} warnings")
    with (home / "config.yaml").open("a", encoding="utf-8") as config:
        config.write("sources:\n  demo: false\n")
    page.get_by_role("button", name="Check again").click()
    expect(row(page, "sources").locator(".badge")).to_have_text("fail")
    expect(page.locator(".head .sub")).to_have_text(f"1 failed, {warned} warnings")
