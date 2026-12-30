"""The browser window that application forms are filled in, driven by Playwright.

Playwright comes with the optional workday extra, so it is imported only when a window opens.
"""

import re
from contextlib import contextmanager
from functools import cache
from importlib import resources

from .errors import HirejutsuError
from .forms import Field, WindowClosed, best_option, place_option
from .workday import job_identity, require_applicant, require_job

CHANNELS = {"msedge": "msedge", "chrome": "chrome", "chromium": None}
NAMES = {"msedge": "Microsoft Edge", "chrome": "Google Chrome", "chromium": "Chromium"}
# Milliseconds a click or a key press may take before it counts as failed.
TIMEOUT = 5000
# Milliseconds a job page may take to open.
PAGE_TIMEOUT = 60000
# Seconds the options of a dropdown may take to show. A slow page or a busy PC can need a few.
OPTIONS_WAIT = 5
# Seconds Lever may take to read an uploaded resume.
READ_WAIT = 30


def playwright():
    """Playwright's sync API."""
    try:
        from playwright import sync_api
    except ImportError as exc:
        raise HirejutsuError('Playwright is not installed. Run: pip install -e ".[workday]"') from exc
    return sync_api


@contextmanager
def open_window(settings: dict, headless: bool = False, form: bool = False):
    """A browser window with a profile of its own, as a WorkdayPage or with form as a FormPage. It closes after."""
    api = playwright()
    with api.sync_playwright() as driver:
        try:
            context = driver.chromium.launch_persistent_context(
                str(settings["profile_folder"]),
                channel=CHANNELS[settings["browser"]],
                headless=headless,
                no_viewport=True,
                args=["--start-maximized"],
            )
        except api.Error as exc:
            raise HirejutsuError(launch_error(settings["browser"], exc)) from exc
        context.set_default_timeout(TIMEOUT)
        try:
            yield (FormPage if form else WorkdayPage)(context, api.Error)
        finally:
            try:
                context.close()
            except api.Error:
                pass


def launch_error(browser: str, exc: Exception) -> str:
    """What to say when the browser does not start."""
    if browser == "chromium" and "playwright install" in str(exc):
        return "Playwright's Chromium is not installed. Run: playwright install chromium"
    return f"Cannot open {NAMES[browser]}: {first_line(exc)}"


def first_line(exc: Exception) -> str:
    """The first line of a Playwright error, without the call that failed, which it starts with."""
    return (str(exc).strip().splitlines() or [type(exc).__name__])[0].split(": ", 1)[-1]


@cache
def script(name: str) -> str:
    """A script in the data folder, like workday.js, which reads the page from the inside."""
    return resources.files("hirejutsu").joinpath("data", name).read_text(encoding="utf-8")


class Tab:
    """The open tab of the window, and what every page object does with it."""

    # The script in the data folder that reads the page.
    reader = ""

    def __init__(self, context, error: type):
        self.context = context
        # Playwright's error class, raised when the page changes or closes under a call.
        self.error = error

    @property
    def tab(self):
        """The newest open tab, as the job site may open the application in a new one."""
        tabs = [tab for tab in self.context.pages if not tab.is_closed()]
        if not tabs:
            raise WindowClosed
        return tabs[-1]

    @property
    def url(self) -> str:
        return self.tab.url

    def goto(self, url: str) -> None:
        try:
            self.tab.goto(url, timeout=PAGE_TIMEOUT)
        except self.error as exc:
            raise HirejutsuError(f"Cannot open {url}: {first_line(exc)}") from exc

    def wait(self, seconds: float) -> None:
        self.call(lambda tab: tab.wait_for_timeout(seconds * 1000))

    def until(self, check, seconds: float):
        """The first true result of check, looking every quarter of a second for at most seconds."""
        for _ in range(int(seconds * 4)):
            result = check()
            if result:
                return result
            self.wait(0.25)
        return check()

    def run(self, action: str, argument=None):
        """One action of the reader. None while the page is changing, as when the next step loads."""
        return self.call(lambda tab: tab.evaluate(script(self.reader), [action, argument]))

    def call(self, do):
        """do(tab), or None when Playwright fails. Raises WindowClosed once the window is gone."""
        tab = self.tab
        try:
            return do(tab)
        except self.error:
            if tab.is_closed():
                raise WindowClosed from None
            return None


class WorkdayPage(Tab):
    """The open Workday tab, as the page object workday.py fills."""

    reader = "workday.js"
    expected_job = ""
    expected_applicant = None

    def goto(self, url: str) -> None:
        self.expected_job = job_identity(url)
        self.expected_applicant = None
        super().goto(url)

    @property
    def input_tab(self):
        """Sign-in can open another tab. Only write to the selected hosted job."""
        tab = self.tab
        if self.expected_job:
            require_job(tab.url, self.expected_job)
        if self.expected_applicant is not None:
            # A popup can redraw the form between opening the menu and choosing a value.
            require_applicant(self.fields(snapshot=True), self.expected_applicant)
            if tab is not self.tab:
                raise HirejutsuError("The Workday tab changed. Filling stopped.")
            if self.expected_job:
                require_job(tab.url, self.expected_job)
        return tab

    def step(self) -> str:
        return self.run("step") or ""

    def fields(self, *, snapshot: bool = False) -> list[Field]:
        rows = self.run("fields", snapshot)
        if snapshot and rows is None:
            raise HirejutsuError("Could not check the Workday account. Filling stopped.")
        return [Field(**{**row, "ids": tuple(row["ids"]), "options": tuple(row["options"])}) for row in rows or []]

    def fill(self, field: Field, value: str) -> bool:
        """Put value in a field the way a person would. False when the page did not take it."""
        box = self.input_tab.locator(f'[data-hirejutsu-field="{field.ref}"]')
        if field.kind in ("radio", "checkbox", "checkboxes"):
            return bool(self.call(lambda tab: self.click_choice(field, value)))
        fillers = {
            "text": self.type_text,
            "textarea": self.type_text,
            "select": self.choose,
            "prompt": self.search,
            "date": self.type_date,
            "file": self.upload,
        }
        filler = fillers.get(field.kind)
        return bool(filler and self.call(lambda tab: filler(box, value)))

    def add(self, section: str) -> bool:
        """Click the Add button of a section and wait for its new entry."""
        before = self.run("add", section)
        if before is None or before < 0:
            return False
        return bool(self.call(lambda tab: self.click_add(section, before)))

    def click_add(self, section: str, before: int) -> bool:
        self.input_tab.locator("[data-hirejutsu-add]").click()
        return bool(self.until(lambda: (self.run("entries", section) or 0) > before, 5))

    def type_text(self, box, value: str) -> bool:
        control = box.locator('textarea, input:not([type="hidden"])').first
        control.fill(value)
        # Workday keeps what was typed once the field loses focus.
        control.blur()
        return True

    def choose(self, box, value: str) -> bool:
        """Open a dropdown and click the option that is the value."""
        box.locator('button[aria-haspopup="listbox"]').first.click()
        index = self.option(value, "select")
        if index is None:
            # Long lists only draw the options near the top, and typing jumps to the others.
            self.input_tab.keyboard.type(value)
            index = self.option(value, "select")
        if index is None:
            self.input_tab.keyboard.press("Escape")
            return False
        self.input_tab.locator(f'[data-hirejutsu-option="{index}"]').click()
        return True

    def search(self, box, value: str) -> bool:
        """Type into a search box, press Enter and click the result that is the value."""
        picked = box.locator('[data-automation-id="selectedItem"]')
        before = picked.count()
        query = box.locator('input:not([type="hidden"])').first
        # The search looks for words, so "India (+91)" is looked up as India.
        query.fill(re.sub(r"\s*\(.*?\)", "", value).strip() or value)
        query.press("Enter")
        index = self.option(value, "prompt")
        # On some pages Enter alone picks the only result.
        if index is not None and picked.count() == before:
            self.input_tab.locator(f'[data-hirejutsu-option="{index}"]').click()
        query.press("Escape")
        return picked.count() > before

    def type_date(self, box, value: str) -> bool:
        """Type the month and year of an MM/YYYY or YYYY date into the parts the field has."""
        month, _, year = value.rpartition("/")
        typed = False
        for part, digits in (("Month", month), ("Year", year)):
            control = box.locator(f'[data-automation-id="dateSection{part}-input"]')
            if digits and control.count():
                control.first.focus()
                self.input_tab.keyboard.type(digits)
                control.first.blur()
                typed = True
        return typed

    def upload(self, box, value: str) -> bool:
        box.locator('input[type="file"]').first.set_input_files(value)
        return True

    def option(self, value: str, kind: str) -> int | None:
        """The index of the shown option that is the value, once the list shows."""
        return best_option(value, self.until(lambda: self.run("options", kind), OPTIONS_WAIT) or [])

    def click_choice(self, field: Field, value: str) -> bool:
        """Click the radio button or check box that is the value. A lone check box is ticked."""
        labels = self.run("choices", field.ref) or []
        index = 0 if field.kind == "checkbox" else best_option(value, labels)
        if not labels or index is None:
            return False
        self.input_tab.locator(f'[data-hirejutsu-choice="{index}"]').click()
        return True


class FormPage(Tab):
    """The open tab of a Greenhouse, Lever or Ashby form, as the page object fill.py fills.

    The form can be in a frame, as on a company's careers page that shows a Greenhouse form.
    """

    reader = "forms.js"

    def __init__(self, context, error: type):
        super().__init__(context, error)
        # The frame the form was last found in.
        self.frame = None

    def fields(self) -> list[Field]:
        rows = self.call(self.find_form) or []
        return [Field(**{**row, "ids": tuple(row["ids"]), "options": tuple(row["options"])}) for row in rows]

    def find_form(self, tab) -> list[dict]:
        """The fields of the first frame with a form, the page itself first, and keep that frame."""
        for frame in tab.frames:
            try:
                rows = frame.evaluate(script(self.reader), ["fields", None])
            except self.error:
                # A frame that is loading or gone, as ads and trackers on a company's page often are.
                continue
            if rows:
                self.frame = frame
                return rows
        return []

    def fill(self, field: Field, value: str) -> bool:
        """Put value in a field the way a person would. False when the page did not take it."""
        if field.kind in ("radio", "checkbox", "checkboxes"):
            return bool(self.call(lambda tab: self.click_choice(field, value)))
        fillers = {"text": self.type_text, "textarea": self.type_text, "select": self.choose, "file": self.upload}
        filler = fillers.get(field.kind)
        return bool(filler and self.call(lambda tab: filler(self.control("control", field.ref), field, value)))

    def control(self, kind: str, index: int):
        """The control marked by the form reader."""
        return self.frame.locator(f'[data-hirejutsu-{kind}="{index}"]')

    def upload(self, control, field: Field, value: str) -> bool:
        control.set_input_files(value)
        # Lever reads a resume and then fills in every field not yet touched, so the rest waits for it.
        self.until(lambda: not self.run("busy"), READ_WAIT)
        return True

    def type_text(self, control, field: Field, value: str) -> bool:
        control.fill(value)
        # Lever only keeps what was typed, over what it reads in a resume, once the field loses focus.
        self.blur(control)
        return True

    def blur(self, control) -> None:
        control.blur()

    def type_search(self, control, value: str) -> None:
        control.press_sequentially(value)

    def choose(self, control, field: Field, value: str) -> bool:
        """Pick the option that is the value, in a dropdown or in a box that lists options as you type."""
        if not field.options:
            return self.search(control, field, value)
        index = best_option(value, list(field.options))
        if index is None:
            return False
        control.select_option(label=field.options[index])
        return True

    def search(self, control, field: Field, value: str) -> bool:
        """Type into a box that lists matching options as you type, and click the one that is the value."""
        # Key by key, as Lever looks places up on each key. Only the first part, so a place is found by its city.
        self.type_search(control, re.split(r"[,(]", value)[0].strip() or value)
        picked = False
        try:
            options = self.listed(field)
            index = best_option(value, options)
            if index is None:
                # A list can name a place with more parts than you gave, like its state.
                index = place_option(value, options)
            if index is not None:
                self.control("option", index).click()
                picked = True
            return picked
        finally:
            # Without a pick nothing typed stays behind. The box closes its list once it loses focus.
            if not picked:
                control.fill("")
            self.blur(control)

    def listed(self, field: Field) -> list[str]:
        """The options the box of a field lists, once they stop changing. A list is drawn again as its options load."""
        last = None
        for _ in range(int(OPTIONS_WAIT * 4)):
            options = self.run("options", field.ref) or []
            if options and options == last:
                return options
            last = options
            self.tab.wait_for_timeout(250)
        return []

    def click_choice(self, field: Field, value: str) -> bool:
        """Click the radio button, check box or yes or no button that is the value."""
        index = best_option(value, self.run("choices", field.ref) or [])
        if index is None:
            return False
        self.control("choice", index).click()
        return True

    def run(self, action: str, argument=None):
        """One action of forms.js in the frame of the form. None while the page is changing."""
        return self.call(lambda tab: (self.frame or tab.main_frame).evaluate(script(self.reader), [action, argument]))
