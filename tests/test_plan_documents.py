"""Local file metadata stays separate from byte-verified application plans."""

import os
import stat
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from hirejutsu import agent_state, applications, store, tailor, writing
from hirejutsu.agent_common import AgentError
from hirejutsu.app import App
from hirejutsu.applicant import load_applicant
from hirejutsu.bank import Bank
from hirejutsu.models import Job
from hirejutsu.ui.api.applications import inbox
from hirejutsu.ui.routes import Request
from test_applications_command import home


def test_migration_keeps_older_review_results_without_stamps(tmp_path, monkeypatch):
    version = next(i for i, step in enumerate(store.MIGRATIONS) if "ADD COLUMN document_stamps" in step)
    with monkeypatch.context() as old:
        old.setattr(store, "MIGRATIONS", store.MIGRATIONS[:version])
        with store.Store(tmp_path / "hirejutsu.db") as db:
            job = Job("lever", "1", "Engineer", "Acme", "https://jobs.lever.co/acme/1")
            db.upsert_jobs([job], datetime.now().astimezone())
            with db.conn:
                db.conn.execute("INSERT INTO application_plans(job_id, plan, result) VALUES (1, ?, ?)",
                                ('{"portal":"lever"}', '{"status":"ready_for_review"}'))
    app = App(tmp_path)
    with app.store as db:
        assert db.document_stamps(1) == {}
        assert db.application(1)["plan"] == {"portal": "lever"}
        assert agent_state.statuses(app)[0]["status"] == "ready_for_review"


def test_refreshing_file_metadata_preserves_the_verified_plan_and_review(home):
    app = App(home)
    resume = home / "resume.pdf"
    with app.store as db:
        plan, _ = applications.make_plan(app, db.get_job(1))
        db.prepare_application(1, plan)
        assert db.document_stamps(1) == {}
        assert db.claim_application(1, plan)
        db.finish_application(1, {"status": "ready_for_review"})
        db.release_application(1)
        original = db.application(1)
        assert applications.prepare(app, 1) == original
        before = db.document_stamps(1)
        assert before == {str(resume): applications.file_stamp(resume.stat())}
        info = resume.stat()
        os.utime(resume, ns=(info.st_atime_ns, info.st_mtime_ns + 5_000_000_000))
        assert applications.prepare(app, 1) == original
        assert db.document_stamps(1) != before
        db.prepare_application(1, {"url": plan["url"]})
        assert db.document_stamps(1) == {}


@pytest.mark.parametrize("delete", [False, True])
def test_shared_resume_checked_once_per_scan_without_loading_its_contents(home, monkeypatch, delete):
    app = App(home)
    resume = home / "resume.pdf"
    args = SimpleNamespace(id=None, after=0, context=True)
    with app.store as db:
        prompt = {"status": "needs_input", "reason": "required_fields", "questions": [
            {"id": "why", "kind": "textarea", "label": "Why this role?"}]}
        for job_id in (1, 2):
            plan = applications.prepare(app, job_id)["plan"]
            assert db.claim_application(job_id, plan)
            db.finish_application(job_id, prompt if job_id == 1 else {"status": "ready_for_review"})
            db.release_application(job_id)
        [job] = writing.pending(app, args)["jobs"]
        stale = {"job": 1, "rev": job["fields"][0]["rev"], "text": "An old answer."}
        if delete:
            resume.unlink()
        else:
            resume.write_bytes(b"updated")
        calls = []
        original = Path.lstat

        def track(path):
            if path == resume:
                calls.append(path)
            return original(path)

        monkeypatch.setattr(Path, "lstat", track)
        monkeypatch.setattr(Path, "read_bytes", lambda path: pytest.fail("Read an attachment while polling"))
        assert agent_state.snapshot(app, datetime.now().astimezone()).groups == {"changed": [1, 2]}
        assert calls == [resume]
        calls.clear()
        queries = []
        db.conn.set_trace_callback(queries.append)
        assert writing.pending(app, args) == {"jobs": []}
        db.conn.set_trace_callback(None)
        assert len(queries) == 1
        assert calls == [resume]
        with pytest.raises(AgentError, match="stale_question"):
            writing.save(app, [stale])
        page = inbox(Request(app, {}, {"stage": "changed"}, {}))
        assert page["counts"]["review"] == 0
        assert [item["changed"] for item in page["items"]] == [["documents"], ["documents"]]
        assert str(home) not in str(page)


def test_missing_tailored_cover_note_requires_new_preparation(home):
    app = App(home)
    with app.store as db:
        job = db.get_job(1)
        resume = tailor.resume_for(job, Bank(), load_applicant(app.config), 100)
        paths = tailor.save(resume, "Cover note", app.config, date.today())
        plan = applications.prepare(app, 1)["plan"]
        assert len(db.document_stamps(1)) == 2
        assert not agent_state.PlanCheck(app).changes(job, plan)
        paths[-1].unlink()
        assert set(agent_state.PlanCheck(app).changes(job, plan)) == {"documents"}


def test_reject_outside_network_and_linked_paths_before_checking_a_saved_file(home, monkeypatch):
    app = App(home)
    check = agent_state.PlanCheck(app)
    network = r"\\server\share\resume.pdf"
    app.config.data["resumes"] = [network]
    folder = home / "tailored"
    note = folder / "Cover_Note_Acme_2026-12-30.docx"
    original = Path.lstat

    def guard(path):
        if path == folder:
            return SimpleNamespace(st_mode=stat.S_IFLNK)
        if path == home or path in home.parents:
            return original(path)
        pytest.fail("Checked an untrusted location")

    monkeypatch.setattr(Path, "lstat", guard)
    for name in [network, "//server/share/resume.pdf", home / "other.pdf", folder / "other.docx",
                 folder / ".." / note.name, note]:
        assert check.document_stamp(str(name)) is None
