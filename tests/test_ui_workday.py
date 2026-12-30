"""Workday actions from the inbox and job details, without a server or a real browser."""

from contextlib import contextmanager
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
from docx import Document
from fakes import FakePage

from hirejutsu import browser
from hirejutsu.app import App
from hirejutsu.errors import HirejutsuError
from hirejutsu.forms import Field
from hirejutsu.models import Job, Match
from hirejutsu.ui.api.applications import inbox, prepare_today
from hirejutsu.ui.api.fill import fill_job, fill_workday
from hirejutsu.ui.api.jobs import details
from hirejutsu.ui.routes import ApiError, Request
from hirejutsu.ui.tasks import Task

URL = "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Engineer_R1"
NOW = datetime.now(timezone.utc)


@pytest.fixture
def app(tmp_path, monkeypatch):
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\nemail: asha@example.org\n")
    (tmp_path / "config.yaml").write_text("resume: resume.docx\n")
    monkeypatch.setattr(browser, "playwright", lambda: None)
    monkeypatch.setattr(browser, "open_window", lambda *a, **kw: pytest.fail("Unexpected browser window"))
    app = App(tmp_path)
    with app.store as store:
        store.upsert_jobs([Job("workday", "acme:R1", "Engineer", "Acme", URL + "?source=private")], NOW)
        store.record_picks(date.today(), [Match(store.get_job(1), 0.8)])
        yield app


@pytest.fixture
def window(app, monkeypatch):
    page = FakePage(
        [Field(1, ("legalName--firstName",), "Given Name(s)"), Field(2, ("consent",), "I agree", "checkbox")],
        steps=["My Information", "Review"],
    )

    @contextmanager
    def open_window(settings, form):
        assert not form
        yield page

    def run(name, work, job):
        task = Task(1, name, job)
        task.end(work(app, task))
        return task

    monkeypatch.setattr(browser, "open_window", open_window)
    return page, SimpleNamespace(tasks=SimpleNamespace(start=run))


def test_workday_is_searchable_in_to_fill_without_a_plan(app, window):
    page, server = window
    request = Request(app, {"id": 1}, {"stage": "fill", "q": "workday"}, {}, server)
    assert prepare_today(request) == {"prepared": 0, "issues": 0}
    data = inbox(request)
    assert data["counts"]["fill"] == 1 and data["counts"]["manual"] == 0
    [card] = data["items"]
    assert (card["portal"], card["status"]) == ("workday", "assisted")
    assert "private" not in str(card)
    job = details(request)
    assert job["can_assist"] and not job["can_prepare"]
    assert job["workday_revision"] == card["workday_revision"] and not card["plan_revision"]
    request.body = {"workday_revision": card["workday_revision"]}
    task = fill_job(request)["task"]
    assert task["job"] == 1 and page.url == URL
    assert task["result"]["workday_revision"] == card["workday_revision"]
    assert page.filled == [("Given Name(s)", "Asha")]
    assert "Review" in task["lines"][-1]
    assert app.store.history(1) == [] and app.store.application(1) is None


def test_closing_the_window_before_review_leaves_no_revision(app, window):
    page, server = window
    page.steps = ["My Information"]
    task = fill_job(Request(app, {"id": 1}, {}, {}, server))["task"]
    assert task["job"] == 1 and "workday_revision" not in task["result"]
    assert not app.store.histories()


def test_changed_workday_card_cannot_start_a_different_application(app):
    request = Request(app, {"id": 1}, {}, {})
    request.body = {"workday_revision": details(request)["workday_revision"]}
    job = app.store.get_job(1)
    job.url = URL.replace("R1", "R2")
    app.store.upsert_jobs([job], NOW)
    with pytest.raises(ApiError, match="changed"):
        fill_job(request)


@pytest.mark.parametrize("saved", [True, False])
def test_pasted_job_reuses_a_saved_match_or_fills_without_creating_one(app, window, saved):
    page, server = window
    url = URL.replace("/External/", "/en-US/External/") + "/apply/applyManually"
    if not saved:
        url = url.replace("R1", "R2")
    request = Request(app, {}, {}, {"url": url + "?token=private#fragment"}, server)
    task = fill_workday(request)["task"]
    assert task["job"] == (1 if saved else None)
    assert ("workday_revision" in task["result"]) is saved
    assert "private" not in str(task) and page.url == url
    assert page.filled == [("Given Name(s)", "Asha")]
    assert len(app.store.find_jobs()) == 1 and not app.store.histories()


def test_unsaved_posting_uses_the_configured_resume_on_the_autofill_step(app, window):
    page, server = window
    path = app.home / "resume.docx"
    document = Document()
    document.add_paragraph("Asha Rao\nEngineer\nPython")
    document.save(path)
    page.steps = ["Autofill with Resume", "Review"]
    page.items = {1: Field(1, ("file-upload-input-ref",), "Upload a file", "file")}
    task = fill_workday(Request(app, {}, {}, {"url": URL.replace("R1", "R2")}, server))["task"]
    assert page.value(1) == str(path)
    assert task["lines"][0] == "Resume: resume.docx"
    assert task["job"] is None and not app.store.histories()


@pytest.mark.parametrize("url", [
    "https://acme.wd5.myworkdayjobs.com/External", "https://[",
    URL.replace("myworkdayjobs.com", "myworkdayjobs.com.example.org"),
    URL.replace("https://", "https://me:private@"),
])
def test_refuse_unsafe_links_before_opening_a_window(app, url):
    with pytest.raises(ApiError, match="individual Workday job"):
        fill_workday(Request(app, {}, {}, {"url": url}))
    job = app.store.get_job(1)
    job.url = url
    app.store.upsert_jobs([job], NOW)
    request = Request(app, {"id": 1}, {}, {})
    assert not details(request)["can_assist"]
    assert inbox(request)["counts"]["manual"] == 1


def test_pasting_the_link_cannot_bypass_a_previous_submission(app):
    app.store.set_status(1, "applied")
    request = Request(app, {"id": 1}, {}, {"url": URL + "/apply"})
    assert not inbox(request)["items"] and not details(request)["workday_revision"]
    with pytest.raises(HirejutsuError):
        fill_workday(request)
    assert len(app.store.receipts(1)) == 1


def test_a_saved_button_cannot_bypass_an_application_on_another_board(app):
    app.store.upsert_jobs([Job("other", "r1", "Engineer", "Acme", URL + "/apply")], NOW)
    app.store.set_status(2, "applied")
    request = Request(app, {"id": 1}, {}, {})
    request.body = {"workday_revision": details(request)["workday_revision"]}
    with pytest.raises(HirejutsuError):
        fill_job(request)
    assert app.store.history(1) == [] and len(app.store.receipts(2)) == 1


def test_redirect_to_another_job_stops_before_filling(app, window, monkeypatch):
    page, server = window
    monkeypatch.setattr(page, "goto", lambda url: setattr(page, "url", url.replace("R1", "R2")))
    with pytest.raises(HirejutsuError, match="selected Workday job"):
        fill_workday(Request(app, {}, {}, {"url": URL}, server))
    assert page.filled == [] and not app.store.histories()
