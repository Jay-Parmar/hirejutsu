"""Worker alerts refer to public row IDs only."""

from datetime import datetime, timezone

from hirejutsu import agent_worker, saved_searches, writing
from hirejutsu.models import Job
from hirejutsu.store import Store
from test_agent_worker import run
from test_applications_command import home
from test_writing_memory import ANSWER, app, open_form, remember


def test_draft_is_reported_once_and_invalidated_by_a_profile_change(app, capsys):
    field = open_form(app, 1)
    app.store.release_application(1)
    home = app.home
    first = run(home, capsys)
    assert run(home, capsys, "worker") == {"id": 1, "needs_input": [1]}
    draft = [{"job": 1, "rev": field["rev"], "text": "A private suggestion."}]
    writing.save(app, draft)
    inbox = run(home, capsys, "--since", first["rev"])
    assert inbox["drafts_ready"] == 1
    assert run(home, capsys, "--since", inbox["rev"]) == {}
    assert run(home, capsys, "worker") == {"id": 2, "drafts_ready": [1]}
    writing.save(app, draft)
    assert run(home, capsys, "worker") is None
    (home / "applicant.yaml").write_text("first_name: New\n", encoding="utf8")
    assert "drafts_ready" not in run(home, capsys)
    assert "drafts_ready" not in run(home, capsys, "worker")
    assert b"private" not in (home / agent_worker.LOG).read_bytes()


def test_unreadable_resume_bank_does_not_hide_matches_or_repeat_draft_alerts(app, capsys):
    field = open_form(app, 1)
    app.store.release_application(1)
    writing.save(app, [{"job": 1, "rev": field["rev"], "text": "A private suggestion."}])
    assert run(app.home, capsys, "worker")["drafts_ready"] == [1]
    saved_searches.create(app.store, "private", query="Lab", status="", age="", remote_only=False, open_only=True)
    app.store.upsert_jobs([Job("demo", "test", "Engineer", "Lab", "https://example.org/new")],
                          datetime.now(timezone.utc))
    bank = app.home / "resume.yaml"
    bank.write_text("private: [invalid", encoding="utf8")
    inbox = run(app.home, capsys)
    assert inbox["search_alerts"] == 1 and inbox["writing_unavailable"]
    event = run(app.home, capsys, "worker")
    assert event["search_alerts"] == [1] and event["writing_unavailable"]
    assert run(app.home, capsys, "worker") is None
    bank.unlink()
    recovered = run(app.home, capsys, "worker")
    assert not recovered["writing_unavailable"] and "drafts_ready" not in recovered


def test_remembered_suggestion_needs_review_without_an_extra_writer(app, capsys):
    remember(app)
    # Closing the first window invalidates its one-time approval.
    assert run(app.home, capsys, "worker")["drafts_ready"] == [1]
    open_form(app, 2)
    app.store.release_application(2)
    assert run(app.home, capsys, "worker")["drafts_ready"] == [2]
    assert run(app.home, capsys, "worker") is None
    assert ANSWER.encode() not in (app.home / agent_worker.LOG).read_bytes()


def test_search_replacements_under_the_same_highest_id_are_not_missed(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        number = saved_searches.create(store, "private", query="Test", status="new", age="",
                                       remote_only=False, open_only=True)
        store.upsert_jobs([Job("demo", str(n), "Test", "Lab", f"https://example.org/{n}") for n in range(3)],
                          datetime.now(timezone.utc))
        store.set_status(5, "saved")
        assert run(home, capsys, "worker")["search_alerts"] == [number]
        before = run(home, capsys)
        store.set_status(4, "saved")
        store.set_status(5, "new")
        assert run(home, capsys, "--since", before["rev"])["search_alerts"] == 1
        assert run(home, capsys, "worker") == {"search_alerts": [number], "id": 2}
        store.set_status(6, "saved")
        assert run(home, capsys, "worker") is None


def test_new_match_notifies_even_when_an_old_match_disappears(home, capsys):
    now = datetime.now(timezone.utc)
    with Store(home / "hirejutsu.db") as store:
        number = saved_searches.create(store, "private", query="Test", status="new", age="",
                                       remote_only=False, open_only=True)
        assert run(home, capsys, "worker") is None
        for n in range(2):
            key = str(n)
            store.upsert_jobs([Job("demo", key, "Test", "Lab", f"https://example.org/{key}")], now)
            if n:
                store.set_status(previous, "skipped")
            previous = store.conn.execute("SELECT MAX(id) FROM jobs").fetchone()[0]
            assert run(home, capsys, "worker") == {"search_alerts": [number], "id": n + 1}
            assert run(home, capsys)["search_alerts"] == 1
            assert run(home, capsys, "worker") is None
        saved_searches.mark_seen(store, number, previous)
        assert run(home, capsys, "worker") is None
        assert b"private" not in (home / agent_worker.LOG).read_bytes()
