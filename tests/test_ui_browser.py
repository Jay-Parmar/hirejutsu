"""The app in a real browser, on a test data folder. Skipped without Playwright or Microsoft Edge."""

import re
from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.errors import HirejutsuError
from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from hirejutsu.ui.api import shell
from uiclient import AppClient

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

# Milliseconds a page may take to show something, with room for a busy PC.
TIMEOUT = 20000
expect.set_options(timeout=TIMEOUT)
DESCRIPTION = """We build payments on AWS.

Requirements:
- 4+ years with Python and Django
- Kubernetes

More about us: https://acme.example/team."""
CONFIG = """\
resume: resume.txt
profile:
  titles: [Backend Engineer]
  years: 5
  locations: [remote, Pune, Bengaluru]
ranking:
  exclude_title_words: [platform]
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


@pytest.fixture
def home(tmp_path):
    now = datetime.now(timezone.utc)
    jobs = [
        Job("lever", "a", "Backend Engineer", "Acme", "https://jobs.lever.co/acme/a", location="Pune", remote=True,
            description=DESCRIPTION, posted_at=now - timedelta(days=2), salary_min=1800000, salary_max=2500000,
            salary_currency="INR", salary_period="year"),
        Job("greenhouse", "b", "Platform Engineer", "Globex", "https://boards.greenhouse.io/globex/b",
            location="Bengaluru", posted_at=now - timedelta(days=1)),
        Job("lever", "c", "Data Engineer", "Initech", "https://jobs.lever.co/initech/c", remote=True),
    ]
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, now)
        store.record_picks(datetime.now().astimezone().date(), [
            Match(store.get_job(1), 0.82, ["Skills: python, django", "Title close to Backend Engineer"]),
            Match(store.get_job(2), 0.74, ["Apply on Globex's careers page: https://boards.greenhouse.io/globex."]),
            Match(store.get_job(3), 0.61, []),
        ])
    (tmp_path / "resume.txt").write_text("Asha Rao\nBackend Engineer\n- Built Django services in Python\n",
                                         encoding="utf-8")
    (tmp_path / "config.yaml").write_text(CONFIG, encoding="utf-8")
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


def loose_text(locator) -> list[str]:
    """Text right in an element, outside the elements in it, like a 0 left by an empty list."""
    return locator.evaluate("(element) => [...element.childNodes].filter((node) => node.nodeType === Node.TEXT_NODE)"
                            ".map((node) => node.textContent)")


def test_the_window_opens_signed_in_on_today_without_the_token_in_its_address(page, client):
    page.wait_for_selector(".pick")
    assert page.url == f"http://127.0.0.1:{client.server.port}/#/today"
    assert page.title() == "hirejutsu"
    assert texts(page, ".top .name") == ["hirejutsu"]
    assert texts(page, "#nav a") == ["Today", "Applications", "Pipeline", "Jobs", "People", "Follow-ups", "Run", "Schedule",
                                     "Companies", "Insights", "Settings", "Your details", "Health"]
    assert page.locator('#nav a[aria-current="page"]').inner_text() == "Today"


def test_beside_today_is_how_many_of_its_picks_are_still_new(page):
    today = page.locator("#nav a").first
    expect(today).to_have_attribute("data-count", "3")
    page.locator(".pick").first.get_by_role("button", name="Applied").click()
    expect(today).to_have_attribute("data-count", "2")


def test_ctrl_k_goes_to_a_screen_by_part_of_its_name(page):
    page.wait_for_selector(".pick")
    page.keyboard.press("Control+k")
    box = page.get_by_role("textbox", name="Go to")
    expect(box).to_be_focused()
    box.fill("sched")
    expect(page.get_by_role("option")).to_have_text(["Schedule", 'Search jobs for "sched"'])
    page.keyboard.press("Enter")
    expect(page.locator("h1")).to_have_text("Schedule")
    expect(page.locator("dialog")).to_have_count(0)


def test_quick_search_opens_the_palette_and_keeps_the_active_screen_in_view(page):
    page.set_viewport_size({"width": 360, "height": 700})
    page.get_by_role("button", name="Jump to a job or screen").click()
    page.get_by_role("textbox", name="Go to").fill("health")
    page.keyboard.press("Enter")
    expect(page.locator("#nav a[aria-current=page]")).to_have_text("Health")
    expect(page.locator("#nav a[aria-current=page]")).to_be_in_viewport(ratio=1)


def test_ctrl_k_searches_the_jobs_for_what_is_typed(page):
    page.wait_for_selector(".pick")
    page.keyboard.press("Control+k")
    page.keyboard.type("globex")
    expect(page.get_by_role("option")).to_have_text(['Search jobs for "globex"'])
    page.keyboard.press("Enter")
    expect(page.locator("h1")).to_have_text("Jobs")
    expect(page.get_by_label("Search")).to_have_value("globex")


def test_escape_closes_ctrl_k_and_the_keys_work_again(page):
    page.wait_for_selector(".pick")
    page.keyboard.press("Control+k")
    expect(page.get_by_role("dialog", name="Go to")).to_be_visible()
    expect(page.locator(".pick.selected .number")).to_have_text("1")
    page.keyboard.press("Escape")
    expect(page.locator("dialog")).to_have_count(0)
    page.keyboard.press("j")
    expect(page.locator(".pick.selected .number")).to_have_text("2")


def test_the_header_says_when_jobs_were_last_fetched(page, home):
    expect(page.locator("#status")).to_have_text("No jobs fetched yet")
    with Store(home / "hirejutsu.db") as store:
        store.log_fetch("lever", datetime.now(timezone.utc), 2.0, 40, 3)
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator("#status")).to_have_text(re.compile(r"^Jobs fetched (today|yesterday) at \d\d:\d\d$"))


def test_the_header_says_when_the_app_is_not_running(page, client, problems):
    page.wait_for_selector(".pick")
    client.close()
    page.keyboard.press("o")
    expect(page.locator("#status")).to_have_text("Not running")
    expect(page.locator(".toast.error span")).to_have_text("hirejutsu is not running. Start it again.")
    # The browser notes the refused connection itself.
    problems.clear()


def test_quit_asks_first_then_stops_the_app_and_says_so(page, client):
    # A window that has been on more than one screen stays open for the note that the app stopped.
    page.goto(page.url.replace("#/today", "#/nowhere"))
    page.go_back()
    page.wait_for_selector(".pick")
    page.get_by_role("button", name="Quit").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("h2")).to_have_text("Quit hirejutsu?")
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_have_count(0)
    assert client.thread.is_alive()
    page.get_by_role("button", name="Quit").click()
    dialog.get_by_role("button", name="Quit").click()
    expect(page.locator(".empty h2")).to_have_text("hirejutsu has stopped")
    expect(page.locator(".empty p")).to_have_text("You can close this window.")
    client.thread.join(10)
    assert not client.thread.is_alive()
    # Nothing of the app is left to ask the server anything.
    expect(page.locator("#nav, .pick")).to_have_count(0)
    page.keyboard.press("a")
    page.evaluate("window.dispatchEvent(new Event('focus'))")


def test_today_lists_the_picks_with_their_facts(page):
    page.wait_for_selector(".pick")
    day = datetime.now().astimezone()
    assert texts(page, "h1") == ["Today"]
    assert texts(page, ".head .sub span") == [f"{day:%A}, {day.day} {day:%B}", "3 picks"]
    assert texts(page, ".pick .number") == ["1", "2", "3"]
    assert texts(page, ".pick h2") == ["Backend Engineer", "Platform Engineer", "Data Engineer"]
    assert texts(page, ".pick:first-child .facts span") == [
        "Acme", "Pune", "Remote", "INR 18,00,000 - 25,00,000 / year", "posted 2 days ago", "via Lever career pages",
    ]
    assert texts(page, ".pick:last-child .facts span") == ["Initech", "Remote", "via Lever career pages"]
    assert texts(page, ".pick .score strong") == ["0.82", "0.74", "0.61"]


def test_today_starts_with_what_to_do_and_keeps_it_up_to_date(page):
    page.wait_for_selector(".pick")
    assert texts(page, ".card h2") == ["To do"]
    assert texts(page, ".card li") == ["Apply to 3 picks: #1, #2 and #3"]
    page.keyboard.press("a")
    expect(page.locator(".card li").first).to_have_text("Apply to 2 picks: #2 and #3")
    page.keyboard.press("l")
    page.keyboard.press("a")
    expect(page.locator(".card")).to_have_count(0)


def test_closed_picks_stay_visible_but_keys_and_progress_skip_them(page, home, opened):
    now = datetime.now(timezone.utc)
    with Store(home / "hirejutsu.db") as store:
        store.record_listings("greenhouse", {"Globex": set()}, now)
    page.reload()
    closed = page.locator(".pick").nth(1)
    expect(closed.locator(".badge")).to_have_text("Closed")
    expect(closed.get_by_role("button")).to_have_count(0)
    expect(closed.locator(".reasons")).to_have_count(0)
    closed.locator("h2 a").focus()
    page.keyboard.press("a")
    page.keyboard.press("o")
    page.locator(".pick").first.locator("h2 a").focus()
    expect(page.get_by_role("progressbar")).to_have_attribute("max", "2")
    expect(page.locator("#nav a").first).to_have_attribute("data-count", "2")
    page.keyboard.press("j")
    expect(page.locator(".selected .number")).to_have_text("3")
    page.keyboard.press("k")
    page.keyboard.press("l")
    expect(page.locator(".selected .number")).to_have_text("3")
    page.get_by_role("button", name="New only").click()
    expect(page.locator(".pick .number")).to_have_text(["3"])
    with Store(home / "hirejutsu.db") as store:
        store.record_listings("lever", {"Acme": set(), "Initech": set()}, now)
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator(".empty h2")).to_have_text("No open picks")
    page.get_by_role("button", name="New only").click()
    expect(page.locator(".pick")).to_have_count(3)
    expect(page.locator(".pick.selected, .keys")).to_have_count(0)
    for key in "jkaol":
        page.keyboard.press(key)
    assert opened == []
    assert statuses(home) == {1: "saved", 2: "new", 3: "new"}
    with Store(home / "hirejutsu.db") as store:
        store.record_listings("greenhouse", {"Globex": {"greenhouse:b"}}, now)
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator(".selected .number")).to_have_text("2")
    expect(closed.get_by_role("button", name="Open")).to_be_enabled()


def test_new_only_keeps_pick_numbers_and_updates_progress_after_undo(page, home):
    progress = page.get_by_role("progressbar", name="Picks reviewed")
    expect(progress).to_have_attribute("value", "0")
    expect(progress).to_have_attribute("max", "3")
    toggle = page.get_by_role("button", name="New only")
    toggle.click()
    expect(toggle).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("l")
    page.keyboard.press("a")
    expect(page.locator(".pick .number")).to_have_text(["3"])
    expect(progress).to_have_attribute("value", "2")
    assert statuses(home) == {1: "saved", 2: "applied", 3: "new"}
    page.get_by_role("button", name="Undo").last.click()
    expect(page.locator(".pick .number")).to_have_text(["2", "3"])
    expect(progress).to_have_attribute("value", "1")
    page.reload()
    expect(toggle).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("a")
    page.keyboard.press("l")
    expect(page.locator(".empty h2")).to_have_text("All picks reviewed")
    expect(progress).to_have_attribute("value", "3")
    toggle.click()
    expect(page.locator(".pick")).to_have_count(3)
    page.get_by_role("link", name="Review applications").click()
    expect(page.locator("h1")).to_have_text("Applications")


def test_today_keeps_the_top_in_view_on_open_and_the_scroll_position_on_refresh(page):
    page.set_viewport_size({"width": 360, "height": 600})
    page.reload()
    expect(page.locator("h1")).to_be_in_viewport()
    main = page.locator("main")
    assert main.evaluate("main => main.scrollWidth === main.clientWidth")
    main.evaluate("main => main.scrollTop = main.scrollHeight")
    with page.expect_response("**/api/today"):
        page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator(".pick").last).to_be_in_viewport()


def test_what_to_do_leads_to_the_full_list_on_follow_ups(page):
    page.locator(".card").get_by_role("link", name="See the full list on Follow-ups").click()
    expect(page.locator("h1")).to_have_text("Follow-ups")
    assert texts(page, ".card h2") == ["Apply"]
    assert page.locator('#nav a[aria-current="page"]').inner_text() == "Follow-ups"


def test_a_day_without_picks_says_how_to_get_them(page, home):
    with Store(home / "hirejutsu.db") as store, store.conn:
        store.conn.execute("DELETE FROM picks")
    page.reload()
    expect(page.locator(".empty h2")).to_have_text("No picks for today yet")
    expect(page.get_by_role("link", name="go to Run")).to_have_attribute("href", "#/run")
    expect(page.locator(".keys")).to_have_count(0)
    assert loose_text(page.locator(".screen")) == []
    for key in "jkaslo":
        page.keyboard.press(key)
    expect(page.locator(".toast")).to_have_count(0)


def test_new_picks_show_when_you_come_back_to_the_window(page, home):
    page.wait_for_selector(".pick")
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("lever", "d", "Site Reliability Engineer", "Hooli", "https://x/d")],
                          datetime.now(timezone.utc))
        store.record_picks(datetime.now().astimezone().date(), [Match(store.get_job(4), 0.5, [])])
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.locator(".pick h2")).to_have_count(4)
    expect(page.locator(".pick h2").last).to_have_text("Site Reliability Engineer")


def test_each_pick_has_its_reasons_with_the_links_in_them(page):
    page.wait_for_selector(".pick")
    assert texts(page, ".pick:first-child .reasons li") == ["Skills: python, django", "Title close to Backend Engineer"]
    assert texts(page, ".pick:nth-child(2) .reasons li") == [
        "Apply on Globex's careers page: https://boards.greenhouse.io/globex.",
    ]
    assert texts(page, ".pick:nth-child(2) .reasons a") == ["https://boards.greenhouse.io/globex"]
    assert page.locator(".pick:last-child .reasons").count() == 0


def test_a_link_opens_in_your_own_browser_and_not_in_the_window(page, opened):
    link = page.locator(".pick:nth-child(2) .reasons a")
    link.click()
    page.wait_for_selector(".toast")
    assert texts(page, ".toast") == ["Opened in your browser"]
    link.click(button="middle")
    expect(page.locator(".toast")).to_have_count(2)
    assert opened == ["https://boards.greenhouse.io/globex"] * 2
    assert page.url.endswith("#/today") and len(page.context.pages) == 1


def test_open_shows_the_job_on_its_site_in_your_own_browser(page, opened):
    page.locator(".pick:nth-child(2)").get_by_role("button", name="Open").click()
    expect(page.locator(".toast")).to_have_text("Opened #2 in your browser")
    assert opened == ["https://boards.greenhouse.io/globex/b"]
    assert len(page.context.pages) == 1


def statuses(home) -> dict[int, str]:
    with Store(home / "hirejutsu.db") as store:
        return {job.id: job.status for job in store.find_jobs()}


def test_applied_and_later_mark_a_pick(page, home):
    first, second = page.locator(".pick:first-child"), page.locator(".pick:nth-child(2)")
    first.get_by_role("button", name="Applied").click()
    expect(page.locator(".toast span")).to_have_text("#1 marked as applied")
    expect(first.locator(".badge")).to_have_text("applied")
    expect(first.get_by_role("button", name="Applied")).to_have_attribute("aria-pressed", "true")
    expect(first.get_by_role("button", name="Later")).to_have_attribute("aria-pressed", "false")
    second.get_by_role("button", name="Later").click()
    expect(second.locator(".badge")).to_have_text("saved")
    expect(page.locator(".pick.marked")).to_have_count(2)
    assert statuses(home) == {1: "applied", 2: "saved", 3: "new"}


def notes(home, job_id: int) -> list[str]:
    with Store(home / "hirejutsu.db") as store:
        return [note for _, _, note in store.history(job_id) if note]


def test_skip_asks_for_a_reason_and_keeps_it_as_a_note(page, home):
    first = page.locator(".pick:first-child")
    first.get_by_role("button", name="Skip").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("h2")).to_have_text("Skip #1?")
    expect(dialog.locator("p")).to_have_text("Backend Engineer at Acme")
    dialog.get_by_label("Reason (optional)").fill("too senior")
    dialog.get_by_role("button", name="Skip").click()
    expect(first.locator(".badge")).to_have_text("skipped")
    expect(page.locator(".toast span")).to_have_text("#1 skipped")
    expect(dialog).to_have_count(0)
    assert (statuses(home)[1], notes(home, 1)) == ("skipped", ["Skipped: too senior"])


def test_skip_needs_no_reason(page, home):
    page.locator(".pick:nth-child(2)").get_by_role("button", name="Skip").click()
    expect(page.get_by_label("Reason (optional)")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator(".pick:nth-child(2) .badge")).to_have_text("skipped")
    assert (statuses(home)[2], notes(home, 2)) == ("skipped", [])


def test_a_skip_that_is_cancelled_changes_nothing(page, home):
    skip = page.locator(".pick:first-child").get_by_role("button", name="Skip")
    skip.click()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    skip.click()
    page.get_by_role("dialog").get_by_role("button", name="Cancel").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert statuses(home)[1] == "new"


def test_undo_gives_a_pick_back_the_status_it_had(page, home):
    first = page.locator(".pick:first-child")
    first.get_by_role("button", name="Later").click()
    first.get_by_role("button", name="Applied").click()
    expect(page.locator(".toast span")).to_have_text(["#1 saved for later", "#1 marked as applied"])
    page.locator(".toast").last.get_by_role("button", name="Undo").click()
    expect(first.locator(".badge")).to_have_text("saved")
    expect(page.locator(".toast")).to_have_count(1)
    assert statuses(home)[1] == "saved"
    with Store(home / "hirejutsu.db") as store:
        assert not store.receipts(1)


def test_j_and_k_move_between_picks(page):
    selected = page.locator(".pick.selected .number")
    expect(selected).to_have_text("1")
    page.keyboard.press("j")
    expect(selected).to_have_text("2")
    page.keyboard.press("j")
    page.keyboard.press("j")
    expect(selected).to_have_text("3")
    page.keyboard.press("k")
    expect(selected).to_have_text("2")
    assert texts(page, ".keys kbd") == ["j", "k", "a", "s", "l", "o", "Enter"]


def test_enter_opens_the_selected_job_after_filtering(page):
    page.get_by_role("button", name="New only").click()
    page.keyboard.press("j")
    page.keyboard.press("Enter")
    expect(page.locator("h1")).to_have_text("Platform Engineer")
    page.get_by_role("link", name="Back").click()
    expect(page.get_by_role("button", name="New only")).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".pick.selected .number")).to_have_text("2")


def test_a_s_and_l_mark_the_selected_pick_and_go_on_to_the_next(page, home):
    page.wait_for_selector(".pick")
    page.keyboard.press("a")
    expect(page.locator(".pick:first-child .badge")).to_have_text("applied")
    expect(page.locator(".pick.selected .number")).to_have_text("2")
    page.keyboard.press("s")
    page.keyboard.type("too far")
    page.keyboard.press("Enter")
    expect(page.locator(".pick:nth-child(2) .badge")).to_have_text("skipped")
    page.keyboard.press("l")
    expect(page.locator(".pick:last-child .badge")).to_have_text("saved")
    assert statuses(home) == {1: "applied", 2: "skipped", 3: "saved"}
    assert notes(home, 2) == ["Skipped: too far"]


def test_shortcuts_act_on_the_focused_pick_once_per_press(page, home, opened):
    page.get_by_role("button", name="New only").click()
    page.locator(".pick h2 a").nth(1).focus()
    expect(page.locator(".selected .number")).to_have_text("2")
    page.keyboard.down("l")
    page.keyboard.down("l")
    page.keyboard.up("l")
    page.keyboard.press("o")
    expect(page.locator(".toast").last).to_have_text("Opened #3 in your browser")
    assert statuses(home) == {1: "new", 2: "saved", 3: "new"}
    assert opened == ["https://jobs.lever.co/initech/c"]


def test_two_quick_presses_mark_two_picks_and_none_twice(page, home):
    page.wait_for_selector(".pick")
    page.keyboard.press("a")
    page.keyboard.press("a")
    expect(page.locator(".pick .badge")).to_have_count(2)
    assert statuses(home) == {1: "applied", 2: "applied", 3: "new"}
    with Store(home / "hirejutsu.db") as store:
        assert (len(store.history(1)), len(store.history(2))) == (1, 1)


def test_double_clicking_a_filtered_pick_does_not_mark_its_neighbor(page, home, opened):
    page.get_by_role("button", name="New only").click()
    later = page.locator(".pick").first.get_by_role("button", name="Later")
    later.evaluate("button => { button.click(); button.click(); }")
    page.keyboard.press("o")
    expect(page.locator(".toast").last).to_have_text("Opened #2 in your browser")
    assert opened == ["https://boards.greenhouse.io/globex/b"]
    assert statuses(home) == {1: "saved", 2: "new", 3: "new"}


def test_o_opens_the_selected_pick(page, opened):
    page.wait_for_selector(".pick")
    page.keyboard.press("j")
    page.keyboard.press("o")
    expect(page.locator(".toast span")).to_have_text("Opened #2 in your browser")
    assert opened == ["https://boards.greenhouse.io/globex/b"]


def test_keys_do_nothing_while_you_type_or_hold_ctrl(page, home):
    page.locator(".pick:first-child").get_by_role("button", name="Skip").click()
    page.get_by_label("Reason (optional)").press_sequentially("salary")
    expect(page.get_by_label("Reason (optional)")).to_have_value("salary")
    page.keyboard.press("Escape")
    page.keyboard.press("Control+a")
    page.keyboard.press("j")
    expect(page.locator(".pick.selected .number")).to_have_text("2")
    assert statuses(home) == {1: "new", 2: "new", 3: "new"}


def test_clicking_a_pick_selects_it(page):
    page.locator(".pick:last-child .facts").click()
    expect(page.locator(".pick.selected .number")).to_have_text("3")


def show_job(page, job_id: int) -> None:
    page.goto(page.url.split("#")[0] + f"#/jobs/{job_id}")
    page.wait_for_selector(".screen h1")


def test_the_title_of_a_pick_leads_to_the_job_in_full(page):
    page.locator(".pick:first-child h2 a").click()
    expect(page.locator("h1")).to_have_text("Backend Engineer")
    assert page.url.endswith("#/jobs/1")
    assert texts(page, ".head .sub span") == ["Acme", "new"]
    assert texts(page, ".details dt") == ["ID", "Status", "Location", "Remote", "Salary", "Posted", "First seen",
                                          "Last seen", "Source", "Link"]
    assert texts(page, ".details dd")[:5] == ["1", "new", "Pune", "yes", "INR 18,00,000 - 25,00,000 / year"]
    expect(page.locator(".description")).to_have_text(DESCRIPTION)
    assert texts(page, ".description a") == ["https://acme.example/team"]
    assert texts(page, ".details a") == ["https://jobs.lever.co/acme/a"]


def test_enter_shows_the_selected_pick_and_back_returns_to_it(page):
    page.wait_for_selector(".pick")
    page.keyboard.press("j")
    page.keyboard.press("Enter")
    expect(page.locator("h1")).to_have_text("Platform Engineer")
    page.get_by_role("link", name="Back").click()
    expect(page.locator(".pick.selected .number")).to_have_text("2")
    assert "Enter" in texts(page, ".keys kbd")


def test_a_job_shows_its_history_and_notes_oldest_first(page, home):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(2, "applied")
        store.add_note(2, "Recruiter called back")
    show_job(page, 2)
    assert texts(page, ".history li .badge") == ["applied"]
    assert texts(page, ".history li .note") == ["Recruiter called back"]
    assert texts(page, ".head .sub .badge") == ["applied"]
    expect(page.locator(".description")).to_have_text("No description saved.")
    show_job(page, 3)
    expect(page.locator(".history")).to_have_count(0)


def card(page, title: str):
    return page.locator(".card").filter(has=page.get_by_role("heading", name=title, exact=True))


def test_receipt_distinguishes_confirmed_documents_from_earlier_plans(page, home):
    plan = {"job_key": "lever:a", "portal": "lever", "url": "https://jobs.lever.co/acme/a/apply",
            "resume": {"path": "private/resume.pdf", "sha256": "a" * 64}}
    with Store(home / "hirejutsu.db") as store:
        store.prepare_application(1, plan)
        store.set_status(1, "applied")
        store.set_status(1, "new")
        assert store.claim_application(1, plan)
        store.finish_application(1, {"status": "ready_for_review"})
        store.release_application(1)
        store.set_status(1, "applied", confirm_plan=plan)
    show_job(page, 1)
    receipts = card(page, "Application receipts")
    expect(receipts.locator("summary").first).to_contain_text("Attempt 2")
    expect(receipts.locator("summary").first).to_contain_text("Documents confirmed")
    expect(receipts.locator("summary").last).to_contain_text("Planned only")
    expect(receipts).to_contain_text("resume.pdf")
    expect(receipts).to_contain_text("a" * 64)
    expect(receipts).not_to_contain_text("private")


def test_a_job_shows_how_it_scores_as_explain_does(page):
    show_job(page, 1)
    score = card(page, "Score")
    expect(score.locator(".total")).to_have_text(re.compile(r"^0\.\d\d$"))
    assert texts(score, "th") == ["Part", "Score", "Weight"]
    assert texts(score, "td:first-child") == ["skills", "text", "title", "seniority", "freshness", "location"]
    assert texts(score, "tbody tr:first-child td") == ["skills", "1.00", "0.35"]
    checks = texts(score, ".checks li")
    assert "exclude_title_words: passed" in checks and checks[-1] == "shortlist: passed"
    assert "Title close to Backend Engineer" in texts(score, ".reasons li")
    expect(score.locator(".failed")).to_have_count(0)


def test_a_job_says_which_filter_it_fails(page):
    show_job(page, 2)
    failed = card(page, "Score").locator(".checks .failed")
    expect(failed.first).to_have_text("exclude_title_words: failed, title has platform")


def test_a_job_shows_how_your_resume_fits_as_fit_does(page):
    show_job(page, 1)
    fit = card(page, "Fit")
    expect(fit.locator("p").first).to_have_text(re.compile(r"^Resume: resume\.txt, fit 0\.\d\d$"))
    assert texts(fit, "h3") == ["Skills your resume shows", "The job asks for these and your resume doesn't show them"]
    assert texts(fit, ".shown li")[:2] == ["Python: Built Django services in Python",
                                           "Django: Built Django services in Python"]
    assert texts(fit, ".missing li") == ["Kubernetes (required)", "AWS"]
    assert texts(fit, "p")[1:] == ["Years: the job asks 4+, you have 5",
                                   "Title: close to your target titles (Backend Engineer)"]


def test_a_job_without_skills_says_so(page):
    show_job(page, 3)
    fit = card(page, "Fit")
    expect(fit.locator("p").nth(1)).to_have_text("No skills found in the job.")
    assert texts(fit, "h3") == []
    assert loose_text(fit) == []
    assert loose_text(card(page, "Score")) == []


def test_a_job_that_cannot_be_scored_says_why_in_its_cards(page, home, problems):
    (home / "resume.txt").unlink()
    show_job(page, 1)
    for title in ("Score", "Fit"):
        expect(card(page, title).locator(".none")).to_have_text(re.compile(r"^Resume not found at .*resume\.txt"))
    expect(page.locator(".toast")).to_have_count(0)
    expect(page.locator(".details dt").first).to_have_text("ID")
    # The browser notes the answer 400 itself.
    problems.clear()


def test_open_on_the_job_screen_shows_the_job_on_its_site(page, opened):
    show_job(page, 1)
    page.get_by_role("button", name="Open").click()
    expect(page.locator(".toast span")).to_have_text("Opened in your browser")
    assert opened == ["https://jobs.lever.co/acme/a"]


def test_the_status_of_a_job_is_set_on_its_screen(page, home):
    show_job(page, 3)
    expect(page.get_by_label("Status")).to_have_value("new")
    page.get_by_label("Status").select_option("interview")
    page.get_by_role("button", name="Set status").click()
    expect(page.locator(".head .badge")).to_have_text("interview")
    expect(page.locator(".toast span")).to_have_text("Marked as interview")
    expect(page.get_by_label("Status")).to_have_value("interview")
    assert texts(page, ".history .badge") == ["interview"]
    assert statuses(home)[3] == "interview"


def test_a_skip_on_the_job_screen_asks_why_too(page, home):
    show_job(page, 3)
    page.get_by_label("Status").select_option("skipped")
    page.get_by_role("button", name="Set status").click()
    expect(page.get_by_role("dialog").locator("h2")).to_have_text("Skip this job?")
    page.get_by_label("Reason (optional)").fill("not my field")
    page.keyboard.press("Enter")
    expect(page.locator(".history .note")).to_have_text("Skipped: not my field")
    assert statuses(home)[3] == "skipped"


def test_a_note_is_added_on_the_job_screen(page, home):
    show_job(page, 3)
    page.get_by_label("Note").fill("Call the recruiter on Tuesday")
    page.get_by_role("button", name="Add note").click()
    expect(page.locator(".history .note")).to_have_text("Call the recruiter on Tuesday")
    expect(page.locator(".toast span")).to_have_text("Note added")
    expect(page.get_by_label("Note")).to_have_value("")
    assert (notes(home, 3), statuses(home)[3]) == (["Call the recruiter on Tuesday"], "new")


@pytest.fixture
def marked(home):
    """The first job applied to two days ago, the second skipped yesterday and the third saved just now."""
    now = datetime.now(timezone.utc)
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "applied", note="via referral", at=now - timedelta(days=2))
        store.set_status(2, "skipped", at=now - timedelta(days=1))
        store.set_status(3, "saved", at=now)


def show_jobs(page):
    page.get_by_role("link", name="Jobs", exact=True).click()
    expect(page.locator("h1")).to_have_text("Jobs")
    return page.locator("tbody tr")


def test_jobs_lists_the_jobs_you_marked_latest_change_first(marked, page):
    rows = show_jobs(page)
    expect(rows).to_have_count(3)
    assert texts(page, "th") == ["ID", "Status", "Since", "Job", "Company", "Location", "Note"]
    assert texts(page, "tbody td:nth-child(4)") == ["Data Engineer", "Platform Engineer", "Backend Engineer"]
    since = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d")
    assert texts(rows.last, "td") == ["1", "applied", since, "Backend Engineer", "Acme", "Pune", "via referral"]
    assert texts(page, ".head .sub") == ["3 jobs"]
    assert page.locator('#nav a[aria-current="page"]').inner_text() == "Jobs"


def test_jobs_are_filtered_by_status_and_searched(marked, page):
    rows = show_jobs(page)
    page.get_by_label("Status").select_option("applied")
    expect(rows).to_have_count(1)
    assert page.url.endswith("#/jobs?status=applied")
    page.get_by_label("Status").select_option("")
    page.get_by_label("Search").fill("engineer pune")
    expect(rows).to_have_count(1)
    assert page.url.endswith("#/jobs?q=engineer+pune")
    expect(page.locator(".head .sub")).to_have_text("1 job")
    page.get_by_label("Search").fill("nothing like it")
    expect(page.locator(".empty h2")).to_have_text("No jobs match")
    expect(page.locator(".head .sub")).to_have_text("0 jobs")


def test_a_job_in_the_list_leads_to_its_screen_and_back_keeps_the_list(marked, page):
    rows = show_jobs(page)
    page.get_by_label("Status").select_option("skipped")
    expect(rows).to_have_count(1)
    page.get_by_role("link", name="Platform Engineer").click()
    expect(page.locator("h1")).to_have_text("Platform Engineer")
    assert page.locator('#nav a[aria-current="page"]').inner_text() == "Jobs"
    page.get_by_role("link", name="Back").click()
    expect(page.locator("h1")).to_have_text("Jobs")
    expect(page.get_by_label("Status")).to_have_value("skipped")
    expect(rows).to_have_count(1)


def test_in_a_narrow_window_the_jobs_keep_their_columns_and_scroll_sideways(marked, home, page):
    with Store(home / "hirejutsu.db") as store:
        store.add_note(3, "A long note about the call with the hiring manager on Tuesday afternoon at four")
    page.set_viewport_size({"width": 430, "height": 800})
    rows = show_jobs(page)
    expect(rows).to_have_count(3)
    lines = "cell => { const all = document.createRange(); all.selectNodeContents(cell); " \
            "return all.getClientRects().length; }"
    assert rows.first.locator("td").nth(2).evaluate(lines) == 1, "the date is on one line"
    frame = page.locator(".table").bounding_box()
    assert frame["width"] <= 430 and page.locator("table").bounding_box()["width"] > frame["width"]


def test_in_a_narrow_window_each_screen_name_stays_on_one_line_and_the_row_scrolls(page):
    page.set_viewport_size({"width": 430, "height": 800})
    heights = {link.inner_text(): link.bounding_box()["height"] for link in page.locator("#nav a").all()}
    assert heights["Your details"] == heights["Today"]
    assert page.locator("#nav").evaluate("nav => nav.scrollWidth > nav.clientWidth")


def test_slash_goes_to_the_search_box(marked, page):
    show_jobs(page)
    page.keyboard.press("/")
    expect(page.get_by_label("Search")).to_be_focused()
    page.keyboard.type("a/b")
    expect(page.get_by_label("Search")).to_have_value("a/b")


def test_jobs_says_when_you_marked_none(page):
    show_jobs(page)
    expect(page.locator(".empty h2")).to_have_text("No jobs marked yet")
    expect(page.locator("table")).to_have_count(0)


def test_a_job_that_is_not_there_says_so(page, problems):
    page.goto(page.url.split("#")[0] + "#/jobs/99")
    expect(page.locator(".empty h2")).to_have_text("This screen did not load")
    expect(page.locator(".empty p")).to_have_text("No job with id 99")
    # The browser notes the answer 404 itself.
    problems.clear()


def test_a_request_that_fails_says_why_in_a_toast(page, client, monkeypatch, problems):
    def broken(url):
        raise HirejutsuError("No browser to open it with")

    monkeypatch.setattr(shell, "open_url", broken)
    page.locator(".pick:first-child").get_by_role("button", name="Open").click()
    expect(page.locator(".toast.error")).to_have_text("No browser to open it with")
    # The browser notes the failed request itself, and that is all.
    assert [problem for problem in problems if "400" not in problem] == []
    problems.clear()


def test_a_mistake_in_a_screen_says_so_and_reaches_the_console(page, problems):
    # An answer that Today can't show stands in for a mistake in a screen's own code.
    page.route("**/api/today", lambda route: route.fulfill(body="{}", content_type="application/json"))
    page.reload()
    expect(page.locator(".empty h2")).to_have_text("This screen did not load")
    expect(page.locator(".toast")).to_have_count(0)
    assert problems and all("undefined" in problem for problem in problems)
    problems.clear()


def test_an_address_without_a_screen_says_so(page):
    page.goto(page.url.replace("#/today", "#/nowhere"))
    page.wait_for_selector(".empty")
    assert texts(page, ".empty h2") == ["There is no such screen"]
    page.locator(".empty a").click()
    page.wait_for_selector(".pick")
