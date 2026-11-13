from types import SimpleNamespace

from hirejutsu import browser
from hirejutsu.forms import Field


class FakeError(Exception):
    pass


class FakeFrame:
    """A frame that answers the reader with rows, or fails like a frame that is loading or gone."""

    def __init__(self, rows=None):
        self.rows = rows

    def evaluate(self, script, arguments):
        if self.rows is None:
            raise FakeError("Execution context was destroyed")
        return self.rows


def form_page(*frames):
    tab = SimpleNamespace(frames=list(frames), is_closed=lambda: False)
    return browser.FormPage(SimpleNamespace(pages=[tab]), FakeError)


ROW = {
    "ref": 0, "ids": ["first_name"], "label": "First Name", "kind": "text", "value": "", "required": True,
    "section": "", "entry": 0, "options": [],
}


def test_the_form_is_looked_for_in_the_page_and_then_in_its_frames():
    framed = FakeFrame([ROW])
    page = form_page(FakeFrame([]), FakeFrame([]), framed)
    assert [field.ids for field in page.fields()] == [("first_name",)]
    assert page.frame is framed


def test_a_frame_that_cannot_be_read_is_passed_over():
    framed = FakeFrame([ROW])
    page = form_page(FakeFrame([]), FakeFrame(None), framed)
    assert [field.label for field in page.fields()] == ["First Name"]
    assert page.frame is framed


def test_a_page_without_a_form_has_no_fields():
    assert form_page(FakeFrame([]), FakeFrame(None)).fields() == []


class FakeControl:
    """A box to type in, which records what was done to it."""

    def __init__(self):
        self.done = []

    def press_sequentially(self, text):
        self.done.append(f"type {text}")

    def fill(self, text):
        self.done.append(f"fill {text!r}")

    def blur(self):
        self.done.append("blur")


def searching(options):
    """A page whose open list shows these options."""
    frame = FakeFrame(options)
    frame.locator = lambda selector: SimpleNamespace(click=lambda: frame.clicked.append(selector))
    frame.clicked = []
    tab = SimpleNamespace(frames=[frame], is_closed=lambda: False, wait_for_timeout=lambda milliseconds: None)
    page = browser.FormPage(SimpleNamespace(pages=[tab]), FakeError)
    page.frame = frame
    return page


def test_what_was_typed_is_cleared_when_the_list_has_no_match():
    page, control = searching(["Male", "Female"]), FakeControl()
    assert page.search(control, Field(0), "Nonbinary") is False
    assert control.done == ["type Nonbinary", "fill ''", "blur"]
    assert page.frame.clicked == []


def test_a_picked_option_is_kept_when_the_box_is_left():
    page, control = searching(["Pune, Maharashtra, India"]), FakeControl()
    assert page.search(control, Field(0), "Pune, India") is True
    assert control.done == ["type Pune", "blur"]
    assert page.frame.clicked == ['[data-hirejutsu-option="0"]']
