"""Search and page through jobs that have never been marked."""

from datetime import datetime, timedelta, timezone

from hirejutsu.models import Job
from hirejutsu.store import Store
from test_ui_browser import browser, client, expect, home, page, problems


def test_jump_finds_new_jobs_and_the_tracked_view_stays_separate(page):
    page.keyboard.press("Control+k")
    page.keyboard.type("globex")
    page.keyboard.press("Enter")
    listing = page.locator(".job-results")
    expect(listing).to_contain_text("Platform Engineer")
    expect(listing).to_contain_text("new")
    page.get_by_role("button", name="Tracked").click()
    expect(page.locator(".empty h2")).to_have_text("No jobs match")
    expect(page.get_by_label("Search")).to_have_value("globex")
    page.get_by_role("button", name="All jobs").click()
    expect(listing).to_contain_text("Platform Engineer")
    page.get_by_label("Search").fill("#1")
    expect(listing.locator("a")).to_have_count(1)
    expect(listing).to_contain_text("Backend Engineer")
    listing.get_by_role("link").click()
    expect(page.locator("h1")).to_have_text("Backend Engineer")
    page.get_by_role("link", name="Back").click()
    expect(page.get_by_label("Search")).to_have_value("#1")
    expect(listing).to_contain_text("Backend Engineer")


def test_new_filter_and_paging_on_a_small_screen(page, home):
    now = datetime.now(timezone.utc)
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("lever", str(i), f"Designer {i}", "Acme", f"https://jobs.lever.co/acme/{i}")
                           for i in range(50)], now)
        store.set_status(2, "applied")
        store.record_listings("greenhouse", {"Globex": set()}, now)
    page.set_viewport_size({"width": 320, "height": 720})
    page.get_by_role("link", name="Jobs", exact=True).click()
    page.get_by_role("button", name="All jobs").click()
    results = page.locator(".job-results li")
    expect(results).to_have_count(50)
    assert page.locator("main").evaluate("main => main.scrollWidth <= main.clientWidth")
    page.get_by_role("button", name="Next").first.click()
    expect(results).to_have_count(3)
    expect(results.filter(has_text="Globex")).to_contain_text("Closed")
    page.get_by_label("Status").select_option("new")
    expect(results).to_have_count(50)
    expect(page.locator(".job-pager").first).to_contain_text("Page 1 of 2")
    assert "page=" not in page.url
    page.get_by_role("button", name="Tracked").click()
    expect(page.get_by_label("Status")).to_have_value("")
    expect(page.locator("tbody")).to_contain_text("Globex")


def test_cursor_survives_marking_the_entire_page_and_browser_history(page, home):
    now = datetime.now(timezone.utc)
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("demo", str(i), f"Ops {i}", "Lab", f"https://example.org/{i}")
                           for i in range(52)], now)
    page.evaluate("location.hash = '#/jobs?scope=all&status=new&q=Ops'")
    results = page.locator(".job-results li")
    expect(results).to_have_count(50)
    page.get_by_role("button", name="Next").first.click()
    expect(results).to_have_count(2)
    assert "after=" in page.url
    page.get_by_role("button", name="Previous").click()
    expect(results).to_have_count(50)
    assert "before=" in page.url
    with Store(home / "hirejutsu.db") as store:
        for number in range(6, 56):
            store.set_status(number, "saved")
    page.get_by_role("button", name="Next").first.click()
    expect(results).to_have_count(2)
    expect(results.first).to_contain_text("Ops 1")
    expect(page.locator(".job-pager")).to_have_count(0)
    results.first.get_by_role("link").click()
    expect(page.locator("h1")).to_have_text("Ops 1")
    page.go_back()
    expect(results).to_have_count(2)
    assert "after=" in page.url
    page.get_by_label("Status").select_option("saved")
    expect(results).to_have_count(50)
    assert "after=" not in page.url and "before=" not in page.url


def test_outgoing_search_event_cannot_cancel_a_switch_to_all_jobs(page):
    page.get_by_role("link", name="Jobs", exact=True).click()
    all_jobs = page.get_by_role("button", name="All jobs", exact=True)
    # Deliver the old input event before the browser dispatches hashchange.
    target = all_jobs.evaluate("""button => {
        const old = document.querySelector('input[aria-label="Search"]');
        button.click();
        old.value = "stale";
        old.dispatchEvent(new Event("input", { bubbles: true }));
        return location.hash;
    }""")
    assert target == "#/jobs?scope=all"
    expect(all_jobs).to_have_attribute("aria-pressed", "true")
    page.get_by_label("Search").fill("Globex")
    expect(page.locator(".job-results li")).to_have_count(1)
    expect(page.locator(".job-results")).to_contain_text("Platform Engineer")


def test_fresh_remote_filters_survive_back_and_reset_on_mobile(page, home):
    now = datetime.now(timezone.utc)
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([
            Job("board", "1", "Recent", "Test Labs", "https://example.org/1", remote=True,
                location="Pune", posted_at=now - timedelta(hours=2)),
            Job("board", "2", "Earlier", "Test Labs", "https://example.org/2", remote=True,
                posted_at=now - timedelta(days=3)),
            Job("board", "3", "In person", "Test Labs", "https://example.org/3", remote=False,
                posted_at=now - timedelta(hours=12)),
            Job("board", "4", "Undated", "Test Labs", "https://example.org/4", remote=True),
        ], now)
    page.set_viewport_size({"width": 320, "height": 720})
    page.get_by_role("link", name="Jobs", exact=True).click()
    page.get_by_role("button", name="All jobs").click()
    expect(page.get_by_role("button", name="All jobs")).to_have_attribute("aria-pressed", "true")
    page.get_by_label("Search").fill("Test Labs")
    results = page.locator(".job-results li")
    expect(results).to_have_count(4)
    age = page.get_by_label("Listing date")
    age.select_option("posted24")
    expect(results).to_have_count(2)
    page.get_by_label("Remote only").check()
    page.get_by_label("Hide closed").check()
    expect(results).to_have_count(1)
    expect(results).to_contain_text("Recent")
    expect(results).to_contain_text("Posted")
    assert page.locator("main").evaluate("main => main.scrollWidth <= main.clientWidth")
    results.get_by_role("link").click()
    expect(page.locator("h1")).to_have_text("Recent")
    page.get_by_role("link", name="Back").click()
    expect(age).to_have_value("posted24")
    expect(page.get_by_label("Hide closed")).to_be_checked()
    expect(page.get_by_label("Remote only")).to_be_checked()
    age.select_option("posted7")
    expect(results).to_have_count(2)
    age.select_option("seen24")
    expect(results).to_have_count(3)
    expect(results.filter(has_text="Undated")).to_have_count(1)
    page.get_by_role("button", name="Reset filters").click()
    expect(results).to_have_count(4)
    expect(page.get_by_label("Search")).to_have_value("Test Labs")
    page.get_by_role("button", name="Tracked").click()
    expect(age).to_have_count(0)
    assert "remote=" not in page.url and "age=" not in page.url


def test_sidebar_fits_laptop_heights(page):
    for height in (720, 768, 840, 900, 920):
        page.set_viewport_size({"width": 1280, "height": height})
        assert page.locator("#nav").evaluate("nav => nav.scrollHeight <= nav.clientHeight"), height


def test_save_review_and_remove_a_search_on_mobile(page, home, client):
    page.set_viewport_size({"width": 320, "height": 720})
    jobs = page.locator('#nav a[href="#/jobs"]')
    jobs.click()
    page.get_by_role("button", name="All jobs").click()
    page.get_by_label("Search").fill("Engineer")
    page.get_by_label("Remote only").check()
    page.get_by_label("Hide closed").check()
    page.get_by_label("Status").select_option("new")
    results = page.locator(".job-results li")
    expect(results).to_have_count(2)
    page.get_by_role("button", name="Save search").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Name").fill("Remote roles")
    dialog.get_by_role("button", name="Save", exact=True).click()
    selector = page.get_by_label("Choose saved filters")
    expect(selector).to_have_value("1")
    expect(page.locator(".saved-searches")).to_contain_text("No new matches")
    assert "view=1" in page.url and "Engineer" not in page.url
    now = datetime.now(timezone.utc)
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([
            Job("demo", "1", "Cloud Engineer", "Lab", "https://example.org/1", remote=True),
            Job("demo", "2", "Cloud Engineer", "Lab", "https://example.org/2", remote=False),
        ], now)
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(jobs).to_have_attribute("data-count", "1")
    expect(page.get_by_role("link", name="View 1 new")).to_be_visible()
    page.get_by_role("button", name="Tracked").click()
    page.get_by_role("link", name="Remote roles").click()
    expect(results).to_have_count(1)
    expect(results).to_contain_text("Cloud Engineer")
    expect(page.get_by_label("Remote only")).to_be_checked()
    assert page.locator("main").evaluate("main => main.scrollWidth <= main.clientWidth")
    results.get_by_role("link").click()
    expect(page.locator("h1")).to_have_text("Cloud Engineer")
    assert client.get("/api/jobs/searches")["searches"][0]["new"] == 1
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("demo", "3", "Backend Engineer", "Lab", "https://example.org/3", remote=True)], now)
    page.get_by_role("link", name="Back").click()
    expect(results).to_have_count(1)
    expect(results).to_contain_text("Cloud Engineer")
    page.get_by_role("button", name="Mark all seen").click()
    expect(results).to_have_count(4)
    page.get_by_role("link", name="View 1 new").click()
    expect(results).to_have_count(1)
    expect(results).to_contain_text("Backend Engineer")
    page.get_by_role("button", name="Mark all seen").click()
    expect(jobs).not_to_have_attribute("data-count", "1")
    expect(results).to_have_count(4)
    page.get_by_label("Search").fill("Acme")
    expect(results).to_have_count(1)
    expect(selector).to_have_value("")
    selector.select_option("1")
    expect(results).to_have_count(4)
    page.get_by_role("button", name="Remove search").click()
    dialog.get_by_role("button", name="Remove", exact=True).click()
    expect(selector).to_have_count(0)
    expect(results).to_have_count(6)
    assert client.get("/api/jobs/searches") == {"searches": []}
