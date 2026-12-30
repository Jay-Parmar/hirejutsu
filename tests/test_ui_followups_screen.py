"""The Follow-ups screen in a real browser, on a test data folder. Skipped without Playwright or Microsoft Edge."""

from datetime import datetime, timedelta, timezone

import pytest
from fakes import fixture

from hirejutsu.followups import day_text
from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from hirejutsu.ui.api import shell
from uiclient import AppClient

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

# Milliseconds a page may take to show something, with room for a busy PC.
TIMEOUT = 20000
expect.set_options(timeout=TIMEOUT)
APPLIED = datetime.now(timezone.utc) - timedelta(days=15)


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
    """A pick at Razorpay, where you know Priya Sharma, and an application to Acme 15 days ago with an email."""
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\n", encoding="utf-8")
    (tmp_path / "Connections.csv").write_text(fixture("linkedin_connections.csv"), encoding="utf-8")
    jobs = [
        Job("greenhouse", "1", "Backend Engineer", "Acme", "https://acme.com/jobs/1"),
        Job("lever", "2", "Platform Engineer", "Razorpay", "https://jobs.lever.co/razorpay/2"),
    ]
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, APPLIED - timedelta(days=30))
        store.record_picks(datetime.now().astimezone().date(), [Match(store.get_job(2), 0.5)])
        store.set_status(1, "applied", at=APPLIED)
        store.add_note(1, "Emailed jobs@acme.com", at=APPLIED)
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
    """The app, opened the way its window opens it, on the Follow-ups screen. Nothing but the app may load."""
    context = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
    context.set_default_timeout(TIMEOUT)
    app = f"http://127.0.0.1:{client.server.port}/"
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(app) else route.abort())
    page = context.new_page()
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda message: problems.append(message.text) if message.type == "error" else None)
    page.goto(client.server.start_url)
    page.locator("#nav").get_by_role("link", name="Follow-ups", exact=True).click()
    expect(page.locator("h1")).to_have_text("Follow-ups")
    yield page
    context.close()
    assert problems == []


def texts(page, selector: str) -> list[str]:
    return [text.strip() for text in page.locator(selector).all_inner_texts()]


def card(page, title: str):
    return page.locator(".card").filter(has=page.get_by_role("heading", name=title, exact=True))


def copied(page, button) -> str:
    """What a click on the button put on the clipboard, once a toast says it was copied."""
    page.evaluate("document.getElementById('toasts').replaceChildren()")
    button.click()
    expect(page.locator(".toast span")).to_have_text("Copied")
    # The clipboard of Windows gives line breaks back as CRLF.
    return page.evaluate("navigator.clipboard.readText()").replace("\r\n", "\n")


def test_followups_lists_what_to_do_today_in_order(page):
    expect(page.locator(".card h2")).to_have_text(["Apply", "Ask for a referral", "Follow up"])
    day = datetime.now().astimezone()
    assert texts(page, ".head .sub span") == [f"{day:%A}, {day.day} {day:%B}", "4 things to do today"]
    assert page.locator('#nav a[aria-current="page"]').inner_text() == "Follow-ups"
    assert texts(card(page, "Apply"), "li") == ["#1 Platform Engineer at Razorpay"]
    expect(card(page, "Apply").get_by_role("link", name="Mark them on Today")).to_have_attribute("href", "#/today")
    assert texts(card(page, "Ask for a referral"), "li") == ["Priya Sharma for Platform Engineer at Razorpay"]


def test_each_follow_up_due_says_what_you_did_with_the_message_to_send(page):
    due = card(page, "Follow up").locator(".due > li")
    expect(due).to_have_count(1)
    expect(due.locator("h3")).to_have_text("Backend Engineer at Acme")
    expect(due.locator("h3 a")).to_have_attribute("href", "#/jobs/1")
    assert texts(due, ".step > p") == [
        f"Applied on {day_text(APPLIED)}. Check the status on the site where you applied.",
        f"Emailed jobs@acme.com on {day_text(APPLIED)}.",
    ]
    assert texts(due, ".draft dt") == ["To", "Subject"]
    assert texts(due, ".draft dd") == ["jobs@acme.com", "Re: Backend Engineer role at Acme"]
    message = due.locator(".draft pre").inner_text()
    assert message.startswith(f"Hi Acme team,\n\nI wrote to you on {day_text(APPLIED)} about the Backend Engineer role "
                              "at Acme (https://acme.com/jobs/1).\n")
    assert message.endswith("Could you let me know where things stand?\n\nThanks,\nAsha Rao")


def test_a_click_copies_the_message_the_address_or_the_subject(page):
    due = card(page, "Follow up")
    message = copied(page, due.get_by_role("button", name="Copy message"))
    assert message == due.locator(".draft pre").inner_text()
    assert message.startswith("Hi Acme team,\n\nI wrote to you on ")
    assert copied(page, due.get_by_role("button", name="Copy jobs@acme.com")) == "jobs@acme.com"
    subject = due.get_by_role("button", name="Copy Re: Backend Engineer role at Acme")
    assert copied(page, subject) == "Re: Backend Engineer role at Acme"


def notes(home, job_id: int) -> list[str]:
    with Store(home / "hirejutsu.db") as store:
        return [note for _, _, note in store.history(job_id) if note]


def test_followed_up_notes_it_and_the_job_waits_for_an_answer(page, home):
    email = page.get_by_role("group", name="jobs@acme.com")
    email.get_by_role("button", name="Followed up").click()
    expect(email).to_have_count(0)
    expect(page.locator(".toast span")).to_have_text("Followed up with jobs@acme.com · Acme")
    expect(page.locator(".head .sub span").last).to_have_text("3 things to do today")
    page.get_by_role("group", name="Application").get_by_role("button", name="Followed up").click()
    expect(card(page, "Follow up")).to_have_count(0)
    expect(page.locator(".head .sub span").last).to_have_text("2 things to do today")
    assert notes(home, 1) == ["Emailed jobs@acme.com", "Followed up with jobs@acme.com", "Followed up"]


def test_snooze_then_record_a_reply_to_one_address(page, home, opened):
    email = page.get_by_role("group", name="jobs@acme.com")
    email.get_by_role("button", name="Snooze").click()
    dialog = page.get_by_role("dialog", name="Snooze reminder")
    dialog.get_by_role("button", name="Cancel").click()
    assert notes(home, 1) == ["Emailed jobs@acme.com"]
    email.get_by_role("button", name="Snooze").click()
    until = (datetime.now().astimezone().date() + timedelta(days=7)).isoformat()
    dialog.get_by_label("Remind me on").fill(until)
    dialog.get_by_role("button", name="Save reminder").click()
    expect(email).to_have_count(0)
    page.get_by_role("link", name="All reminders").click()
    expect(email).to_contain_text(f"Snoozed until {until}")
    expect(email.locator(".draft")).to_have_count(0)
    email.get_by_role("button", name="Reply received").click()
    expect(email).to_have_count(0)
    expect(page.get_by_role("group", name="Application")).to_be_visible()
    assert notes(home, 1)[-2:] == [f"Snoozed jobs@acme.com until {until}", "Reply from jobs@acme.com"]
    assert not opened


def test_one_job_shows_the_followup_waiting_for_a_reply_after_refresh(page, home):
    card(page, "Follow up").get_by_role("link", name="All reminders").click()
    email = page.get_by_role("group", name="jobs@acme.com")
    email.get_by_role("button", name="Followed up").click()
    expect(email).to_contain_text("Waiting for a reply")
    expect(email.get_by_role("button", name="Snooze")).to_have_count(0)
    email.get_by_role("button", name="Reply received").click()
    expect(email).to_have_count(0)
    assert notes(home, 1)[-1] == "Reply from jobs@acme.com"


def test_open_shows_the_job_on_its_site(page, opened):
    card(page, "Follow up").get_by_role("button", name="Open").click()
    expect(page.locator(".toast span")).to_have_text("Opened in your browser")
    assert opened == ["https://acme.com/jobs/1"]


def test_a_pick_marked_meanwhile_leaves_the_list_when_you_come_back_to_the_window(page, home):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(2, "applied")
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(card(page, "Apply")).to_have_count(0)
    expect(card(page, "Ask for a referral")).to_have_count(1)


def test_a_missing_name_leads_to_your_details(page, home):
    (home / "applicant.yaml").unlink()
    page.reload()
    note = page.locator(".intro")
    expect(note).to_have_text("Your name is missing from the sign off. Add it in Your details.")
    note.get_by_role("link").click()
    expect(page.locator("h1")).to_have_text("Your details")


def test_a_day_with_nothing_to_do_says_so(page, home):
    with Store(home / "hirejutsu.db") as store, store.conn:
        store.conn.execute("DELETE FROM picks")
        store.conn.execute("DELETE FROM events")
    page.reload()
    expect(page.locator(".empty h2")).to_have_text("Nothing to do today")
    expect(page.locator(".head .sub span").last).to_have_text("Nothing to do today")


def test_in_a_narrow_window_nothing_goes_past_its_edge(page):
    page.set_viewport_size({"width": 430, "height": 800})
    expect(page.locator(".draft pre")).to_be_visible()
    main = page.locator("main")
    assert main.evaluate("element => element.scrollWidth <= element.clientWidth")
