"""A changed plan needs fresh preparation wherever it appears."""

from datetime import date, datetime, timezone

from hirejutsu import applications
from hirejutsu.app import App
from hirejutsu.models import Job, Match
from hirejutsu.ui.api.applications import inbox
from hirejutsu.ui.routes import Request
from test_agent_worker import run as agent
from test_applications_command import home, run


def test_workday_assistance_has_the_same_queue_in_the_agent_and_desktop(home, capsys):
    app = App(home)
    with app.store as db:
        url = "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Engineer_R1?token=private"
        db.upsert_jobs([Job("workday", "acme:R1", "Engineer", "Acme", url)], datetime.now(timezone.utc))
        db.record_picks(date.today(), [Match(db.get_job(4), 0.8)])
        assert agent(home, capsys, "queue", "assisted") == {"ids": [4]}
        assert agent(home, capsys, "queue", "manual") == {"ids": []}
        assert agent(home, capsys, "worker") == {"id": 1, "assisted": [4]}
        assert agent(home, capsys, "worker") is None
        [card] = inbox(Request(app, {}, {"stage": "fill"}, {}))["items"]
        assert card["status"] == "assisted" and card["id"] == 4
        assert db.application(4) is None


def test_changed_posting_stops_writing_and_emits_one_event_per_edit(home, capsys):
    app = App(home)
    with app.store as db:
        plan = applications.prepare(app, 1)["plan"]
        assert db.claim_application(1, plan)
        db.finish_application(1, {
            "status": "needs_input", "reason": "required_fields",
            "questions": [{"id": "why", "kind": "text", "label": "Why this role?"}],
        })
        db.release_application(1)
        assert agent(home, capsys, "worker") == {"id": 1, "needs_input": [1]}
        initial = agent(home, capsys)
        assert initial["questions"] == 1
        assert agent(home, capsys, "writing")["jobs"]
        job = db.get_job(1)
        for event in (2, 3):
            job.description = f"private update {event}"
            db.upsert_jobs([job], datetime.now(timezone.utc))
            assert agent(home, capsys, "worker") == {"id": event, "changed": [1]}
            assert agent(home, capsys, "worker") is None
        changed = agent(home, capsys, "--since", initial["rev"])
        assert changed["changed"] == [1]
        assert "needs_input" not in changed and "questions" not in changed
        assert agent(home, capsys, "--since", changed["rev"]) == {}
        assert agent(home, capsys, "queue", "changed") == {"ids": [1]}
        assert agent(home, capsys, "questions", "1", "--context") == {"questions": []}
        assert agent(home, capsys, "writing", "--silent", "--context") is None
        assert run(home, capsys, "questions")[1]["items"] == []
        assert run(home, capsys, "status", "1")[1]["status"] == "changed"
        assert run(home, capsys, "status", "--stage", "changed")[1]["job_ids"] == [1]
        [card] = inbox(Request(app, {}, {"stage": "changed"}, {}))["items"]
        assert card["changed"] == ["posting"]
        assert card["questions"] == card["question_types"] == []
        assert db.application(1)["result"]["status"] == "needs_input"
        applications.prepare(app, 1)
        assert agent(home, capsys, "worker") == {"id": 4, "prepared": [1]}


def test_profile_edit_removes_old_plan_from_review(home, capsys):
    app = App(home)
    with app.store as db:
        plan = applications.prepare(app, 1)["plan"]
        assert db.claim_application(1, plan)
        db.finish_application(1, {"status": "ready_for_review"})
        db.release_application(1)
        assert agent(home, capsys, "worker") == {"id": 1, "ready_for_review": [1]}
        (home / "applicant.yaml").write_text("first_name: New\n", encoding="utf-8")
        assert agent(home, capsys, "worker") == {"id": 2, "changed": [1], "profile_changed": True}
        assert agent(home, capsys, "queue", "ready_for_review") == {"ids": []}
        page = inbox(Request(app, {}, {"stage": "review"}, {}))
        assert page["items"] == []
        assert page["counts"]["review"] == 0 and page["counts"]["changed"] == 1
