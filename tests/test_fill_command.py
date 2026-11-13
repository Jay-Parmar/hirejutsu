import sys
from contextlib import contextmanager

from fakes import FakePage
from hirejutsu import browser
from hirejutsu.cli import main
from hirejutsu.forms import Field, WindowClosed

DETAILS = "first_name: Asha\nlast_name: Rao\nemail: asha@example.com\nphone: 9876543210\n"
LEVER = "https://jobs.lever.co/acme/9a746e68-0858-4190-9144-54b19a2cbf2c"


class FakeForm(FakePage):
    """Stands in for the tab of a one-page form, which shows after some looks. The window closes after some waits."""

    def __init__(self, fields=(), shows_after=0, open_for=8):
        super().__init__(fields)
        self.looks = 0
        self.shows_after = shows_after
        self.open_for = open_for

    def fields(self):
        self.looks += 1
        return super().fields() if self.looks > self.shows_after else []

    def wait(self, seconds: float) -> None:
        self.open_for -= 1
        if self.open_for < 0:
            raise WindowClosed
        self.waited += seconds


def lever(**window):
    """A Lever form with a name, an email and a question."""
    fields = [
        Field(1, ("name",), "Full name", required=True),
        Field(2, ("email",), "Email", required=True),
        Field(3, ("cards[a][field0]",), "Why Acme?", "textarea", required=True),
    ]
    return FakeForm(fields, **window)


def make_home(tmp_path):
    (tmp_path / "applicant.yaml").write_text(DETAILS, encoding="utf-8")
    return str(tmp_path)


def fake_window(monkeypatch, page):
    """Opens page instead of a browser, and returns how each window was opened."""
    opened = []

    @contextmanager
    def open_window(settings, headless=False, form=False):
        opened.append((settings, form))
        yield page

    monkeypatch.setattr(browser, "open_window", open_window)
    return opened


def test_a_link_is_opened_on_its_form_and_the_form_filled(tmp_path, capsys, monkeypatch):
    page = lever()
    opened = fake_window(monkeypatch, page)
    assert main(["--home", make_home(tmp_path), "fill", "jobs.lever.co/acme/9a746e68-0858-4190-9144-54b19a2cbf2c"]) == 0
    out = capsys.readouterr().out
    assert page.url == f"{LEVER}/apply"
    assert (opened[0][0]["profile_folder"], opened[0][1]) == (tmp_path.resolve() / "browser", True)
    assert f"Opening {LEVER}/apply in Microsoft Edge." in out
    assert "Lever form: filled 2 fields" in out
    assert "Full name: Asha Rao" in out
    assert "Left for you: Why Acme? (required)" in out
    assert "Check the form, fill in the rest and submit it yourself." in out
    assert "hirejutsu stops when you close the window." in out


def test_the_form_is_filled_once_it_shows(tmp_path, capsys, monkeypatch):
    page = lever(shows_after=3)
    fake_window(monkeypatch, page)
    assert main(["--home", make_home(tmp_path), "fill", LEVER]) == 0
    assert page.value(1) == "Asha Rao"
    assert "hirejutsu fills the Lever form when it shows." in capsys.readouterr().out


def test_closing_the_window_before_the_form_shows(tmp_path, capsys, monkeypatch):
    page = lever(shows_after=10, open_for=3)
    fake_window(monkeypatch, page)
    assert main(["--home", make_home(tmp_path), "fill", LEVER]) == 0
    assert page.value(1) == ""
    assert "The window was closed before the form showed, so nothing was filled." in capsys.readouterr().out


def test_a_link_that_is_no_form_hirejutsu_fills_is_refused(tmp_path, capsys, monkeypatch):
    opened = fake_window(monkeypatch, lever())
    assert main(["--home", make_home(tmp_path), "fill", "https://www.linkedin.com/jobs/view/123"]) == 2
    assert "not a job on Greenhouse, Lever or Ashby" in capsys.readouterr().out
    assert opened == []


def test_fill_needs_applicant_details(tmp_path, capsys, monkeypatch):
    fake_window(monkeypatch, lever())
    assert main(["--home", str(tmp_path), "fill", LEVER]) == 1
    assert "hirejutsu applicant --edit" in capsys.readouterr().out


def test_without_playwright_you_are_told_how_to_get_it(tmp_path, capsys, monkeypatch):
    monkeypatch.setitem(sys.modules, "playwright", None)
    assert main(["--home", make_home(tmp_path), "fill", LEVER]) == 2
    assert 'pip install -e ".[workday]"' in capsys.readouterr().out
