"""The Your details screen in a real browser, on a test data folder. Skipped without Playwright or Microsoft Edge."""

import queue

import pytest
import yaml

from hirejutsu.ui.api import details
from uiclient import AppClient

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

# Milliseconds a page may take to show something, with room for a busy PC.
TIMEOUT = 20000
expect.set_options(timeout=TIMEOUT)
RESUME = "Asha Rao\nasha@example.com | +91 98765 43210\nBackend Engineer\n"
DETAILS = """\
# Mine
first_name: Asha
last_name: Rao
email: asha@example.com
phone: "9876543210"
phone_code: "+91"
links:
  github: https://github.com/asha
work:
  - title: Backend Engineer
    company: Acme
    start: 2021-04
education:
  - school: Pune University
    degree: B.E.
answers:
  notice_period: 30 days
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
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    (tmp_path / "applicant.yaml").write_text(DETAILS, encoding="utf-8")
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
    """The app on Your details, opened the way its window opens it. Nothing but the app itself may load."""
    context = browser.new_context()
    context.set_default_timeout(TIMEOUT)
    app = f"http://127.0.0.1:{client.server.port}/"
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(app) else route.abort())
    page = context.new_page()
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda message: problems.append(message.text) if message.type == "error" else None)
    page.goto(client.server.start_url)
    page.get_by_role("link", name="Your details").click()
    expect(page.locator("h1")).to_have_text("Your details")
    yield page
    context.close()
    assert problems == []


def texts(page, selector: str) -> list[str]:
    return [text.strip() for text in page.locator(selector).all_inner_texts()]


def card(page, title: str):
    return page.locator(".card").filter(has=page.get_by_role("heading", name=title, exact=True))


def saved(home) -> str:
    return (home / "applicant.yaml").read_text(encoding="utf-8")


def test_your_details_show_in_groups_with_your_jobs_and_schools(page, home):
    assert texts(page, ".card > h2") == ["You", "Address", "Links", "Answers to common questions", "Jobs", "Schools",
                                        "Confirmed answers"]
    assert texts(page, ".head .sub") == [str(home / "applicant.yaml")]
    expect(page.get_by_label("First name")).to_have_value("Asha")
    phone = page.get_by_label("Phone", exact=True)
    expect(phone).to_have_value("9876543210")
    expect(phone).to_have_accessible_description("Without the country code.")
    expect(page.get_by_label("GitHub")).to_have_value("https://github.com/asha")
    expect(page.get_by_label("Notice period")).to_have_value("30 days")
    jobs = card(page, "Jobs")
    expect(jobs.locator(".entry")).to_have_count(1)
    expect(jobs.get_by_label("Title")).to_have_value("Backend Engineer")
    expect(jobs.get_by_label("Start")).to_have_value("2021-04")
    expect(card(page, "Schools").get_by_label("Degree")).to_have_value("B.E.")


def test_save_writes_only_what_you_changed(page, home):
    page.get_by_label("City", exact=True).fill("Pune")
    page.get_by_label("LinkedIn").fill("https://www.linkedin.com/in/asha")
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".toast span")).to_have_text("Saved")
    expected = DETAILS.replace("  github: https://github.com/asha\n",
                               "  github: https://github.com/asha\n  linkedin: https://www.linkedin.com/in/asha\n")
    assert saved(home) == expected + "\naddress:\n  city: Pune\n"


def test_what_is_wrong_shows_next_to_the_detail_and_nothing_is_saved(page, home):
    page.get_by_label("Email").fill("asha at example")
    page.get_by_label("City", exact=True).fill("Pune")
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".toast.error span")).to_have_text("Nothing was saved. Fix the details marked below.")
    email = page.get_by_label("Email")
    expect(email).to_be_focused()
    expect(email).to_have_accessible_description("Enter an email address, like asha@example.com")
    assert saved(home) == DETAILS


def test_a_job_is_added_and_another_removed(page, home):
    jobs = card(page, "Jobs")
    jobs.get_by_role("button", name="Add a job").click()
    added = jobs.locator(".entry").last
    expect(added.get_by_label("Title")).to_be_focused()
    added.get_by_label("Title").fill("Developer")
    added.get_by_label("Company").fill("Globex")
    added.get_by_label("End").fill("2021-03")
    jobs.locator(".entry").first.get_by_role("button", name="Remove").click()
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".toast span")).to_have_text("Saved")
    assert yaml.safe_load(saved(home))["work"] == [
        {"title": "Developer", "company": "Globex", "location": None, "start": None, "end": "2021-03",
         "description": None},
    ]
    expect(jobs.locator(".entry")).to_have_count(1)


def test_a_job_without_what_it_needs_says_so_next_to_it(page, home):
    jobs = card(page, "Jobs")
    jobs.get_by_role("button", name="Add a job").click()
    jobs.locator(".entry").last.get_by_label("Title").fill("Developer")
    page.get_by_role("button", name="Save").click()
    company = jobs.locator(".entry").last.get_by_label("Company")
    expect(company).to_be_focused()
    expect(company).to_have_accessible_description("Add the company")
    assert saved(home) == DETAILS


def test_saving_with_nothing_changed_says_so(page, home):
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".toast span")).to_have_text("Nothing to save")
    assert saved(home) == DETAILS


def test_new_details_start_from_your_resume(page, home):
    (home / "applicant.yaml").unlink()
    page.reload()
    page.get_by_role("button", name="Start from my resume").click()
    expect(page.get_by_label("First name")).to_have_value("Asha")
    expect(page.get_by_label("Email")).to_have_value("asha@example.com")
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".toast span").last).to_have_text("Saved")
    found = yaml.safe_load(saved(home))
    assert (found["first_name"], found["last_name"], found["email"], found["phone"]) == (
        "Asha", "Rao", "asha@example.com", "9876543210")
    expect(page.get_by_role("button", name="Start from my resume")).to_have_count(0)


def test_open_applicant_yaml_opens_it_in_your_editor(page, home, monkeypatch):
    opened = queue.Queue()
    monkeypatch.setattr(details, "edit_file", opened.put)
    page.get_by_role("button", name="Open applicant.yaml").click()
    expect(page.locator(".toast span")).to_have_text("Opened applicant.yaml in your editor")
    assert opened.get(timeout=10) == home / "applicant.yaml"


def test_changes_made_in_your_editor_show_when_you_come_back(page, home):
    (home / "applicant.yaml").write_text(DETAILS.replace("first_name: Asha", "first_name: Asha R"), encoding="utf-8")
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(page.get_by_label("First name")).to_have_value("Asha R")


def test_a_job_you_removed_stays_removed_when_you_come_back(page):
    jobs = card(page, "Jobs")
    jobs.get_by_role("button", name="Remove").click()
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    page.wait_for_timeout(500)
    expect(jobs.locator(".entry")).to_have_count(0)


def test_removed_jobs_are_protected_when_navigating_with_the_palette(page, home):
    jobs = card(page, "Jobs")
    jobs.get_by_role("button", name="Remove").click()
    page.keyboard.press("Control+k")
    page.get_by_role("textbox", name="Go to").fill("settings")
    page.keyboard.press("Enter")
    page.get_by_role("dialog", name="Discard unsaved changes?").get_by_role("button", name="Cancel").click()
    page.wait_for_url("**/#/details")
    expect(jobs.locator(".entry")).to_have_count(0)
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".toast span")).to_have_text("Saved")
    page.get_by_role("link", name="Settings").click()
    expect(page.locator("h1")).to_have_text("Settings")
    assert not yaml.safe_load(saved(home)).get("work")


def test_reversing_a_list_edit_does_not_show_a_dialog(page):
    schools = card(page, "Schools")
    schools.get_by_role("button", name="Add a school").click()
    schools.locator(".entry").last.get_by_role("button", name="Remove").click()
    page.get_by_role("link", name="Settings").click()
    expect(page.locator("h1")).to_have_text("Settings")
    expect(page.get_by_role("dialog")).to_have_count(0)


def test_details_hirejutsu_can_not_use_can_be_opened_to_mend_them(page, home, monkeypatch, problems):
    opened = queue.Queue()
    monkeypatch.setattr(details, "edit_file", opened.put)
    (home / "applicant.yaml").write_text("work:\n  - {title: X, company: Y, salary: 10}\n", encoding="utf-8")
    page.reload()
    expect(page.locator(".empty h2")).to_have_text("Your details did not load")
    expect(page.locator(".empty p").first).to_contain_text("Unknown setting 'salary'")
    page.get_by_role("button", name="Open applicant.yaml").click()
    assert opened.get(timeout=10) == home / "applicant.yaml"
    # The browser notes the answer 400 itself.
    problems.clear()


def test_confirm_an_employer_answer_without_saving_the_posting_query(page):
    answers = card(page, "Confirmed answers")
    answers.get_by_role("button", name="Add an answer").click()
    board = answers.get_by_label("Employer board or posting URL")
    board.fill("https://jobs.lever.co/acme/123?ref=private")
    answers.get_by_label("Exact question").fill("Are you authorized to work in India?")
    answers.get_by_label("Country for work rights or sponsorship").fill("India")
    answers.get_by_label("Answer", exact=True).fill("Yes")
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".toast span")).to_have_text("Saved")
    expect(board).to_have_value("https://jobs.lever.co/acme")
    expect(answers.get_by_label("Answer", exact=True)).to_have_value("Yes")
