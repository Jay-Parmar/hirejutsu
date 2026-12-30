"""The agent inbox and open questions on a local profile."""

import json
import logging
from datetime import date, datetime, timezone
from unittest.mock import Mock

import pytest

from hirejutsu import applications, doctor, lever_application
from hirejutsu.app import App
from hirejutsu.cli import main
from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from test_applications_command import home
from test_jobspy_health import Frame, REFUSAL, source


def run(home, capsys, *args, code=0):
    assert main(["--home", str(home), "agent", *args]) == code
    output = capsys.readouterr()
    assert output.err == ""
    assert len(output.out.splitlines()) == 1
    assert str(home) not in output.out and "private" not in output.out
    return json.loads(output.out)


def record(store, number, questions, reason="required_fields"):
    plan = {"doc": "private"}
    store.prepare_application(number, plan)
    assert store.claim_application(number, plan)
    store.finish_application(number, {"status": "needs_input", "reason": reason, "questions": questions})
    store.release_application(number)


def test_options_are_only_shared_on_request_and_separate_different_questions(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        record(store, 1, [
            {"id": "a", "kind": "select", "label": "Choose", "options": ["Red", "Blue"]},
            {"id": "b", "kind": "select", "label": "Choose", "options": ["Orange"], "value": "private"},
        ])
    plain = run(home, capsys, "questions", "1")
    assert len(plain["questions"]) == 2
    assert all("options" not in item for item in plain["questions"])
    detailed = run(home, capsys, "questions", "1", "--context")
    assert [item["options"] for item in detailed["questions"]] == [["Red", "Blue"], ["Orange"]]
    assert {item["category"] for item in detailed["questions"]} == {"decision"}


def test_single_job_questions_skip_unrelated_plans(home, capsys, monkeypatch):
    with Store(home / "hirejutsu.db") as store:
        for number in (1, 2):
            record(store, number, [{"id": "q", "kind": "text", "label": "Why this role?", "value": "private"}])
    monkeypatch.setattr(Store, "application_index", lambda *args: pytest.fail("Scanned unrelated plans"))
    monkeypatch.setattr(Store, "application_questions", lambda *args: pytest.fail("Scanned unrelated questions"))
    row, = run(home, capsys, "questions", "1", "--context")["questions"]
    assert row == {"label": "Why this role?", "kind": "text", "category": "writing", "fields": [[1, "q"]]}
    assert run(home, capsys, "questions", "3") == {"questions": []}


def test_targeted_questions_check_the_saved_resume_in_the_same_read(home, capsys, monkeypatch):
    app = App(home)
    with app.store as store:
        plan = applications.prepare(app, 1)["plan"]
        assert store.claim_application(1, plan)
        store.finish_application(1, {"status": "needs_input", "reason": "required_fields",
                                     "questions": [{"id": "q", "kind": "text", "label": "Why this role?"}]})
        store.release_application(1)
    monkeypatch.setattr(Store, "document_stamps", lambda *args: pytest.fail("Extra read for document metadata"))
    assert run(home, capsys, "questions", "1")["questions"]
    (home / "resume.pdf").write_bytes(b"replacement")
    assert run(home, capsys, "questions", "1", "--context") == {"questions": []}


def test_question_categories_use_the_whole_form_before_grouping_or_paging(home, capsys):
    fields = [{"id": name, "kind": "text", "label": "Why this role?"} for name in ("a", "b", "c", "d", "e", "a")]
    with Store(home / "hirejutsu.db") as store:
        record(store, 1, fields)
        record(store, 2, fields[:1], reason="invalid_fields")
    plain = run(home, capsys, "questions", "1")
    assert len(plain["questions"]) == 1 and "category" not in plain["questions"][0]
    page = run(home, capsys, "questions", "1", "--context")
    duplicate, unique = page["questions"]
    assert duplicate["category"] == "browser" and duplicate["fields"] == [[1, "a"]]
    assert unique["category"] == "writing" and len(unique["fields"]) == 4
    assert run(home, capsys, "questions", "1", "--context", "--page", "2") == {"questions": [duplicate]}
    invalid = run(home, capsys, "questions", "2", "--context")
    assert invalid == {"questions": [{**duplicate, "fields": [[2, "a"]]}]}


def test_inbox_only_returns_actionable_ids_and_tracks_browser_ownership(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.record_picks(date.today(), [Match(store.get_job(i), 0.9) for i in (1, 2, 3)])
        store.prepare_application(1, {"doc": "private"})
    inbox = run(home, capsys)
    rev = inbox.pop("rev")
    assert inbox == {"prepared": [1], "unprepared": [2], "manual": [3]}
    assert run(home, capsys, "--since", rev) == {}
    with Store(home / "hirejutsu.db") as store:
        store.set_status(2, "applied")
        assert store.claim_application(1, {"doc": "private"})
        store.finish_application(1, {"status": "ready_for_review", "filled": 3})
    with applications.runner_lock(home):
        current = run(home, capsys, "--since", rev)
        assert current["running"] == 1 and current["ready_for_review"] == [1]
        assert "unprepared" not in current
    lost = run(home, capsys, "--since", current["rev"])
    assert lost["interrupted"] == 1 and lost["ready_for_review"] == [1]
    assert "running" not in lost
    with Store(home / "hirejutsu.db") as store:
        assert store.application(1)["running"]
    final = run(home, capsys, "prepare")["inbox"]
    assert "running" not in final and "interrupted" not in final and final["ready_for_review"] == [1]


def test_crash_during_fill_updates_revision_without_overwriting_the_result(home, capsys):
    run(home, capsys, "prepare", "1")
    with Store(home / "hirejutsu.db") as store:
        with applications.runner_lock(home):
            assert store.claim_application(1, store.application(1)["plan"])
            current = run(home, capsys, "prepare")["inbox"]
            assert current["running"] == 1 and current["filling"] == [1]
            assert run(home, capsys, "--since", current["rev"]) == {}
        lost = run(home, capsys, "--since", current["rev"])
        assert lost["interrupted"] == 1 and lost["needs_user"] == [1]
        assert "running" not in lost and "filling" not in lost
        assert run(home, capsys, "queue", "needs_user") == {"ids": [1]}
        assert store.application(1)["running"]
        run(home, capsys, "prepare")
        assert store.application(1)["result"] == {"status": "needs_user", "reason": "interrupted"}
        assert not store.application(1)["running"]


def test_revision_notices_profile_edits_without_replanning(home, capsys):
    rev = run(home, capsys, "prepare", "1")["inbox"]["rev"]
    for name in ("config.yaml", "applicant.yaml", "resume.yaml", "resume.pdf"):
        with (home / name).open("ab") as stream:
            stream.write(b"\n")
        changed = run(home, capsys, "--since", rev)
        assert changed["changed" if name == "resume.pdf" else "prepared"] == [1]
        rev = changed["rev"]


def test_queue_pages_and_revision_cover_jobs_beyond_the_first_five(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("lever", str(i), "private" * 50, "private", f"https://jobs.lever.co/test/{i}")
                           for i in range(4, 25)], datetime.now(timezone.utc))
        for i in range(1, 24):
            store.prepare_application(i, {"doc": "private"})
    first = run(home, capsys)
    assert first["prepared"] == [1, 2, 3, 4, 5] and first["more"] == {"prepared": 18}
    assert run(home, capsys, "queue", "prepared") == {"ids": list(range(1, 21)), "next": 2}
    assert run(home, capsys, "queue", "prepared", "--page", "2") == {"ids": [21, 22, 23]}
    with Store(home / "hirejutsu.db") as store:
        store.set_status(23, "skipped")
        store.prepare_application(24, {"doc": "private"})
    changed = run(home, capsys, "--since", first["rev"])
    assert changed["rev"] != first["rev"]
    assert changed["more"] == first["more"]


def test_cursor_finds_remaining_jobs_after_processing_the_first_page(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("lever", str(i), "Test", "Acme", f"https://jobs.lever.co/test/{i}")
                           for i in range(4, 24)], datetime.now(timezone.utc))
        for number in range(1, 24):
            store.prepare_application(number, {"doc": "private"})
        page = run(home, capsys, "queue", "prepared", "--after", "0")
        assert page == {"ids": list(range(1, 21)), "next_after": 20}
        for number in page["ids"]:
            store.set_status(number, "skipped")
        more = run(home, capsys, "queue", "prepared", "--after", str(page["next_after"]))
        assert more == {"ids": [21, 22, 23]}


def test_question_cursor_survives_removing_answered_fields(home, capsys):
    questions = [{"id": f"q.{i}.ü", "kind": "text", "label": "Why?"} for i in range(7)]
    with Store(home / "hirejutsu.db") as store:
        record(store, 1, questions)
        record(store, 2, questions[:1])
        page = run(home, capsys, "questions", "--after", "0")
        cursor = page["next_after"]
        assert page["questions"][0]["fields"] == [[1, q["id"]] for q in questions[:5]]
        record(store, 1, questions[5:])
    rest = run(home, capsys, "questions", "--after", cursor)
    assert "next_after" not in rest
    assert rest["questions"][0]["fields"] == [[1, "q.5.ü"], [1, "q.6.ü"], [2, "q.0.ü"]]
    assert run(home, capsys, "questions", "2", "--after", cursor, code=1) == {"error": "cursor_job_mismatch"}


def test_same_label_with_different_choices_stays_separate(home, capsys, monkeypatch):
    fields = [{"id": str(i), "kind": "select", "label": "Choose", "options": [choice]} for i, choice in
              enumerate(["one", "one", "two"])]
    monkeypatch.setattr(Store, "application_questions", lambda *args: [{"job_id": 1, "questions": fields}])
    groups = run(home, capsys, "questions")["questions"]
    assert [group["fields"] for group in groups] == [[[1, "0"], [1, "1"]], [[1, "2"]]]


def test_grouped_questions_keep_job_field_pairs_and_page_within_a_job(home, capsys):
    def field(i):
        return {"id": f"q{i}", "label": "Why Zürich?", "kind": "text", "value": "private"}

    with Store(home / "hirejutsu.db") as store:
        record(store, 1, [field(1)])
        record(store, 2, [field(i) for i in range(2, 8)])
    first = run(home, capsys, "questions")
    assert first == {"questions": [{"label": "Why Zürich?", "kind": "text",
                                    "fields": [[1, "q1"], [2, "q2"], [2, "q3"], [2, "q4"], [2, "q5"]]}],
                     "next": 2}
    assert run(home, capsys, "questions", "--page", "2")["questions"][0]["fields"] == [[2, "q6"], [2, "q7"]]
    assert run(home, capsys, "questions", "1")["questions"][0]["fields"] == [[1, "q1"]]
    assert run(home, capsys)["questions"] == 7
    with Store(home / "hirejutsu.db") as store:
        store.set_status(2, "applied")
    assert run(home, capsys, "questions", "2") == {"questions": []}
    assert run(home, capsys)["questions"] == 1


def test_revision_tracks_changed_questions_with_identical_counts(home, capsys):
    question = {"id": "why", "kind": "text", "label": "Why?"}
    with Store(home / "hirejutsu.db") as store:
        record(store, 1, [question])
        record(store, 2, [])
    rev = run(home, capsys)["rev"]
    with Store(home / "hirejutsu.db") as store:
        record(store, 1, [])
        record(store, 2, [question])
    assert run(home, capsys, "--since", rev)["rev"] != rev


def test_health_only_names_checks_and_restores_logging(home, capsys, monkeypatch):
    def checks(app):
        app.console.print("private")
        logging.warning("private")
        print("private")
        return [("fail", "sources", "private"), ("warn", "resume", "private"), ("ok", "ai", "private")]

    before = logging.root.manager.disable
    monkeypatch.setattr(doctor, "run_checks", checks)
    assert run(home, capsys, "doctor", code=1) == {"fail": ["sources"], "warn": ["resume"]}
    assert logging.root.manager.disable == before


@pytest.mark.parametrize("command", ["worker", "run"])
def test_quiet_fetch_keeps_board_diagnostics(home, capsys, monkeypatch, command):
    def refused(**kwargs):
        logging.warning("private")
        logging.getLogger("jobspy.indeed").error(REFUSAL)
        return Frame()

    scrape = Mock(side_effect=refused)
    monkeypatch.setattr("hirejutsu.sources.boards._scrape", scrape)
    monkeypatch.setattr("hirejutsu.commands.fetch.load_sources", lambda *args: [source(home)])
    before = logging.root.handlers
    result = run(home, capsys, command, "--fetch", code=1)
    assert "secret" not in str(result)
    assert logging.root.handlers is before
    assert scrape.call_count == 1
    with Store(home / "hirejutsu.db") as store:
        assert store.last_fetches()[0]["outcome"] == "failed"
        assert store.failed_sources() == ["indeed"]


def test_invalid_config_never_prints_the_yaml(home, capsys):
    (home / "config.yaml").write_text("token: [private", encoding="utf-8")
    assert run(home, capsys, code=1) == {"error": "invalid_config"}


def test_fill_reports_the_handoff_once_and_leaves_details_for_questions(home, capsys, monkeypatch):
    def review(settings, url, details, resume, letter, handoff):
        questions = [{"id": "why", "label": "Why Acme?", "kind": "text"}]
        handoff({"status": "needs_input", "reason": "required_fields", "filled": 3, "questions": questions})
        line = capsys.readouterr().out
        assert json.loads(line) == {"job_id": 1, "status": "needs_input", "reason": "required_fields", "questions": 1}
        with Store(home / "hirejutsu.db") as store:
            assert store.application(1)["running"]

    monkeypatch.setattr(lever_application, "run", review)
    assert run(home, capsys, "fill", "1", code=1)["reason"] == "not_prepared"
    run(home, capsys, "prepare", "1")
    assert main(["--home", str(home), "agent", "fill", "1"]) == 0
    assert capsys.readouterr() == ("", "")
    assert run(home, capsys, "questions", "1")["questions"][0]["label"] == "Why Acme?"
    with Store(home / "hirejutsu.db") as store:
        assert not store.application(1)["running"]
        assert store.get_job(1).status == "new"


def test_context_only_returns_matching_examples_for_one_job_on_request(home, capsys):
    (home / "resume.yaml").write_text("""
summaries: [private]
work:
  - title: Developer
    company: private
    bullets:
      - Built Python APIs with Django.
      - Built Python APIs with Django.
      - Ran a private book club.
      - Tuned SQL queries.
      - Automated Python releases.
      - Configured SQL reporting.
""", encoding="utf-8")
    with Store(home / "hirejutsu.db") as store:
        job = store.get_job(1)
        job.description = "Python, Django and SQL. private"
        store.upsert_jobs([job], datetime.now(timezone.utc))
        record(store, 1, [{"id": str(i), "kind": "text", "label": "Why here?"} for i in range(6)])
    assert run(home, capsys, "questions", "--context", code=1) == {"error": "context_requires_job"}
    assert "context" not in run(home, capsys, "questions", "1")
    first = run(home, capsys, "questions", "1", "--context")
    context = first["context"]
    assert context["company"] == "Acme" and "Python" in context["skills"]
    assert context["bullets"][0] == "Built Python APIs with Django."
    assert len(set(context["bullets"])) == len(context["bullets"]) == 3
    assert "context" not in run(home, capsys, "questions", "1", "--context", "--page", "2")
    assert run(home, capsys, "questions", "2", "--context") == {"questions": []}
    (home / "resume.yaml").unlink()
    assert run(home, capsys, "questions", "1", "--context")["context"]["bullets"] == []
