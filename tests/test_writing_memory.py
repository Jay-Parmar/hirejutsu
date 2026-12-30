"""Only explicitly saved experience answers become suggestions."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from hirejutsu import applications, writing
from hirejutsu.agent_common import AgentError
from hirejutsu.app import App
from hirejutsu.backup import database_counts, snapshot_db
from hirejutsu.errors import HirejutsuError
from hirejutsu.models import Job
from hirejutsu.store import Store
from hirejutsu.verified_application import Handoff
from test_applications_command import home
from uiclient import AppClient


PROMPT = "Tell us about a project you worked on."
ANSWER = "I built a reporting tool for our support team."


@pytest.fixture
def app(home):
    instance = App(home)
    with instance.store as store:
        store.upsert_jobs([Job("lever", "api", "API Engineer", "Beta", "https://jobs.lever.co/beta/api")],
                          datetime.now(timezone.utc))
        yield instance


@pytest.fixture
def runner(app):
    with applications.runner_lock(app.home):
        yield


def open_form(app, job, label=PROMPT, limit=4000):
    plan = applications.prepare(app, job)["plan"]
    assert app.store.claim_application(job, plan)
    question = {"id": f"project-{job}", "kind": "textarea", "label": label, "max_length": limit}
    app.store.finish_application(job, {"status": "needs_input", "reason": "required_fields", "questions": [question]})
    return writing.review(app, job).get("fields", [{}])[0]


def remember(app, text=ANSWER):
    with applications.runner_lock(app.home):
        field = open_form(app, 1)
        writing.save(app, [{"job": 1, "rev": field["rev"], "text": text}], approve=True, remember=True)
        app.store.release_application(1)


@pytest.mark.parametrize("reuse", [False, True])
def test_interrupted_runner_cannot_approve_or_save_an_answer(app, reuse):
    path = "/api/applications/1/writing"
    with AppClient(app.home) as client:
        with applications.runner_lock(app.home):
            field = open_form(app, 1)
            assert client.get(path)["running"]
        # A crash releases the OS lock without clearing the database flag.
        answer = {"rev": field["rev"], "text": ANSWER, "remember": reuse}
        response = client.send("POST", path, answer)
        assert response.status == 400 and "Reopen" in response.json["error"]
        assert not client.get(path)["running"]
        assert app.store.application(1)["running"]
        assert not app.store.conn.execute("SELECT 1 FROM writing_drafts").fetchone()
        assert not app.store.conn.execute("SELECT 1 FROM writing_memory").fetchone()

        with applications.runner_lock(app.home):
            assert app.store.recover_applications() == 1
            fresh = open_form(app, 1)
            assert fresh["rev"] != field["rev"]
            assert client.send("POST", path, answer).status == 400
            assert not app.store.conn.execute("SELECT 1 FROM writing_memory").fetchone()
            assert client.post(path, {**answer, "rev": fresh["rev"]}) == {"approved": True}

        review = client.get(path)
        assert not review["running"] and not review["fields"][0]["approved"]
        assert review["fields"][0]["text"] == ANSWER
        with pytest.raises(Handoff, match="form_changed"):
            writing.apply_one(app, 1, None)


def test_only_explicit_applicant_opt_in_can_save_a_suggestion(app, runner):
    field = open_form(app, 1)
    assert field["can_remember"] and "remembered" not in field
    item = {"job": 1, "rev": field["rev"], "text": ANSWER}
    with pytest.raises(AgentError, match="invalid_draft"):
        writing.save(app, [{**item, "remember": True}])
    with pytest.raises(AgentError, match="invalid_draft"):
        writing.save(app, [item], remember=True)
    writing.save(app, [item])
    writing.save(app, [item], approve=True)
    app.store.release_application(1)
    assert "text" not in open_form(app, 2)
    assert app.store.conn.execute("SELECT COUNT(*) FROM writing_memory").fetchone()[0] == 0


def test_remembered_answer_needs_a_new_approval_and_skips_writers(app, runner):
    field = open_form(app, 1)
    with AppClient(app.home) as client:
        path = "/api/applications/1/writing"
        answer = {"rev": field["rev"], "text": ANSWER}
        assert client.send("POST", path, {**answer, "remember": "true"}).status == 400
        assert client.post(path, {**answer, "remember": True}) == {"approved": True}
    app.store.release_application(1)
    next_field = open_form(app, 2, "  Tell US about  a project you worked on? ")
    assert next_field["remembered"] and not next_field["approved"]
    assert next_field["text"] == ANSWER and not next_field.get("evidence")
    assert writing.apply_one(app, 2, None) is None
    assert writing.pending(app, SimpleNamespace(id=None, after=0, context=True, claim=True)) == {"jobs": []}
    [review] = writing._reviews(app, {2}, 0, pending_only=False)
    assert review["fields"][0]["remembered"] and ANSWER not in str(review)
    item = {"job": 2, "rev": next_field["rev"], "text": "Edited for this application."}
    with pytest.raises(AgentError, match="stale_question"):
        writing.save(app, [item])
    writing.save(app, [item], approve=True)
    assert writing.review(app, 2)["fields"][0]["approved"]
    app.store.release_application(2)
    assert open_form(app, 4)["text"] == ANSWER


@pytest.mark.parametrize("label", [
    "Why are you interested in this role?", "Why us?", "Describe your work at Acme.",
    "Describe a project you would build here.", "Describe your experience and salary.",
    "Describe your work. I agree to the terms.", "How many years of experience do you have?",
])
def test_company_specific_and_personal_questions_never_qualify(app, runner, label):
    field = open_form(app, 1, label)
    assert not field.get("can_remember")
    with pytest.raises(AgentError, match="cannot_remember|stale_question"):
        writing.save(app, [{"job": 1, "rev": field.get("rev"), "text": ANSWER}], approve=True, remember=True)
    assert not app.store.conn.execute("SELECT 1 FROM writing_memory").fetchone()


@pytest.mark.parametrize("text", [
    "I am excited to join your team.", "I built something at ACME.", "Contact me on +1 222 333 4444.",
    "My visa status changed.", "Write to test@example.invalid.", "I agree to your terms.",
])
def test_sensitive_answers_never_enter_memory(app, runner, text):
    field = open_form(app, 1)
    with pytest.raises(AgentError, match="cannot_remember"):
        writing.save(app, [{"job": 1, "rev": field["rev"], "text": text}], approve=True, remember=True)
    assert "text" not in writing.review(app, 1)["fields"][0]
    assert not app.store.conn.execute("SELECT 1 FROM writing_memory").fetchone()


def test_suggestions_respect_question_identity_and_utf16_limit(app):
    remember(app, "Built " + "\U0001f680" * 10)
    assert "text" not in open_form(app, 2, limit=25)
    app.store.release_application(2)
    assert "text" not in open_form(app, 4, "Describe your work.")


@pytest.mark.parametrize("text", [
    "Yes", "42", "I have 4 years of experience.", "I am eligible to work in India.",
    "I want to work here.", "I love the mission.", "I would like to work for the team.",
])
def test_short_facts_and_motivations_cannot_be_saved_under_a_generic_prompt(text):
    assert not writing._reusable(text, "Acme")


@pytest.mark.parametrize("source", ["resume.yaml", "applicant.yaml"])
def test_changed_profile_or_bank_hides_previous_suggestions(app, source):
    remember(app)
    candidate = open_form(app, 2)
    assert candidate["remembered"]
    if source == "resume.yaml":
        (app.home / source).write_text("skills: [Python]\n")
    else:
        with (app.home / source).open("a") as profile:
            profile.write("phone: '1234567890'\n")
    with pytest.raises(AgentError, match="stale_question"):
        writing.save(app, [{"job": 2, "rev": candidate["rev"], "text": ANSWER}], approve=True)
    app.store.release_application(2)
    assert "text" not in open_form(app, 4)


def test_one_suggestion_can_be_forgotten_without_changing_form_history(app):
    remember(app)
    field = open_form(app, 2)
    with AppClient(app.home) as client:
        path = "/api/applications/2/writing/forget"
        assert client.send("POST", path, {"rev": "stale"}).status == 400
        assert client.post(path, {"rev": field["rev"]}) == {"forgotten": 1}
        assert client.send("POST", path, {"rev": field["rev"]}).status == 400
    assert "text" not in writing.review(app, 2)["fields"][0]
    assert writing.review(app, 1)["fields"][0]["text"] == ANSWER
    [job] = writing.pending(app, SimpleNamespace(id=None, after=0, context=False))["jobs"]
    assert job["job"] == 2 and job["fields"][0]["rev"] != field["rev"]


def test_clear_all_requires_confirmation_and_snapshots_drop_memory(app):
    remember(app)
    path = app.home / "snapshot.db"
    snapshot_db(app.home / "hirejutsu.db", path)
    assert ANSWER.encode() not in path.read_bytes()
    with Store(path) as copied:
        assert not copied.conn.execute("SELECT 1 FROM writing_memory").fetchone()
        with copied.conn:
            copied.conn.execute("INSERT INTO writing_memory VALUES ('key', 'rev', 'test', 4)")
    with pytest.raises(HirejutsuError, match="remembered"):
        database_counts(path)
    with AppClient(app.home) as client:
        path = "/api/writing/forget"
        assert client.send("POST", path, {"all": 1}).status == 400
        assert client.post(path, {"all": True}) == {"forgotten": 1}
        assert client.post(path, {"all": True}) == {"forgotten": 0}
