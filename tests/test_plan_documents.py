"""Local file metadata stays separate from byte-verified application plans."""

import os

from hirejutsu import applications
from hirejutsu.app import App
from test_applications_command import home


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
