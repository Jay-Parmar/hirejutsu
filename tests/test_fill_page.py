from types import SimpleNamespace

from hirejutsu import browser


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
