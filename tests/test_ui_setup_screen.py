"""The setup in a real browser, on a data folder of a new user. Skipped without Playwright or Microsoft Edge."""

import re
import shutil
from pathlib import Path

import pytest
import yaml

from hirejutsu.config import template
from uiclient import AppClient

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

# Milliseconds a page may take to show something, with room for a busy PC.
TIMEOUT = 20000
expect.set_options(timeout=TIMEOUT)
FIXTURES = Path(__file__).parent / "fixtures"
RESUME = """Asha Rao
asha@example.com | +91 98765 43210 | linkedin.com/in/asha-rao
Backend Engineer

Experience
Backend Engineer, Acme, 2019 - 2024
- Built Django services in Python on AWS
- Ran PostgreSQL and Redis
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
    """The data folder of a new user, with nothing in it yet."""
    folder = tmp_path / "data"
    folder.mkdir()
    return folder


@pytest.fixture
def resume(tmp_path):
    """A resume somewhere else on the computer, for the setup to read."""
    path = tmp_path / "Asha Rao CV.txt"
    path.write_text(RESUME, encoding="utf-8")
    return path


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
    """The app, opened the way its window opens it. Nothing but the app itself may load."""
    context = browser.new_context()
    context.set_default_timeout(TIMEOUT)
    app = f"http://127.0.0.1:{client.server.port}/"
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(app) else route.abort())
    page = context.new_page()
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda message: problems.append(message.text) if message.type == "error" else None)
    page.goto(client.server.start_url)
    page.wait_for_selector(".screen > *")
    yield page
    context.close()
    assert problems == []


def step(page, name: str = "") -> None:
    """Show a step of the setup, by its name in the address."""
    page.goto(page.url.split("#")[0] + (f"#/setup?step={name}" if name else "#/setup"))
    expect(page.locator("h1")).to_have_text("Set up hirejutsu")


def current(page):
    return page.locator('.steps [aria-current="step"]')


def texts(page, selector: str) -> list[str]:
    return [text.strip() for text in page.locator(selector).all_inner_texts()]



def test_a_new_user_opens_on_the_setup(page, client):
    expect(page.locator("h1")).to_have_text("Set up hirejutsu")
    assert page.url == f"http://127.0.0.1:{client.server.port}/#/setup"


def test_a_config_whose_resume_is_not_there_opens_on_the_setup_too(page, home, client):
    # As setup.bat leaves the data folder.
    (home / "config.yaml").write_text(template(), encoding="utf-8")
    page.goto(client.server.start_url)
    expect(page.locator("h1")).to_have_text("Set up hirejutsu")
    (home / "resume.pdf").write_bytes((FIXTURES / "resume.pdf").read_bytes())
    with page.expect_response(lambda response: response.url.endswith("/api/setup")):
        page.goto(client.server.start_url)
    expect(page.locator("h1")).to_have_text("Today")
    assert page.url.endswith("#/today")


def test_choosing_your_resume_shows_what_was_read_from_it(page, home, resume):
    step(page)
    assert texts(page, ".steps li") == ["Your resume", "What you are looking for", "Your details", "Your first picks"]
    expect(current(page)).to_have_text("Your resume")
    expect(page.locator(".head .sub")).to_have_text("Step 1 of 4")
    expect(page.locator(".card code")).to_have_text(str(home))
    following = page.get_by_role("button", name="Next")
    expect(following).to_be_disabled()
    page.locator("input[type=file]").set_input_files(str(resume))
    expect(page.locator(".read strong")).to_have_text("Read Asha Rao CV.txt")
    assert texts(page, ".read dd") == ["Backend Development, Django, Python, AWS, PostgreSQL, Redis",
                                       "Backend Engineer", "5"]
    expect(following).to_be_focused()
    assert (home / "Asha Rao CV.txt").read_bytes() == resume.read_bytes()
    config = (home / "config.yaml").read_text(encoding="utf-8")
    assert config == template().replace("resume: resume.pdf", "resume: Asha Rao CV.txt")
    following.click()
    expect(current(page)).to_have_text("What you are looking for")
    assert page.url.endswith("#/setup?step=search")


def test_drop_one_resume_at_a_time_in_a_narrow_window(page, home):
    page.set_viewport_size({"width": 320, "height": 800})
    step(page)
    drop = page.locator(".resume-drop")
    assert page.locator("main").evaluate("main => main.scrollWidth === main.clientWidth")

    def drop_files(names):
        drop.evaluate("""(box, [names, text]) => {
            const dataTransfer = new DataTransfer();
            for (const name of names) dataTransfer.items.add(new File([text], name));
            box.dispatchEvent(new DragEvent("drop", { dataTransfer, bubbles: true, cancelable: true }));
        }""", [names, RESUME])

    drop_files(["one.txt", "two.txt"])
    expect(page.get_by_role("alert")).to_have_text("Drop one resume at a time.")
    assert not (home / "one.txt").exists()
    drop_files(["Asha.txt"])
    expect(page.locator(".read strong")).to_have_text("Read Asha.txt")
    expect(page.get_by_role("button", name="Next")).to_be_focused()
    assert (home / "Asha.txt").read_text(encoding="utf-8") == RESUME
    drop_files(["invalid.exe"])
    expect(page.get_by_role("alert")).to_contain_text("Choose a .pdf")
    expect(page.get_by_role("button", name="Next")).to_be_enabled()


def test_a_file_hirejutsu_can_not_read_says_why_and_is_not_kept(page, home, tmp_path, problems):
    step(page)
    picker = page.locator("input[type=file]")
    (tmp_path / "cv.exe").write_bytes(b"MZ")
    picker.set_input_files(str(tmp_path / "cv.exe"))
    wrong = page.locator(".card .wrong").first
    expect(wrong).to_have_text("Choose a .pdf, .docx, .txt or .md file")
    (tmp_path / "cv.docx").write_bytes(b"not a document")
    picker.set_input_files(str(tmp_path / "cv.docx"))
    expect(wrong).to_have_text("Cannot read cv.docx: it is not a valid .docx file.")
    expect(page.get_by_role("button", name="Next")).to_be_disabled()
    assert sorted(path.name for path in home.iterdir()) == ["hirejutsu.db"]
    # The browser notes the answer 400 itself.
    problems.clear()


def test_a_different_file_of_the_same_name_is_replaced_only_when_you_say_so(page, home, resume):
    (home / "Asha Rao CV.txt").write_bytes(b"An older resume\nPython\n")
    step(page)
    picker = page.locator("input[type=file]")
    picker.set_input_files(str(resume))
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("h2")).to_have_text("Replace Asha Rao CV.txt?")
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_have_count(0)
    # Cancel closes the dialog before its close handler re-enables the file picker.
    expect(page.get_by_role("button", name="Choose your resume")).to_be_enabled()
    assert (home / "Asha Rao CV.txt").read_bytes() == b"An older resume\nPython\n"
    picker.set_input_files(str(resume))
    dialog.get_by_role("button", name="Replace").click()
    expect(page.locator(".read strong")).to_have_text("Read Asha Rao CV.txt")
    assert (home / "Asha Rao CV.txt").read_bytes() == resume.read_bytes()


def test_what_you_are_looking_for_starts_the_config(page, home):
    step(page, "search")
    expect(current(page)).to_have_text("What you are looking for")
    expect(page.locator(".card > h2")).to_have_text("What you are looking for")
    page.get_by_label("Target titles").fill("Backend Engineer, Data Engineer")
    page.get_by_label("Places").fill("remote, Pune")
    page.get_by_label("Remote jobs open to").fill("India, APAC")
    page.get_by_role("button", name="Next").click()
    expect(current(page)).to_have_text("Your details")
    config = yaml.safe_load((home / "config.yaml").read_text(encoding="utf-8"))
    assert (config["profile"]["titles"], config["profile"]["locations"], config["ranking"]["remote_from"]) == (
        ["Backend Engineer", "Data Engineer"], ["remote", "Pune"], ["India", "APAC"])


def test_what_is_wrong_in_a_step_shows_next_to_it(page, home):
    step(page, "search")
    page.get_by_label("Years of experience").fill("many")
    page.get_by_role("button", name="Next").click()
    years = page.get_by_label("Years of experience")
    expect(years).to_be_focused()
    expect(years).to_have_accessible_description(re.compile(r"Enter a number from 0 to 60, or leave it empty$"))
    assert page.url.endswith("#/setup?step=search")
    assert not (home / "config.yaml").exists()


def test_your_details_start_from_your_resume(page, home, resume):
    shutil.copy(resume, home / "resume.txt")
    (home / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    step(page, "details")
    expect(page.get_by_label("First name")).to_have_value("Asha")
    expect(page.get_by_label("Email")).to_have_value("asha@example.com")
    expect(page.get_by_label("LinkedIn")).to_have_value("https://www.linkedin.com/in/asha-rao")
    page.get_by_label("Last name").fill("Rao Sharma")
    page.get_by_role("button", name="Next").click()
    expect(current(page)).to_have_text("Your first picks")
    details = yaml.safe_load((home / "applicant.yaml").read_text(encoding="utf-8"))
    assert (details["first_name"], details["last_name"], details["email"], details["phone"]) == (
        "Asha", "Rao Sharma", "asha@example.com", "9876543210")
    assert details["links"]["linkedin"] == "https://www.linkedin.com/in/asha-rao"


def test_the_last_step_says_how_to_get_the_first_picks(page):
    step(page, "done")
    expect(page.locator(".card").get_by_role("link", name="Schedule")).to_have_attribute("href", "#/schedule")
    page.get_by_role("button", name="Go to Run").click()
    expect(page.locator("h1")).to_have_text("Run")


def test_back_goes_to_the_step_before(page):
    step(page, "details")
    page.get_by_role("button", name="Back").click()
    expect(current(page)).to_have_text("What you are looking for")
    page.get_by_role("button", name="Back").click()
    expect(current(page)).to_have_text("Your resume")
    assert page.url.endswith("#/setup")


def test_setup_keeps_edits_on_cancel_and_resumes_after_reopening(page, resume, client):
    page.locator("input[type=file]").set_input_files(str(resume))
    expect(page.locator(".read")).to_contain_text("PDF or DOCX")
    page.goto(client.server.start_url)
    expect(current(page)).to_have_text("What you are looking for")
    titles = page.get_by_label("Target titles")
    titles.fill("Data Engineer")
    page.get_by_role("button", name="Back").click()
    dialog = page.get_by_role("dialog", name="Discard unsaved changes?")
    dialog.get_by_role("button", name="Cancel").click()
    expect(titles).to_have_value("Data Engineer")
    expect(page).to_have_url(re.compile("step=search$"))
    page.get_by_role("button", name="Next").click()
    expect(current(page)).to_have_text("Your details")
    expect(page.get_by_label("Email")).to_have_value("asha@example.com")
    page.get_by_role("link", name="Today").click()
    expect(page.locator("h1")).to_have_text("Today")
    page.get_by_role("link", name="Resume setup").click()
    expect(current(page)).to_have_text("Your details")
    page.goto(client.server.start_url)
    expect(current(page)).to_have_text("Your details")
    page.get_by_role("button", name="Next").click()
    expect(current(page)).to_have_text("Your first picks")
    expect(page.get_by_role("link", name="Resume setup")).to_have_count(0)
    page.goto(client.server.start_url)
    expect(page.locator("h1")).to_have_text("Today")


def test_in_a_narrow_window_the_setup_fits_its_width(page):
    page.set_viewport_size({"width": 430, "height": 800})
    step(page, "search")
    expect(page.get_by_label("Target titles")).to_be_visible()
    assert page.evaluate("document.querySelector('main').scrollWidth - document.querySelector('main').clientWidth") == 0
