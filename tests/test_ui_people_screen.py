"""The People screen in a real browser, on a test data folder. Skipped without Playwright or Microsoft Edge."""

from datetime import datetime, timezone

import pytest
from fakes import fixture

from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from hirejutsu.ui.api import shell
from uiclient import AppClient

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

# Milliseconds a page may take to show something, with room for a busy PC.
TIMEOUT = 20000
expect.set_options(timeout=TIMEOUT)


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
    """Picks at Razorpay and Microsoft, where you have a connection each, and at Initech, where you know nobody."""
    (tmp_path / "resume.txt").write_text("Backend Engineer, Acme, 2018 - 2024\nPython developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\n", encoding="utf-8")
    (tmp_path / "Connections.csv").write_text(fixture("linkedin_connections.csv"), encoding="utf-8")
    jobs = [
        Job("greenhouse", "1", "Backend Engineer", "Razorpay", "https://razorpay.com/jobs/1"),
        Job("lever", "2", "Software Engineer", "Microsoft", "https://jobs.lever.co/microsoft/2"),
        Job("lever", "3", "Platform Engineer", "Initech", "https://jobs.lever.co/initech/3"),
    ]
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, datetime.now(timezone.utc))
        store.record_picks(datetime.now().astimezone().date(),
                           [Match(job, 0.5, ["Skills: Python (1 of 3)"]) for job in store.find_jobs()])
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


@pytest.fixture
def problems():
    """Errors of the page and its console. A test that expects some empties the list."""
    return []


@pytest.fixture
def page(browser, client, problems):
    """The app, opened the way its window opens it, on the People screen. Nothing but the app may load."""
    context = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
    context.set_default_timeout(TIMEOUT)
    app = f"http://127.0.0.1:{client.server.port}/"
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(app) else route.abort())
    page = context.new_page()
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda message: problems.append(message.text) if message.type == "error" else None)
    page.goto(client.server.start_url)
    page.get_by_role("link", name="People").click()
    expect(page.locator("h1")).to_have_text("People")
    yield page
    context.close()
    assert problems == []


def texts(page, selector: str) -> list[str]:
    return [text.strip() for text in page.locator(selector).all_inner_texts()]


def person(page, name: str):
    return page.locator(".person").filter(has=page.get_by_role("heading", name=name))


def copied(page, button) -> str:
    """What a click on the button put on the clipboard, once a toast says it was copied."""
    page.evaluate("document.getElementById('toasts').replaceChildren()")
    button.click()
    expect(page.locator(".toast span")).to_have_text("Copied")
    # The clipboard of Windows gives line breaks back as CRLF.
    return page.evaluate("navigator.clipboard.readText()").replace("\r\n", "\n")


def test_people_shows_who_you_know_at_each_pick(page):
    expect(page.locator(".card h2")).to_have_text(["#1 Backend Engineer at Razorpay",
                                                   "#2 Software Engineer at Microsoft"])
    day = datetime.now().astimezone()
    assert texts(page, ".head .sub span") == [f"{day:%A}, {day.day} {day:%B}", "2 people to ask"]
    assert page.locator('#nav a[aria-current="page"]').inner_text() == "People"
    assert texts(page, ".person h3") == ["Priya Sharma, SDE 2", "Rahul Verma, Software Engineer, Azure"]
    assert texts(page, ".person .how") == ["LinkedIn connection", "LinkedIn connection"]
    expect(page.locator(".nobody")).to_have_text("You know nobody at #3 Initech.")
    expect(page.get_by_role("link", name="Backend Engineer")).to_have_attribute("href", "#/jobs/1")


def test_each_message_is_copied_with_a_click_and_so_is_an_address(page):
    priya = person(page, "Priya Sharma")
    message = copied(page, priya.get_by_role("button", name="Copy message"))
    assert message.startswith("Hi Priya,\n\nI hope you are doing well.\nI would like to apply for the Backend Engineer "
                              "role at Razorpay (https://razorpay.com/jobs/1).\n")
    assert message.endswith("\n\nThanks,\nAsha Rao")
    # Someone without an email address gets the message alone, to send on LinkedIn.
    expect(priya.locator(".draft dl")).to_have_count(0)
    rahul = person(page, "Rahul Verma")
    assert texts(rahul, ".draft dd") == ["rahul.verma@example.com",
                                         "Referral for the Software Engineer role at Microsoft"]
    assert copied(page, rahul.get_by_role("button", name="Copy rahul.verma@example.com")) == "rahul.verma@example.com"


def test_a_name_opens_their_profile_in_your_own_browser(page, opened):
    person(page, "Priya Sharma").get_by_role("link", name="Priya Sharma").click()
    expect(page.locator(".toast span")).to_have_text("Opened in your browser")
    assert opened == ["https://www.linkedin.com/in/priya-sharma-1a2b3c"]


def notes(home, job_id: int) -> list[str]:
    with Store(home / "hirejutsu.db") as store:
        return [note for _, _, note in store.history(job_id) if note]


def test_asked_notes_it_and_they_are_not_drafted_again(page, home):
    person(page, "Priya Sharma").get_by_role("button", name="Asked").click()
    expect(page.locator(".toast span")).to_have_text("Noted that you asked Priya Sharma for a referral")
    expect(page.locator(".card .asked")).to_have_text("Asked already: Priya Sharma")
    expect(person(page, "Priya Sharma")).to_have_count(0)
    expect(page.locator(".head .sub span").last).to_have_text("1 person to ask")
    assert notes(home, 1) == ["Asked Priya Sharma for a referral"]


def test_without_connections_it_says_how_to_get_them(page, home):
    (home / "Connections.csv").unlink()
    page.reload()
    found = page.locator(".card").filter(has=page.get_by_role("heading", name="No LinkedIn connections yet"))
    expect(found.locator("p")).to_have_text(
        "On LinkedIn open Settings > Data privacy > Get a copy of your data and ask for Connections. When the email "
        f"comes, download the archive and copy Connections.csv from it to {home / 'Connections.csv'}.")
    expect(page.locator(".nobody")).to_have_text("You know nobody at #1 Razorpay, #2 Microsoft and #3 Initech.")


def test_the_alumni_search_says_why_it_cannot_run(page, home, monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    (home / "config.yaml").write_text("resume: resume.txt\nreferrals:\n  search: tavily\n", encoding="utf-8")
    page.reload()
    expect(page.locator(".intro")).to_have_text(
        "referrals.search is tavily, but TAVILY_API_KEY is not set, so there is no search for alumni.")


def test_a_day_without_picks_leads_to_run(page, home):
    with Store(home / "hirejutsu.db") as store, store.conn:
        store.conn.execute("DELETE FROM picks")
    page.reload()
    expect(page.locator(".empty h2")).to_have_text("No picks for today yet")
    page.get_by_role("link", name="go to Run").click()
    expect(page.locator("h1")).to_have_text("Run")


def test_follow_ups_lead_to_the_messages_on_people(page):
    page.get_by_role("link", name="Follow-ups").click()
    page.get_by_role("link", name="See the messages on People").click()
    expect(page.locator("h1")).to_have_text("People")
    expect(page.locator(".person")).to_have_count(2)


def test_in_a_narrow_window_nothing_goes_past_its_edge(page):
    page.set_viewport_size({"width": 430, "height": 800})
    expect(page.locator(".person")).to_have_count(2)
    assert page.locator("main").evaluate("element => element.scrollWidth <= element.clientWidth")
