"""The Settings screen in a real browser, on a test data folder. Skipped without Playwright or Microsoft Edge."""

import pytest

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
                                         "Notifications", "Recruiter emails and referrals"]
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
    page.get_by_role("button", name="Save").click()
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
    page.get_by_role("button", name="Save").click()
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
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".toast").last).to_have_text("Saved")
    expect(page.locator(".field .wrong:not(:empty)")).to_have_count(0)


def test_saving_with_nothing_changed_says_so(page, home):
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".toast span")).to_have_text("Nothing to save")
    assert saved(home) == CONFIG


def test_in_a_narrow_window_the_settings_fit_its_width(page):
    page.set_viewport_size({"width": 430, "height": 800})
    expect(page.get_by_label("Target titles")).to_be_visible()
    width = page.evaluate("document.querySelector('main').scrollWidth - document.querySelector('main').clientWidth")
    assert width == 0
    box = page.get_by_label("Target titles").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 430
