"""The Settings screen in a real browser, on a test data folder. Skipped without Playwright or Microsoft Edge."""

import queue
import re
from datetime import datetime, timezone

import pytest

from hirejutsu.models import Job
from hirejutsu.store import Store
from hirejutsu.ui.api import settings
from uiclient import AppClient

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

# Milliseconds a page may take to show something, with room for a busy PC.
TIMEOUT = 20000
expect.set_options(timeout=TIMEOUT)
RESUME = "Asha Rao\nBackend Engineer\n- Built Django services in Python on AWS\n"
CONFIG = """\
# Mine
resume: resume.txt
profile:
  titles: [Backend Engineer]  # what I want
  years: 5
ranking:
  top: 12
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
    (tmp_path / "resume.txt").write_text(RESUME, encoding="utf-8")
    (tmp_path / "config.yaml").write_text(CONFIG, encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home) as client:
        yield client


@pytest.fixture
def problems():
    """Errors of the page and its console. A test that expects some empties the list."""
    return []


@pytest.fixture
def page(browser, client, problems):
    """The app on the Settings screen, opened the way its window opens it. Nothing but the app itself may load."""
    context = browser.new_context()
    context.set_default_timeout(TIMEOUT)
    app = f"http://127.0.0.1:{client.server.port}/"
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(app) else route.abort())
    page = context.new_page()
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda message: problems.append(message.text) if message.type == "error" else None)
    page.goto(client.server.start_url)
    page.get_by_role("link", name="Settings").click()
    expect(page.locator("h1")).to_have_text("Settings")
    yield page
    context.close()
    assert problems == []


def texts(page, selector: str) -> list[str]:
    return [text.strip() for text in page.locator(selector).all_inner_texts()]


def saved(home) -> str:
    return (home / "config.yaml").read_text(encoding="utf-8")


def test_settings_show_in_groups_with_their_values_and_hints(page, home):
    assert texts(page, ".card > h2") == ["What you are looking for", "Ranking and filters", "Fresh job alerts",
                                         "Notifications", "Recruiter emails and referrals", "Saved answers"]
    expect(page.get_by_role("button", name="Forget saved answers", exact=True)).to_be_visible()
    assert texts(page, ".head .sub") == [str(home / "config.yaml")]
    expect(page.get_by_label("Target titles")).to_have_value("Backend Engineer")
    expect(page.get_by_label("Years of experience")).to_have_value("5")
    expect(page.get_by_label("Picks a day")).to_have_value("12")
    expect(page.get_by_label("Languages")).to_have_value("English")
    expect(page.get_by_label("Jobs outside your places")).to_have_value("filter")
    expect(page.get_by_label("Prefer remote jobs")).not_to_be_checked()
    expect(page.get_by_label("Target titles")).to_have_accessible_description(
        "Roles you want. Leave empty to use the titles found in your resume.")
    assert texts(page, ".card:nth-child(4) h3") == ["Email", "Telegram", "Discord", "Slack", "ntfy"]


def test_save_writes_only_what_you_changed(page, home):
    page.get_by_label("Target titles").fill("Backend Engineer, Data Engineer")
    page.get_by_label("Prefer remote jobs").check()
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator(".toast span")).to_have_text("Saved")
    expected = CONFIG.replace("[Backend Engineer]  #", "[Backend Engineer, Data Engineer]  #")
    assert saved(home) == expected.replace("  top: 12\n", "  top: 12\n  prefer_remote: true\n")
    expect(page.get_by_label("Prefer remote jobs")).to_be_checked()


def test_enter_in_a_box_saves_too(page, home):
    page.get_by_label("Picks a day").fill("15")
    page.get_by_label("Picks a day").press("Enter")
    expect(page.locator(".toast span")).to_have_text("Saved")
    assert "  top: 15\n" in saved(home)


def test_what_is_wrong_shows_next_to_the_setting_and_nothing_is_saved(page, home, problems):
    page.get_by_label("Picks a day").fill("ten")
    page.get_by_label("Lowest score", exact=True).fill("2")
    page.get_by_label("Target titles").fill("Data Engineer")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator(".toast.error span")).to_have_text("Nothing was saved. Fix the settings marked below.")
    top = page.get_by_label("Picks a day")
    expect(top).to_be_focused()
    expect(top).to_have_attribute("aria-invalid", "true")
    expect(top).to_have_accessible_description("How many jobs to pick each day. Enter a whole number from 1 to 100")
    assert texts(page, ".field .wrong:not(:empty)") == ["Enter a whole number from 1 to 100",
                                                         "Enter a number from 0 to 1"]
    assert saved(home) == CONFIG
    page.get_by_label("Picks a day").fill("10")
    page.get_by_label("Lowest score", exact=True).fill("0.5")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator(".toast").last).to_have_text("Saved")
    expect(page.locator(".field .wrong:not(:empty)")).to_have_count(0)


def test_saving_with_nothing_changed_says_so(page, home):
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator(".toast span")).to_have_text("Nothing to save")
    assert saved(home) == CONFIG


def test_in_a_narrow_window_the_settings_fit_its_width(page):
    page.set_viewport_size({"width": 430, "height": 800})
    expect(page.get_by_label("Target titles")).to_be_visible()
    width = page.evaluate("document.querySelector('main').scrollWidth - document.querySelector('main').clientWidth")
    assert width == 0
    box = page.get_by_label("Target titles").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 430


def test_a_secret_says_whether_it_is_set_and_never_shows_it(page, monkeypatch):
    monkeypatch.setenv("HIREJUTSU_SMTP_PASSWORD", "my app password")
    monkeypatch.delenv("HIREJUTSU_TELEGRAM_TOKEN", raising=False)
    page.reload()
    password = page.get_by_label("Password variable")
    expect(password).to_have_value("HIREJUTSU_SMTP_PASSWORD")
    expect(password).to_have_accessible_description(re.compile(r"^Set on this computer\. For Gmail"))
    expect(page.get_by_label("Bot token variable")).to_have_accessible_description(
        re.compile(r"^Not set on this computer\. "))
    assert "my app password" not in page.content()


def test_open_config_yaml_opens_it_in_your_editor(page, home, monkeypatch):
    opened = queue.Queue()
    monkeypatch.setattr(settings, "edit_file", opened.put)
    page.get_by_role("button", name="Open config.yaml").click()
    expect(page.locator(".toast span")).to_have_text("Opened config.yaml in your editor")
    assert opened.get(timeout=10) == home / "config.yaml"


def test_changes_made_in_your_editor_show_when_you_come_back(page, home):
    (home / "config.yaml").write_text(CONFIG.replace("top: 12", "top: 20"), encoding="utf-8")
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.get_by_label("Picks a day")).to_have_value("20")


def test_what_you_typed_stays_when_you_come_back(page, home):
    page.get_by_label("Picks a day").fill("15")
    (home / "config.yaml").write_text(CONFIG.replace("top: 12", "top: 20"), encoding="utf-8")
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    page.wait_for_timeout(500)
    expect(page.get_by_label("Picks a day")).to_have_value("15")


def test_cancel_keeps_the_form_and_discard_leaves_the_file_alone(page, home):
    picks = page.get_by_label("Picks a day")
    picks.fill("14")
    jobs = page.get_by_role("link", name="Jobs", exact=True)
    jobs.click()
    dialog = page.get_by_role("dialog", name="Discard unsaved changes?")
    dialog.get_by_role("button", name="Cancel").click()
    expect(page).to_have_url(re.compile(r"#/settings$"))
    expect(picks).to_have_value("14")
    expect(page.locator('#nav a[aria-current="page"]')).to_have_text("Settings")
    jobs.click()
    dialog.get_by_role("button", name="Discard changes").click()
    expect(page.locator("h1")).to_have_text("Jobs")
    assert saved(home) == CONFIG


def test_back_can_be_cancelled_and_saved_changes_need_no_warning(page, home):
    page.get_by_label("Prefer remote jobs").check()
    page.go_back()
    expect(page.get_by_role("dialog", name="Discard unsaved changes?")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page).to_have_url(re.compile(r"#/settings$"))
    expect(page.get_by_label("Prefer remote jobs")).to_be_checked()
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator(".toast span")).to_have_text("Saved")
    page.go_back()
    expect(page.locator("h1")).to_have_text("Today")
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert "prefer_remote: true" in saved(home)


def test_quit_warns_about_edits_and_reverting_clears_the_warning(page):
    titles = page.get_by_label("Target titles")
    titles.fill("Data Engineer")
    page.get_by_role("button", name="Quit").click()
    dialog = page.get_by_role("dialog", name="Quit hirejutsu?")
    expect(dialog).to_contain_text("Unsaved changes will be lost.")
    dialog.get_by_role("button", name="Cancel").click()
    expect(titles).to_have_value("Data Engineer")
    titles.fill("Backend Engineer")
    page.get_by_role("link", name="People").click()
    expect(page.locator("h1")).to_have_text("People")
    expect(page.get_by_role("dialog")).to_have_count(0)


def test_refresh_does_not_replace_a_change_made_while_it_was_loading(page):
    def delayed(route):
        response = route.fetch()
        page.get_by_label("Picks a day").fill("21")
        route.fulfill(response=response)

    page.route("**/api/settings", delayed, times=1)
    with page.expect_response("**/api/settings"):
        page.evaluate("window.dispatchEvent(new Event('focus'))")
    page.evaluate("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    expect(page.get_by_label("Picks a day")).to_have_value("21")


def test_save_locks_the_form_until_the_new_values_arrive(page):
    requests = []

    def during_save(route):
        requests.append(route.request.method)
        assert page.locator("main form").evaluate("form => form.inert")
        route.continue_()

    page.route("**/api/settings", during_save)
    page.get_by_label("Picks a day").fill("13")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator(".toast span")).to_have_text("Saved")
    assert requests == ["POST", "GET"]
    assert not page.locator("main form").evaluate("form => form.inert")
    expect(page.get_by_label("Picks a day")).to_have_value("13")


def test_a_config_that_can_not_be_read_can_be_opened_to_mend_it(page, home, monkeypatch, problems):
    opened = queue.Queue()
    monkeypatch.setattr(settings, "edit_file", opened.put)
    (home / "config.yaml").write_text("ranking: [top\n", encoding="utf-8")
    page.reload()
    expect(page.locator(".empty h2")).to_have_text("The settings did not load")
    expect(page.locator(".empty p").first).to_contain_text("Cannot read")
    page.get_by_role("button", name="Open config.yaml").click()
    assert opened.get(timeout=10) == home / "config.yaml"
    # The browser notes the answer 400 itself.
    problems.clear()


def test_preview_keeps_edits_and_shows_why_a_job_leaves_the_list(page, home):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("demo", "1", "Backend Engineer", "Acme", "https://example.org/1",
                               description="Python")], datetime.now(timezone.utc))
    page.set_viewport_size({"width": 430, "height": 800})
    page.get_by_label("Skip companies").fill("Acme")
    page.get_by_role("button", name="Preview picks").click()
    dialog = page.get_by_role("dialog", name="Pick preview")
    expect(dialog).to_contain_text("No longer picked (1)")
    expect(dialog).to_contain_text("#1 Backend Engineer at Acme")
    expect(dialog).to_contain_text("company matches Acme")
    assert dialog.evaluate("node => node.scrollWidth === node.clientWidth")
    dialog.get_by_role("button", name="Back to settings").click()
    expect(page.get_by_label("Skip companies")).to_have_value("Acme")
    assert saved(home) == CONFIG
    page.get_by_role("link", name="Jobs", exact=True).click()
    expect(page.get_by_role("dialog", name="Discard unsaved changes?")).to_be_visible()


def test_preview_discards_a_late_result_after_an_edit(page, home):
    def delayed(route):
        response = route.fetch()
        page.get_by_label("Picks a day").fill("10")
        route.fulfill(response=response)

    page.route("**/api/settings/preview", delayed, times=1)
    page.get_by_label("Picks a day").fill("5")
    page.get_by_role("button", name="Preview picks").click()
    expect(page.locator(".toast span")).to_have_text("Settings changed. Preview again.")
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(page.get_by_label("Picks a day")).to_have_value("10")
    assert saved(home) == CONFIG
