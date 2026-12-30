"""Only reviewed custom writing goes back into the live application."""

import io
import json
import sys
from types import SimpleNamespace

import pytest

from hirejutsu import applications, writing
from hirejutsu.agent_common import AgentError
from hirejutsu.app import App
from hirejutsu.cli import main
from hirejutsu.verified_application import Handoff
from test_applications_command import home
from uiclient import AppClient


@pytest.fixture
def app(home):
    instance = App(home)
    with instance.store as db, applications.runner_lock(home):
        plan = applications.prepare(instance, 1)["plan"]
        assert db.claim_application(1, plan)
        questions = [
            {"id": "why", "kind": "textarea", "label": "Why this role?", "max_length": 40},
            {"id": "visa", "kind": "text", "label": "Describe your visa status"},
        ]
        db.finish_application(1, {"status": "needs_input", "reason": "required_fields", "questions": questions})
        yield instance


@pytest.mark.parametrize("label", [
    "Describe your annual salary", "Why do you need sponsorship?", "Describe your disability",
    "Tell us your gender", "Why are you authorized to work in India?", "I agree to the terms",
    "Describe your notice period", "What is your age?", "Tell us your email", "Tell us about your religion",
    "Tell us your social security number", "Tell us your date of birth", "Describe your nationality",
    "Tell us whether you accept our policies", "Tell us your legal name", "Why this company requires your SSN",
    "Tell us your salary for this role", "Tell us why you accept the policies for this role",
])
def test_personal_decisions_stay_manual(label):
    assert not writing.writing_field({"label": label, "kind": "textarea", "id": "q"})


@pytest.mark.parametrize("label", [
    "How many years of relevant experience do you have?",
    "Relevant experience (yrs)",
    "Professional experience in months",
    "When did your project start?",
    "Project end date",
    "Please share a link to your work",
    "Project portfolio URL",
    "Rate your skills on a scale from 1 to 10",
    "Do you have technical experience?",
    "Are you interested in this position?",
    "Relevant experience (yes or no)",
    "Describe your relevant experience in years",
    "What experience do you have (months)?",
    "Tell us about a project from last year. Include start and end dates.",
    "What experience do you have? Rate your skills from 1 to 10.",
    "Do you have relevant experience from the last two years?",
    "Why this role? Include your daily rate.",
])
def test_factual_fields_are_never_sent_for_writing(label):
    assert writing.category({"label": label, "kind": "text", "id": "q"}) == "decision"


@pytest.mark.parametrize("label", [
    "Describe a time you solved a difficult problem.",
    "Describe a time when you solved a difficult problem.",
    "Why are you interested in the role?",
    "Why are you applying to Acme?",
    "Why do you want to join Acme?",
    "Tell us about a project you worked on.",
    "Describe a project you worked on last year.",
    "Why do you want to join our team in the next 30 days?",
    "Please describe a project where you improved conversion rate.",
    "Tell us about a challenge in the past two months.",
    "What technical experience do you have with Django?",
    "What experience do you have building Python services?",
])
def test_narrative_prompts_require_an_open_text_control(label):
    item = {"label": label, "kind": "text", "id": "q"}
    assert writing.category(item) == "writing"
    for kind in ("url", "number", "date", "radio", "select"):
        assert not writing.writing_field({**item, "kind": kind})
    assert not writing.writing_field({**item, "options": ["yes", "no"]})


def draft(app):
    [field] = writing.review(app, 1)["fields"]
    return {"job": 1, "rev": field["rev"], "text": "I enjoy building reliable systems."}


def test_agent_can_only_suggest_and_cannot_replay_an_approval(app, monkeypatch, capsys):
    args = ["--home", str(app.home), "agent"]
    assert main([*args, "writing"]) == 0
    [job] = json.loads(capsys.readouterr().out)["jobs"]
    assert "context" not in job
    assert len(job["fields"]) == 1
    assert job["fields"][0]["limit"] == 40
    item = draft(app)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps([{**item, "approved": True}])))
    assert main([*args, "draft"]) == 1
    assert json.loads(capsys.readouterr().out) == {"error": "invalid_draft"}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps([item])))
    assert main([*args, "draft"]) == 0
    assert json.loads(capsys.readouterr().out) == {"drafted": 1}
    assert main([*args, "writing", "1"]) == 0
    assert json.loads(capsys.readouterr().out) == {"jobs": []}
    assert writing.apply_one(app, 1, None) is None
    with AppClient(app.home) as client:
        path = "/api/applications/1/writing"
        [field] = client.get(path)["fields"]
        assert field["text"] == item["text"] and not field["approved"]
        assert client.post(path, {"rev": item["rev"], "text": "Reviewed by me."}) == {"approved": True}
    app.store.release_application(1)
    assert app.store.claim_application(1, app.store.application(1)["plan"])
    assert writing.apply_one(app, 1, None) is None


def test_reject_stale_or_oversized_drafts_atomically(app):
    item = draft(app)
    with pytest.raises(AgentError, match="stale_question"):
        writing.save(app, [item, {**item, "rev": "stale"}])
    assert "text" not in writing.review(app, 1)["fields"][0]
    with pytest.raises(AgentError, match="answer_too_long"):
        writing.save(app, [{**item, "text": "\U0001f600" * 21}])
    with pytest.raises(AgentError, match="invalid_evidence"):
        writing.save(app, [{**item, "evidence": [4]}])
    app.store.release_application(1)
    with pytest.raises(AgentError, match="browser_closed"):
        writing.save(app, [item], approve=True)


def test_applicant_can_answer_during_an_active_claim(app):
    page = writing.pending(app, SimpleNamespace(id=1, after=0, context=False, claim=True))
    [field] = page["jobs"][0]["fields"]
    item = draft(app)
    writing.save(app, [item], approve=True)
    assert writing.release_claims(app, page) == 0
    with pytest.raises(AgentError, match="stale_question"):
        writing.save(app, [{**item, "text": "Replacement", "claim": field["claim"]}])
    assert writing.review(app, 1)["fields"][0]["text"] == item["text"]


def test_profile_change_blocks_an_approved_answer_before_browser_access(app):
    writing.save(app, [draft(app)], approve=True)
    (app.home / "applicant.yaml").write_text("first_name: Asha\nemail: changed@example.org\n")
    with pytest.raises(Handoff, match="plan_changed"):
        writing.apply_one(app, 1, None)
    app.store.finish_application(1, {"status": "needs_user", "reason": "plan_changed"})
    assert writing.apply_one(app, 1, None) is None


def test_stale_approval_and_review_are_rejected_before_opening_a_browser(app):
    item = draft(app)
    (app.home / "applicant.yaml").write_text("first_name: Asha\nemail: changed@example.org\n")
    assert writing.review(app, 1) == {}
    with pytest.raises(AgentError, match="stale_question"):
        writing.save(app, [item], approve=True)
    assert not app.store.conn.execute("SELECT * FROM writing_drafts").fetchall()


def test_duplicate_and_invalid_fields_require_browser_review(app):
    result = app.store.application(1)["result"]
    question = result["questions"][0]
    result["questions"] = [question, question]
    assert writing.question_types(result) == ["browser", "browser"]
    result.update(reason="invalid_fields", questions=[question])
    assert writing.question_types(result) == ["browser"]


def test_approval_cannot_be_replaced_while_the_form_is_settling(app):
    item = draft(app)
    writing.save(app, [item], approve=True)

    class Page:
        def checked_fields(self, complete):
            with pytest.raises(AgentError, match="stale_question"):
                writing.save(app, [{**item, "text": "Replacement."}], approve=True)
            return []

    with pytest.raises(Handoff, match="form_changed"):
        writing.apply_one(app, 1, Page())
    app.store.finish_application(1, {"status": "needs_user", "reason": "form_changed"})
    assert writing.apply_one(app, 1, None) is None


@pytest.mark.parametrize("label, kind, expected", [
    ("I agree to the terms", "checkbox", "consent"),
    ("Earliest start date", "date", "browser"),
    ("Do you need sponsorship?", "radio", "profile"),
    ("Why this role?", "textarea", "writing"),
    ("Select a work shift", "select", "decision"),
])
def test_unanswered_fields_have_a_review_category(label, kind, expected):
    assert writing.category({"id": "field", "label": label, "kind": kind}) == expected
