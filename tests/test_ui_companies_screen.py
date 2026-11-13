"""The Companies screen in a real browser, on a test data folder. Skipped without Playwright or Microsoft Edge.

No site is asked anything: the job boards answer the tasks from a dict, and links open nowhere.
"""

import time

import pytest
from fakes import FakeClient

from hirejutsu.app import App
from hirejutsu.ui.api import shell
from uiclient import AppClient

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

# Milliseconds a page may take to show something, with room for a busy PC.
TIMEOUT = 20000
expect.set_options(timeout=TIMEOUT)
OWN = """\
lever:
  zoox: Zoox
  cred: CRED
greenhouse:
  stripe: Stripe
"""


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as driver:
        try:
            edge = driver.chromium.launch(channel="msedge", headless=True)
        except sync_api.Error as exc:
            pytest.skip(f"Cannot open Microsoft Edge: {exc}")
        yield edge
        edge.close()


@pytest.fixture(autouse=True)
def sites(monkeypatch):
    """What the job boards answer the tasks, from a dict, so no test reaches a real site."""
    fake = FakeClient()
    monkeypatch.setattr(App, "client", property(lambda app: fake))
    return fake


@pytest.fixture
def home(tmp_path):
    """A data folder whose only companies are three of your own."""
    (tmp_path / "config.yaml").write_text("companies:\n  builtin: false\n", encoding="utf-8")
    (tmp_path / "companies.yaml").write_text(OWN, encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home) as client:
        yield client
        # No task may outlive the fake sites.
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


def show_companies(page):
    page.get_by_role("link", name="Companies", exact=True).click()
    expect(page.locator("h1")).to_have_text("Companies")
    return page.locator(".companies tbody tr")


def test_companies_lists_the_career_pages_hirejutsu_reads(page):
    rows = show_companies(page)
    expect(rows).to_have_count(3)
    assert texts(page, ".companies th") == ["Company", "ATS", "Board"]
    assert [texts(row, "td") for row in rows.all()] == [
        ["CRED yours", "Lever", "cred"], ["Stripe yours", "Greenhouse", "stripe"], ["Zoox yours", "Lever", "zoox"],
    ]
    assert texts(page, ".head .sub") == ["3 companies"]
    assert page.locator('#nav a[aria-current="page"]').inner_text() == "Companies"


def test_companies_are_filtered_by_ats_and_searched(page):
    rows = show_companies(page)
    assert texts(page, ".toolbar option") == ["All companies (3)", "Yours (3)", "Greenhouse (1)", "Lever (2)"]
    page.get_by_label("Show").select_option("lever")
    expect(rows).to_have_count(2)
    assert page.url.endswith("#/companies?show=lever")
    page.get_by_label("Search").fill("CR")
    expect(rows).to_have_count(1)
    assert page.url.endswith("#/companies?show=lever&q=CR")
    expect(page.locator(".head .sub")).to_have_text("1 company")
    page.get_by_label("Show").select_option("")
    page.get_by_label("Search").fill("strip")
    expect(rows.locator("td").first).to_have_text("Stripe yours")
    page.get_by_label("Search").fill("nothing like it")
    expect(page.locator(".empty h2")).to_have_text("No companies match")
    expect(page.locator(".head .sub")).to_have_text("0 companies")


def test_the_address_keeps_the_filter_and_the_search(page):
    page.goto(page.url.split("#")[0] + "#/companies?show=greenhouse&q=str")
    expect(page.locator(".companies tbody tr")).to_have_count(1)
    expect(page.get_by_label("Show")).to_have_value("greenhouse")
    expect(page.get_by_label("Search")).to_have_value("str")


def test_a_board_opens_its_careers_page_in_your_own_browser(page, opened):
    show_companies(page)
    page.get_by_role("link", name="zoox").click()
    expect(page.locator(".toast span")).to_have_text("Opened in your browser")
    assert opened == ["https://jobs.lever.co/zoox"]


def test_built_in_companies_are_listed_with_your_own(page, home):
    (home / "config.yaml").write_text("", encoding="utf-8")
    rows = show_companies(page)
    # CRED and Stripe are built in as well.
    expect(page.locator(".head .sub")).to_have_text("630 companies")
    assert texts(page, ".toolbar option")[:3] == ["All companies (630)", "Yours (3)", "Greenhouse (168)"]
    page.get_by_label("Show").select_option("yours")
    expect(rows).to_have_count(3)


def test_slash_goes_to_the_search_box(page):
    show_companies(page)
    page.keyboard.press("/")
    expect(page.get_by_label("Search")).to_be_focused()
