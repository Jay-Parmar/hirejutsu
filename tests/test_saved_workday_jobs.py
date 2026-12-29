"""A Workday posting is shared by the CLI commands, saved jobs and historical receipts."""

from contextlib import nullcontext
from datetime import date, datetime, timezone

import pytest
from docx import Document
from fakes import FakePage

from hirejutsu import browser
from hirejutsu.app import App
from hirejutsu.cli import main
from hirejutsu.commands.workday import saved_workday_job
from hirejutsu.errors import HirejutsuError
from hirejutsu.forms import Field
from hirejutsu.models import Job, Match
from hirejutsu.store import Store

NOW = datetime.now(timezone.utc)
URL = "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Engineer_JR42"
ALIAS = "https://wd5.myworkdaysite.com/en-US/recruiting/acme/External/job/Delhi/Developer_JR42/apply/applyManually"
INVALID = [
    "https://[",
    "https://acme.wd5.myworkdayjobs.com/External",
    URL.replace("https:", "http:"),
    URL.replace("https://", "https://user:private@"),
    URL.replace("myworkdayjobs.com", "myworkdayjobs.com.example.org"),
    URL.replace("myworkdayjobs.com", "myworkdayjobs.com."),
    URL.replace("acme.wd5.myworkdayjobs.com", "myworkdayjobs.com"),
    URL + "/apply/redirect",
]


@pytest.fixture
def home(tmp_path, monkeypatch):
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\nemail: asha@example.org\n")
    monkeypatch.setattr(browser, "open_window", lambda *args, **kwargs: pytest.fail("Unexpected form launch"))
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([Job("workday", "acme:JR42", "Engineer", "Acme", URL)], NOW)
    return tmp_path


def test_lookup_respects_the_tenant_board_and_requisition(home, monkeypatch):
    app = App(home)
    with app.store as store:
        monkeypatch.setattr(store, "find_jobs", lambda: pytest.fail("Loaded every job's description"))
        assert saved_workday_job(app, ALIAS + "?source=board#apply").id == 1
        assert saved_workday_job(app, URL.replace("acme.", "other.")) is None
        assert saved_workday_job(app, ALIAS.replace("/External/", "/Internal/")) is None
        assert saved_workday_job(app, ALIAS.replace("JR42", "JR420")) is None


@pytest.mark.parametrize("command", ["workday", "fill"])
@pytest.mark.parametrize("has_default", [True, False])
def test_explicit_resume_controls_both_upload_and_skills(home, monkeypatch, command, has_default):
    if has_default:
        (home / "config.yaml").write_text("resume: default.txt\n")
        (home / "default.txt").write_text("Django")
    document = Document()
    document.add_paragraph("Python")
    document.save(home / "chosen.docx")
    page = FakePage([
        Field(1, ("file-upload-input-ref",), "Resume", "file"),
        Field(2, ("skills",), "Skills", "prompt", options=("Python", "Django")),
    ], steps=["My Experience", "Review"])
    monkeypatch.setattr(browser, "open_window", lambda *args, **kwargs: nullcontext(page))
    assert main(["--home", str(home), command, URL, "--resume", "chosen.docx"]) == 0
    assert page.value(1) == str(home / "chosen.docx")
    assert page.value(2) == "Python"


@pytest.mark.parametrize("command", ["workday", "fill"])
def test_an_explicit_resume_without_skills_does_not_borrow_default_skills(home, monkeypatch, command):
    (home / "config.yaml").write_text("resume: default.txt\n")
    (home / "default.txt").write_text("Django")
    document = Document()
    document.add_paragraph("Asha Rao")
    document.save(home / "chosen.docx")
    page = FakePage([
        Field(1, ("file-upload-input-ref",), "Resume", "file"),
        Field(2, ("skills",), "Skills", "prompt", options=("Django",)),
    ], steps=["My Experience", "Review"])
    monkeypatch.setattr(browser, "open_window", lambda *args, **kwargs: nullcontext(page))
    assert main(["--home", str(home), command, URL, "--resume", "chosen.docx"]) == 0
    assert page.value(1) == str(home / "chosen.docx")
    assert not page.value(2)


def test_do_not_choose_between_two_open_aliases(home):
    app = App(home)
    with app.store as store:
        store.upsert_jobs([Job("board", "2", "Engineer", "Acme", ALIAS)], NOW)
        with pytest.raises(HirejutsuError, match="Several saved jobs"):
            saved_workday_job(app, URL)
        assert store.histories() == {}


@pytest.mark.parametrize("status", ["interview", "offer", "rejected"])
def test_previous_outcome_blocks_a_form_even_without_a_receipt(home, status):
    app = App(home)
    with app.store as store:
        store.set_status(1, status)
        with pytest.raises(HirejutsuError, match="job 1"):
            saved_workday_job(app, ALIAS)
        assert store.get_job(1).status == status and store.receipts(1) == []


@pytest.mark.parametrize(("command", "job"), [("workday", ALIAS), ("fill", URL), ("fill", "2")])
def test_old_receipt_still_blocks_both_commands_after_a_reset_and_changed_listing(home, command, job, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "applied")
        store.set_status(1, "new")
        store.upsert_jobs([
            Job("workday", "acme:JR42", "Other role", "Acme", URL.replace("JR42", "JR99")),
            Job("board", "2", "Engineer", "Acme", ALIAS),
        ], NOW)
        history, receipts = store.histories(), store.receipts(1)
    assert main(["--home", str(home), command, job]) == 2
    assert "Already applied" in capsys.readouterr().out
    with Store(home / "hirejutsu.db") as store:
        assert (store.histories(), store.receipts(1)) == (history, receipts)


@pytest.mark.parametrize("command", ["workday", "fill"])
@pytest.mark.parametrize("url", INVALID)
def test_invalid_hosted_posting_never_reaches_form_fill_or_echoes_credentials(home, command, url, capsys):
    assert main(["--home", str(home), command, url]) == 2
    assert "private" not in capsys.readouterr().out


@pytest.mark.parametrize("command", ["workday", "fill"])
def test_a_closed_workday_alias_is_ineligible(home, command, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.record_listings("workday", {"Acme": set()}, NOW)
    assert main(["--home", str(home), command, ALIAS]) == 2
    assert "posting closed" in capsys.readouterr().out


def test_pick_numbers_do_not_bypass_a_skipped_posting(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.record_picks(date.today(), [Match(store.get_job(1), 0.9)])
        store.set_status(1, "skipped")
    assert main(["--home", str(home), "fill", "--today", "1"]) == 2
    assert "already reviewed" in capsys.readouterr().out


@pytest.mark.parametrize("command", ["workday", "fill"])
def test_only_the_selected_hosted_link_reaches_the_form(home, command, monkeypatch, capsys):
    page = FakePage(steps=["Review"])
    monkeypatch.setattr(browser, "open_window", lambda *args, **kwargs: nullcontext(page))
    assert main(["--home", str(home), command, ALIAS + "?gh_jid=999&source=private#private"]) == 0
    assert page.url == ALIAS and page.filled == []
    assert "private" not in capsys.readouterr().out
    with Store(home / "hirejutsu.db") as store:
        assert store.application(1) is None and store.histories() == {}


@pytest.mark.parametrize("command", ["workday", "fill"])
def test_an_unexpected_requisition_is_rejected_before_filling(home, command, monkeypatch, capsys):
    page = FakePage([Field(1, ("legalName--firstName",), "Given Name(s)")], steps=["My Information", "Review"])
    monkeypatch.setattr(page, "goto", lambda url: setattr(page, "url", URL.replace("JR42", "JR43")))
    monkeypatch.setattr(browser, "open_window", lambda *args, **kwargs: nullcontext(page))
    assert main(["--home", str(home), command, URL]) == 2
    assert "selected Workday job" in capsys.readouterr().out
    assert page.filled == []
