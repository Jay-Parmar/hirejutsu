"""The Companies screen in a real browser, on a test data folder. Skipped without Playwright or Microsoft Edge.

No site is asked anything: the job boards answer the tasks from a dict, and links open nowhere.
"""

import re
import threading
import time
from datetime import datetime, timezone

import pytest
from fakes import FakeClient, fixture, http_error

from hirejutsu.app import App
from hirejutsu.companies import read_starred
from hirejutsu.models import Job
from hirejutsu.store import Store
from hirejutsu.ui.api import shell
from uiclient import AppClient

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

# Milliseconds a page may take to show something, with room for a busy PC.
TIMEOUT = 20000
expect.set_options(timeout=TIMEOUT)
LEVER = "https://jobs.lever.co/v0/postings"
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
    assert texts(page, ".companies th") == ["Company", "ATS", "Board", ""]
    assert [texts(row, "td")[:3] for row in rows.all()] == [
        ["CRED yours", "Lever", "cred"], ["Stripe yours", "Greenhouse", "stripe"], ["Zoox yours", "Lever", "zoox"],
    ]
    assert texts(page, ".head .sub") == ["3 companies"]
    assert page.locator('#nav a[aria-current="page"]').inner_text() == "Companies"


def test_companies_are_filtered_by_ats_and_searched(page):
    rows = show_companies(page)
    assert texts(page, ".toolbar option") == ["All companies (3)", "Yours (3)", "Greenhouse (1)", "Lever (2)"]
    page.get_by_label("Show", exact=True).select_option("lever")
    expect(rows).to_have_count(2)
    assert page.url.endswith("#/companies?show=lever")
    page.get_by_label("Search", exact=True).fill("CR")
    expect(rows).to_have_count(1)
    assert page.url.endswith("#/companies?show=lever&q=CR")
    expect(page.locator(".head .sub")).to_have_text("1 company")
    page.get_by_label("Show", exact=True).select_option("")
    page.get_by_label("Search", exact=True).fill("strip")
    expect(rows.locator("td").first).to_have_text("Stripe yours")
    page.get_by_label("Search", exact=True).fill("nothing like it")
    expect(page.locator(".empty h2")).to_have_text("No companies match")
    expect(page.locator(".head .sub")).to_have_text("0 companies")


def test_the_address_keeps_the_filter_and_the_search(page):
    page.goto(page.url.split("#")[0] + "#/companies?show=greenhouse&q=str")
    expect(page.locator(".companies tbody tr")).to_have_count(1)
    expect(page.get_by_label("Show", exact=True)).to_have_value("greenhouse")
    expect(page.get_by_label("Search", exact=True)).to_have_value("str")


def test_an_ats_in_the_address_without_companies_shows_them_all(page):
    page.goto(page.url.split("#")[0] + "#/companies?show=oracle&q=z")
    expect(page.locator(".companies tbody tr")).to_have_count(1)
    expect(page.get_by_label("Show", exact=True)).to_have_value("")
    assert page.url.endswith("#/companies?q=z")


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
    page.get_by_label("Show", exact=True).select_option("yours")
    expect(rows).to_have_count(3)


def test_slash_goes_to_the_search_box(page):
    show_companies(page)
    page.keyboard.press("/")
    expect(page.get_by_label("Search", exact=True)).to_be_focused()


def card(page, title: str):
    return page.locator(".card").filter(has=page.get_by_role("heading", name=title, exact=True))


def test_star_a_company_from_its_row_and_take_the_star_off(page, home):
    show_companies(page)
    star = page.get_by_role("button", name="Star Zoox", exact=True)
    expect(star).to_have_attribute("aria-pressed", "false")
    expect(card(page, "Starred").locator(".none")).to_have_text("None yet.")
    star.click()
    expect(page.locator(".toast span")).to_have_text("Zoox is starred.")
    expect(star).to_have_attribute("aria-pressed", "true")
    assert texts(page, ".starred li span") == ["Zoox"]
    assert read_starred(home) == ["Zoox"]
    star.click()
    expect(star).to_have_attribute("aria-pressed", "false")
    expect(card(page, "Starred").locator(".none")).to_have_text("None yet.")
    assert read_starred(home) == []


def test_star_any_company_by_its_name(page, home):
    show_companies(page)
    page.get_by_role("button", name="Star a company").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("h2")).to_have_text("Star a company")
    dialog.get_by_label("Company name").fill("Goldman Sachs")
    dialog.get_by_role("button", name="Star").click()
    expect(page.locator(".starred li span")).to_have_text(["Goldman Sachs"])
    expect(page.locator(".toast span")).to_have_text("Goldman Sachs is starred.")
    # A name in another spelling stars the company in the list it stands for.
    page.get_by_role("button", name="Star a company").click()
    page.get_by_label("Company name").fill("stripe inc")
    page.keyboard.press("Enter")
    expect(page.get_by_role("button", name="Star Stripe", exact=True)).to_have_attribute("aria-pressed", "true")
    assert read_starred(home) == ["Goldman Sachs", "stripe inc"]


def test_take_the_star_off_a_name_in_the_starred_list(page, home):
    (home / "companies.yaml").write_text(OWN + "starred:\n  - Stripe, Inc.\n", encoding="utf-8")
    show_companies(page)
    expect(page.get_by_role("button", name="Star Stripe", exact=True)).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Unstar Stripe, Inc.").click()
    expect(page.locator(".toast span")).to_have_text("Stripe, Inc. is no longer starred.")
    expect(page.get_by_role("button", name="Star Stripe", exact=True)).to_have_attribute("aria-pressed", "false")
    assert read_starred(home) == []


def test_add_a_company_from_its_careers_page_in_the_background(page, home, sites):
    sites.routes[f"{LEVER}/hooli"] = fixture("lever.json")
    rows = show_companies(page)
    page.get_by_label("Careers page or job link").fill("https://jobs.lever.co/hooli")
    page.get_by_label("Name (optional)").fill("Hooli")
    page.get_by_role("button", name="Add", exact=True).click()
    expect(page.locator(".toast span")).to_have_text("Add a company: Added Hooli (lever:hooli) with 3 open jobs.")
    task = page.locator(".task")
    expect(task.locator("h2")).to_have_text("Add a company")
    expect(task.locator(".summary")).to_have_text("Added Hooli (lever:hooli) with 3 open jobs.")
    expect(rows).to_have_count(4)
    expect(page.get_by_label("Careers page or job link")).to_have_value("")
    expect(page.get_by_label("Name (optional)")).to_have_value("")
    assert "hooli: Hooli" in (home / "companies.yaml").read_text(encoding="utf-8")


def test_a_board_that_lists_no_jobs_is_not_added_and_says_why(page):
    rows = show_companies(page)
    page.get_by_label("Careers page or job link").fill("lever:nobody")
    page.keyboard.press("Enter")
    expect(page.locator(".task .failed")).to_have_text(re.compile(r"^lever:nobody is not a live job board: 404"))
    expect(page.locator(".toast.error span")).to_have_text(re.compile(r"^Add a company failed: lever:nobody"))
    expect(page.get_by_label("Careers page or job link")).to_have_value("lever:nobody")
    expect(rows).to_have_count(3)


def test_a_link_that_names_no_board_says_so_at_once(page, problems):
    show_companies(page)
    page.get_by_label("Careers page or job link").fill("https://example.com/careers")
    page.get_by_role("button", name="Add", exact=True).click()
    expect(page.locator(".toast.error span")).to_have_text(re.compile(r"^Cannot tell the job board from"))
    expect(page.locator(".task")).to_have_count(0)
    # The browser notes the answer 400 itself.
    problems.clear()


def test_without_companies_the_list_says_how_to_add_one(page, home):
    (home / "companies.yaml").unlink()
    show_companies(page)
    expect(page.locator(".companies .empty h2")).to_have_text("No companies yet")
    expect(page.locator(".head .sub")).to_have_text("0 companies")


def test_find_the_companies_your_saved_jobs_link_to(page, home, sites):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([
            Job("remoteok", "1", "Engineer", "Hooli", "https://jobs.lever.co/hooli/1"),
            Job("remoteok", "2", "Engineer", "Ghost", "https://x/2", description="See https://jobs.lever.co/ghost"),
        ], datetime.now(timezone.utc))
    sites.routes[f"{LEVER}/hooli"] = fixture("lever.json")
    rows = show_companies(page)
    page.get_by_role("button", name="Find companies in saved jobs").click()
    expect(page.locator(".task .summary")).to_have_text("Added 1 company.")
    found = card(page, "Found in saved jobs").locator("p")
    expect(found).to_have_count(2)
    expect(found.first).to_have_text("Added Hooli (lever:hooli) with 3 open jobs")
    expect(found.last).to_have_text(re.compile(r"^Skipped lever:ghost, not a live board: 404"))
    expect(rows).to_have_count(4)


def test_check_the_pages_shown_and_stop_fetching_the_dead_ones(page, home, sites, opened):
    sites.routes[f"{LEVER}/zoox"] = fixture("lever.json")
    sites.routes[f"{LEVER}/cred"] = http_error(503)
    rows = show_companies(page)
    page.get_by_role("button", name="Check 3 pages").click()
    expect(page.locator(".task .summary")).to_have_text("Checked 3 boards: 1 live, 1 dead, 1 could not be checked.")
    found = card(page, "Not live")
    expect(found.locator("tbody tr")).to_have_count(2)
    assert texts(found, "th") == ["Company", "Board", "State", "Why"]
    assert [texts(row, "td")[:3] for row in found.locator("tbody tr").all()] == [
        ["CRED", "lever:cred", "unknown"], ["Stripe", "greenhouse:stripe", "dead"],
    ]
    found.get_by_role("link", name="greenhouse:stripe").click()
    expect(page.locator(".toast span").last).to_have_text("Opened in your browser")
    assert opened == ["https://job-boards.greenhouse.io/stripe"]
    found.get_by_role("button", name="Stop fetching the dead one").click()
    expect(page.locator(".toast span").last).to_have_text(
        "Removed Stripe (greenhouse:stripe). It is listed under removed in companies.yaml.")
    expect(rows).to_have_count(2)
    expect(found.get_by_role("button")).to_have_count(0)
    assert "removed:\n- greenhouse:stripe" in (home / "companies.yaml").read_text(encoding="utf-8")


def test_check_asks_first_for_many_pages_and_only_checks_the_ones_shown(page, home, sites):
    (home / "config.yaml").write_text("", encoding="utf-8")
    show_companies(page)
    page.get_by_role("button", name="Check 630 pages").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("h2")).to_have_text("Check 630 pages?")
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_have_count(0)
    page.get_by_label("Search", exact=True).fill("nothing like it")
    expect(page.get_by_role("button", name="Check 0 pages")).to_be_disabled()
    page.get_by_label("Search", exact=True).fill("zoox")
    page.get_by_role("button", name="Check 1 page").click()
    expect(page.locator(".task .summary")).to_have_text("Checked 1 board: 0 live, 1 dead, 0 could not be checked.")
    assert sorted(url for _, url, _, _ in sites.calls) == [
        "https://jobs.eu.lever.co/v0/postings/zoox", f"{LEVER}/zoox",
    ]


def test_remove_a_company_you_added(page, home):
    rows = show_companies(page)
    page.get_by_role("button", name="Remove Zoox").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("h2")).to_have_text("Remove Zoox?")
    dialog.get_by_role("button", name="Cancel").click()
    expect(rows).to_have_count(3)
    page.get_by_role("button", name="Remove Zoox").click()
    dialog.get_by_role("button", name="Remove").click()
    expect(page.locator(".toast span")).to_have_text(
        "Removed Zoox (lever:zoox). It is listed under removed in companies.yaml.")
    expect(rows).to_have_count(2)
    assert "zoox" not in texts(page, ".companies td")
    assert "removed:\n- lever:zoox" in (home / "companies.yaml").read_text(encoding="utf-8")


def test_only_the_companies_you_added_can_be_removed_here(page, home):
    (home / "config.yaml").write_text("", encoding="utf-8")
    rows = show_companies(page)
    page.get_by_label("Search", exact=True).fill("1password")
    expect(rows).to_have_count(1)
    assert texts(rows, "button") == ["Star"]
    page.get_by_label("Search", exact=True).fill("zoox")
    expect(rows.locator("button")).to_have_text(["Star", "Remove"])


def test_the_add_button_waits_while_a_task_runs(page, client):
    ready, go = threading.Event(), threading.Event()

    def work(app, task):
        ready.set()
        go.wait(10)
        return {"summary": "Done."}

    show_companies(page)
    client.server.tasks.start("Run now", work)
    ready.wait(10)
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.get_by_role("button", name="Add", exact=True)).to_be_disabled()
    expect(page.get_by_role("button", name="Find companies in saved jobs")).to_be_disabled()
    expect(page.get_by_role("button", name="Check 3 pages")).to_be_disabled()
    # A task of another screen shows there, not here.
    expect(page.locator(".task")).to_have_count(0)
    go.set()
    expect(page.get_by_role("button", name="Add", exact=True)).to_be_enabled()
