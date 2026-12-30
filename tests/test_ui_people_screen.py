"""The People screen in a real browser, on a test data folder. Skipped without Playwright or Microsoft Edge."""

import re
import threading
import time
from datetime import datetime, timezone

import pytest
from fakes import FakeClient, fixture

from hirejutsu import outreach
from hirejutsu.app import App
from hirejutsu.applicant import Applicant
from hirejutsu.config import Config
from hirejutsu.contacts import Contact
from hirejutsu.models import Job, Match, Profile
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
        Job("greenhouse", "1", "Backend Engineer", "Razorpay", "https://razorpay.com/jobs/1",
            description="Write to jobs@razorpay.com"),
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
        # No task may outlive the fakes.
        task, deadline = client.server.tasks.last, time.monotonic() + 15
        while task and task.running and time.monotonic() < deadline:
            time.sleep(0.02)


@pytest.fixture(autouse=True)
def web(monkeypatch):
    """The sites the app would read, answered by a fake, so no test reaches the internet."""
    fake = FakeClient()
    monkeypatch.setattr(App, "client", property(lambda app: fake))
    return fake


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


def card(page, title: str):
    return page.locator(".card").filter(has=page.get_by_role("heading", name=title, exact=True))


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


def test_linkedin_review_on_mobile_only_marks_a_confirmed_send(page, home, opened):
    page.set_viewport_size({"width": 360, "height": 730})
    tab = page.get_by_role("button", name="LinkedIn drafts")
    tab.click()
    expect(page.get_by_role("heading", name="No LinkedIn drafts yet")).to_be_visible()
    config = Config({}, home)
    now = datetime.now(timezone.utc)
    link = "https://linkedin.com/jobs/view/987"
    recipient = "careers@acme.com"
    with Store(config.db_path) as store:
        store.upsert_jobs([Job("linkedin", "987", "Engineer", "Acme", link,
                               description="Apply to " + recipient)], now)
        match = Match(store.get_job(4), 0.8)
    resume = home / "Backend Engineer.pdf"
    resume.write_bytes(b"%PDF-1.7 synthetic")
    message = outreach.draft(match, [Contact(recipient, "job post", "stated")], [], Profile(), Applicant(),
                             outreach.load_settings(config))
    outreach.save_linkedin_drafts([message], config, now, resume)
    tab.click()
    summary = page.locator(".linkedin-review summary")
    expect(summary).to_contain_text("Backend Engineer.pdf")
    search = page.get_by_role("searchbox", name="Filter drafts")
    search.fill("somebody else")
    expect(page.get_by_role("heading", name="No matching drafts")).to_be_visible()
    search.fill("acme")
    summary.click()
    expect(page.get_by_role("link", name="Job post")).to_have_attribute("href", link)
    expect(page.locator(".linkedin-review pre")).to_contain_text("I've attached my resume")
    plain = copied(page, page.get_by_role("button", name="Copy email", exact=True))
    assert outreach.REFERRAL in plain and "I've attached my resume" not in plain
    assert page.locator("main").evaluate("main => main.scrollWidth === main.clientWidth")
    mark = page.get_by_role("button", name="Mark as sent")
    mark.click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text(recipient)
    dialog.get_by_role("button", name="Cancel").click()
    assert notes(home, 4) == []
    mark.click()
    dialog.get_by_role("button", name="Record send").click()
    expect(page.locator(".head .sub")).to_contain_text("0 to review")
    page.get_by_role("checkbox", name="Unsent only").uncheck()
    expect(summary).to_contain_text("Sent")
    expect(page.get_by_role("button", name="Mark as sent")).to_have_count(0)
    expect(page.get_by_role("button", name="Copy email", exact=True)).to_have_count(0)
    assert notes(home, 4) == ["Emailed " + recipient]
    assert opened == []


def test_asked_notes_it_and_they_are_not_drafted_again(page, home):
    person(page, "Priya Sharma").get_by_role("button", name="Asked").click()
    expect(page.locator(".toast span")).to_have_text("Noted that you asked Priya Sharma for a referral")
    expect(page.locator(".card .asked")).to_have_text("Asked already: Priya Sharma")
    expect(person(page, "Priya Sharma")).to_have_count(0)
    expect(page.locator(".head .sub span").last).to_have_text("1 person to ask")
    assert notes(home, 1) == ["Asked Priya Sharma for a referral"]


def test_without_connections_it_says_how_to_get_them(page, home):
    page.set_viewport_size({"width": 360, "height": 720})
    (home / "Connections.csv").unlink()
    page.reload()
    found = page.locator(".card").filter(has=page.get_by_role("heading", name="No LinkedIn connections yet"))
    expect(found.locator("p")).to_have_text(
        "On LinkedIn open Settings > Data privacy > Get a copy of your data and ask for Connections. When the email "
        f"comes, download the archive and copy Connections.csv from it to {home / 'Connections.csv'}.")
    expect(page.locator(".nobody")).to_have_text("You know nobody at #1 Razorpay, #2 Microsoft and #3 Initech.")
    assert page.locator("main").evaluate("main => main.scrollWidth === main.clientWidth")


def test_the_alumni_search_says_why_it_cannot_run(page, home, monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    (home / "config.yaml").write_text("resume: resume.txt\nreferrals:\n  search: tavily\n", encoding="utf-8")
    page.reload()
    expect(page.locator(".intro")).to_have_text(
        "referrals.search is tavily, but TAVILY_API_KEY is not set, so there is no search for alumni.")


def test_search_for_alumni_finds_people_from_your_school_in_the_background(page, home, web, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    (home / "config.yaml").write_text("resume: resume.txt\nreferrals:\n  search: tavily\n", encoding="utf-8")
    with (home / "applicant.yaml").open("a", encoding="utf-8") as file:
        file.write("education:\n  - {school: Rungta College of Engineering and Technology}\n")
    web.routes["https://api.tavily.com/search"] = fixture("tavily_alumni.json")
    page.reload()
    expect(page.locator(".looker p")).to_have_text(
        "Looks for people who went to your school or worked where you did, at up to 5 of the companies. Each takes "
        "a Tavily search.")
    page.get_by_role("button", name="Search for alumni").click()
    expect(page.locator(".toast span")).to_have_text("Search for alumni: Found 1 person at the 3 companies searched.")
    rohan = person(page, "Rohan Mehta")
    expect(rohan.locator("h3")).to_have_text("Rohan Mehta, Software Engineer")
    expect(rohan.locator(".how")).to_have_text("Went to Rungta College of Engineering and Technology too")
    assert rohan.locator(".draft pre").inner_text().startswith(
        "Hi Rohan,\n\nLike you, I went to Rungta College of Engineering and Technology.\n")
    expect(page.locator(".looker p")).to_have_text(re.compile(r"Tavily search\. Last done at \d\d:\d\d\.$"))


def test_people_skips_closed_picks_and_shows_contact_history(page, home):
    now = datetime.now(timezone.utc)
    with Store(home / "hirejutsu.db") as store:
        store.record_listings("greenhouse", {"Razorpay": set()}, now)
        store.record_listings("lever", {"Microsoft": set(), "Initech": set()}, now)
    page.reload()
    expect(page.locator(".empty h2")).to_have_text("No open picks")
    with Store(home / "hirejutsu.db") as store:
        store.add_note(1, "Asked Priya Sharma for a referral")
        store.add_note(1, "Emailed jobs@razorpay.com")
    page.reload()
    expect(page.locator(".card .badge")).to_have_text("Closed")
    expect(page.locator(".asked")).to_have_text("Asked already: Priya Sharma")
    expect(page.locator(".person, .looker, .nobody")).to_have_count(0)
    page.get_by_role("button", name="Recruiter emails").click()
    expect(card(page, "Emailed already")).to_contain_text("jobs@razorpay.com")
    expect(page.locator(".card .badge")).to_have_text("Closed")
    expect(page.locator(".looker")).to_have_count(0)


def test_a_day_without_picks_leads_to_run(page, home):
    with Store(home / "hirejutsu.db") as store, store.conn:
        store.conn.execute("DELETE FROM picks")
    page.reload()
    expect(page.locator(".empty h2")).to_have_text("No picks for today yet")
    page.get_by_role("link", name="go to Run").click()
    expect(page.locator("h1")).to_have_text("Run")


def test_follow_ups_lead_to_the_messages_on_people(page):
    page.get_by_role("link", name="Follow-ups", exact=True).click()
    page.get_by_role("link", name="See the messages on People").click()
    expect(page.locator("h1")).to_have_text("People")
    expect(page.locator(".person")).to_have_count(2)


def show_recruiters(page):
    page.get_by_role("button", name="Recruiter emails").click()
    expect(page.get_by_role("button", name="Recruiter emails")).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".card h3").first).to_have_text("Who to write to")


def test_recruiter_emails_show_who_to_write_to_at_each_pick_with_the_email(page):
    show_recruiters(page)
    assert page.url.endswith("#/people?show=recruiters")
    assert page.get_by_role("button", name="Referrals").get_attribute("aria-pressed") == "false"
    expect(page.locator(".card h2")).to_have_text(["#1 Backend Engineer at Razorpay",
                                                   "#2 Software Engineer at Microsoft",
                                                   "#3 Platform Engineer at Initech"])
    expect(page.locator(".head .sub span").last).to_have_text("3 emails to write")
    razorpay = card(page, "#1 Backend Engineer at Razorpay")
    assert texts(razorpay, ".contacts .copyable") == ["jobs@razorpay.com"]
    assert (texts(razorpay, ".contacts .badge"), texts(razorpay, ".contacts .found")) == (["stated"], ["job post"])
    assert texts(razorpay, ".find a") == ["Web search", "LinkedIn people search"]
    assert texts(razorpay, ".draft dd") == ["jobs@razorpay.com", "Backend Engineer role at Razorpay"]
    expect(card(page, "#2 Software Engineer at Microsoft").locator(".none")).to_have_text("Nobody found yet.")


def test_the_email_and_each_address_are_copied_with_a_click(page):
    show_recruiters(page)
    razorpay = card(page, "#1 Backend Engineer at Razorpay")
    email = copied(page, razorpay.get_by_role("button", name="Copy email"))
    assert email == razorpay.locator(".draft pre").inner_text()
    assert email.startswith("Hi Razorpay team,\n\nI saw the Backend Engineer role at Razorpay")
    address = razorpay.locator(".contacts").get_by_role("button", name="Copy jobs@razorpay.com")
    assert copied(page, address) == "jobs@razorpay.com"


def test_sent_asks_whom_you_wrote_to_and_notes_it(page, home):
    show_recruiters(page)
    card(page, "#1 Backend Engineer at Razorpay").get_by_role("button", name="Sent").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("h2")).to_have_text("Mark the email about #1 as sent?")
    expect(dialog.get_by_label("Addresses you wrote to")).to_have_value("jobs@razorpay.com")
    dialog.get_by_label("Addresses you wrote to").fill("jobs@razorpay.com, neha@razorpay.com")
    dialog.get_by_role("button", name="Mark sent").click()
    expect(page.locator(".toast span")).to_have_text("Noted that you emailed jobs@razorpay.com, neha@razorpay.com")
    expect(card(page, "Emailed already").locator("li")).to_have_text(
        "#1 Backend Engineer at Razorpay: jobs@razorpay.com, neha@razorpay.com")
    expect(page.locator(".head .sub span").last).to_have_text("2 emails to write")
    assert notes(home, 1) == ["Emailed jobs@razorpay.com, neha@razorpay.com"]


def test_sent_says_what_is_wrong_with_an_address(page, home, problems):
    show_recruiters(page)
    card(page, "#2 Software Engineer at Microsoft").get_by_role("button", name="Sent").click()
    expect(page.get_by_label("Addresses you wrote to")).to_have_value("")
    page.get_by_label("Addresses you wrote to").fill("Jane")
    page.keyboard.press("Enter")
    expect(page.locator(".toast.error span")).to_have_text("Jane is not an email address")
    assert notes(home, 2) == []
    # The browser notes the answer 400 itself.
    problems.clear()


def test_back_comes_back_to_the_recruiter_emails(page):
    show_recruiters(page)
    page.get_by_role("link", name="Software Engineer").click()
    expect(page.locator("h1")).to_have_text("Software Engineer")
    page.get_by_role("link", name="Back").click()
    expect(page.get_by_role("button", name="Recruiter emails")).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".card h3").first).to_have_text("Who to write to")


def test_picks_from_job_boards_get_no_email(page, home):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("remoteok", "4", "Python Developer", "Hooli", "https://remoteok.com/remote-jobs/4")],
                          datetime.now(timezone.utc))
        store.record_picks(datetime.now().astimezone().date(), [Match(store.get_job(4), 0.4, [])])
    show_recruiters(page)
    expect(page.locator(".intro")).to_have_text("Left out 1 of 4 picks because they come from job boards. Add their "
                                                "sources to outreach.sources to write about them too.")
    expect(page.locator(".card h2")).to_have_count(3)


def test_find_recruiters_looks_in_the_background_and_shows_what_it_found(page, web):
    web.routes["https://razorpay.com/careers"] = "Write to talent@razorpay.com"
    show_recruiters(page)
    expect(page.locator(".looker p")).to_have_text("Reads the site of each company for hiring addresses like careers@.")
    page.get_by_role("button", name="Find recruiters").click()
    expect(page.locator(".toast span")).to_have_text("Find recruiters: Found who to write to for 1 of 3 picks.")
    razorpay = card(page, "#1 Backend Engineer at Razorpay")
    expect(razorpay.locator(".contacts .copyable")).to_have_text(["jobs@razorpay.com", "talent@razorpay.com"])
    expect(card(page, "#2 Software Engineer at Microsoft").locator(".none")).to_have_text("Nobody found.")
    expect(page.locator(".looker p")).to_have_text(re.compile(r"careers@\. Last done at \d\d:\d\d\.$"))
    assert {url for _, url, _, _ in web.calls} == {"https://razorpay.com/", "https://razorpay.com/careers",
                                                   "https://razorpay.com/jobs", "https://razorpay.com/contact"}


def test_find_recruiters_waits_while_a_task_runs(page, client):
    ready, go = threading.Event(), threading.Event()

    def work(app, task):
        task.say("Fetching from 2 sources")
        ready.set()
        go.wait(10)
        return {"summary": "Added 3 picks."}

    show_recruiters(page)
    client.server.tasks.start("Run now", work)
    ready.wait(10)
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.get_by_role("button", name="Find recruiters")).to_be_disabled()
    go.set()
    expect(page.get_by_role("button", name="Find recruiters")).to_be_enabled()


def test_in_a_narrow_window_nothing_goes_past_its_edge(page):
    page.set_viewport_size({"width": 430, "height": 800})
    expect(page.locator(".person")).to_have_count(2)
    assert page.locator("main").evaluate("element => element.scrollWidth <= element.clientWidth")
    show_recruiters(page)
    assert page.locator("main").evaluate("element => element.scrollWidth <= element.clientWidth")
