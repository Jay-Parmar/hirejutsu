"""A worker tick and its durable, private change feed."""

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu import agent_run, agent_state, agent_worker, ai, applications
from hirejutsu.cli import main
from hirejutsu.models import Job
from hirejutsu.pipeline import FetchResult
from hirejutsu.store import Store
from test_applications_command import home


def run(home, capsys, *args, code=0):
    assert main(["--home", str(home), "agent", *args]) == code
    out, err = capsys.readouterr()
    assert not err
    assert str(home) not in out and "private" not in out and "resume.pdf" not in out
    return json.loads(out) if out else None


def test_unchanged_worker_is_silent_and_only_a_changed_job_is_reported(home, capsys, monkeypatch):
    (home / "config.yaml").write_text(
        "profile:\n  titles: [Backend Engineer]\nranking:\n  top: 1\nai:\n  enabled: true\n", encoding="utf-8"
    )
    monkeypatch.setattr(ai, "rerank", lambda *args: pytest.fail("model call"))
    monkeypatch.setattr(agent_run, "fetch_jobs", lambda app: pytest.fail("unexpected fetch"))
    monkeypatch.setattr(applications.lever_application, "run", lambda *args: pytest.fail("browser opened"))
    assert run(home, capsys, "events") == {}
    first = run(home, capsys, "worker")
    assert first == {"id": 1, "prepared": [1]}
    assert run(home, capsys, "worker") is None
    with Store(home / "hirejutsu.db") as store:
        plan = store.application(1)["plan"]
        assert store.claim_application(1, plan)
        store.finish_application(1, {"status": "needs_input", "questions": [
            {"id": "why", "label": "private", "kind": "text"}]})
        store.release_application(1)
    assert run(home, capsys, "worker", "--silent") is None
    assert run(home, capsys, "events", "--after", "1") == {
        "events": [{"id": 2, "needs_input": [1]}], "next_after": 2}
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "applied")
    assert run(home, capsys, "worker") == {"id": 3, "applied": [1]}
    assert run(home, capsys, "worker") is None
    assert run(home, capsys, "events", "--after", "3") == {}
    assert not (home / "reports").exists()
    assert b"private" not in (home / agent_worker.LOG).read_bytes()


def test_worker_reports_stale_locks_without_touching_a_live_review(home, capsys):
    run(home, capsys, "prepare", "1")
    with Store(home / "hirejutsu.db") as store, applications.runner_lock(home):
        assert store.claim_application(1, store.application(1)["plan"])
        store.finish_application(1, {"status": "ready_for_review"})
        assert run(home, capsys, "worker")["ready_for_review"] == [1]
        assert store.application(1)["running"]
    event = run(home, capsys, "worker")
    assert event["interrupted"] == 1 and event["ready_for_review"] == [1]
    assert run(home, capsys, "worker") is None


def test_worker_surfaces_errors_and_recovery_even_when_config_cannot_be_read(home, capsys):
    config = home / "config.yaml"
    config.write_text("profile: [private", encoding="utf-8")
    first = run(home, capsys, "worker", code=1)
    assert first == {"id": 1, "error": "invalid_config", "retry": "local"}
    assert run(home, capsys, "worker", "--silent", code=1) is None
    assert run(home, capsys, "events") == {"events": [first], "next_after": 1}
    config.write_text("resume: resume.pdf\n", encoding="utf-8")
    assert run(home, capsys, "worker") == {"id": 2, "resolved": True}


def test_fetch_failures_are_distinct_from_an_empty_success(home, capsys, monkeypatch):
    results = [FetchResult("lever", error="private")]
    monkeypatch.setattr(agent_run, "fetch_jobs", lambda app: results)
    out = run(home, capsys, "worker", "--fetch", code=1)
    assert out == {"id": 1, "error": "fetch_failed", "retry": "fetch"}
    assert run(home, capsys, "worker") is None
    assert run(home, capsys, "events", "--after", "1") == {}
    results.append(FetchResult("ashby", warning="private"))
    partial = run(home, capsys, "worker", "--fetch")
    assert partial == {"id": 2, "fetch": {"failed": 1, "warnings": 1}, "retry": "fetch"}
    results[:] = [FetchResult("ashby")]
    assert run(home, capsys, "worker", "--fetch") == {"id": 3, "resolved": True}
    assert run(home, capsys, "worker", "--fetch") is None


def test_worker_waits_for_failed_sources_and_keeps_checking_healthy_ones(home, capsys, monkeypatch):
    from hirejutsu.commands import fetch
    from hirejutsu.sources import Source

    calls = []

    class Demo(Source):
        name = "offline"

        def fetch(self):
            calls.append(self.name)
            return []

    class Other(Demo):
        name = "active"

    enabled = [Demo, Other]
    monkeypatch.setattr(fetch, "load_sources", lambda config, client, names: [
        cls(config, client) for cls in enabled])
    with Store(home / "hirejutsu.db") as store:
        store.log_fetch("offline", datetime.now(timezone.utc), 0, 0, 0, "private")
        assert run(home, capsys, "worker", "--fetch")["fetch"] == {"failed": 1}
        assert calls == ["active"]
        enabled.pop()
        assert run(home, capsys, "worker", "--fetch", code=1)["error"] == "fetch_failed"
        assert store.conn.execute("SELECT COUNT(*) FROM fetches").fetchone()[0] == 2
        with store.conn:
            store.conn.execute("UPDATE fetches SET started_at = ? WHERE source = 'offline'",
                               ((datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),))
        assert run(home, capsys, "worker", "--fetch")["resolved"]
        assert calls == ["active", "offline"]
        assert store.failed_sources() == []


def test_source_delay_doubles_caps_and_resets_after_partial_success(home):
    now = datetime.now(timezone.utc)
    with Store(home / "hirejutsu.db") as store:
        for minutes in [15, 30, 60, 120, 240, 480, 720, 720]:
            store.log_fetch("slow", now, 2, 0, 0, "offline")
            due = now + timedelta(minutes=minutes, seconds=2)
            assert store.retry_times(now) == {"slow": due}
            assert store.retry_times(due) == {}
            now = due
        store.log_fetch("slow", now, 0, 2, 0, warning="partial")
        assert store.retry_times(now) == {}
        store.log_fetch("slow", now, 0, 0, 0, "offline")
        assert store.retry_times(now) == {"slow": now + timedelta(minutes=15)}


def test_profile_and_day_changes_emit_one_event_each(home, capsys, monkeypatch):
    assert run(home, capsys, "worker") is None
    (home / "applicant.yaml").write_text("first_name: New\n", encoding="utf-8")
    assert run(home, capsys, "worker") == {"id": 1, "profile_changed": True}
    original = agent_state.snapshot
    tomorrow = datetime.now().astimezone() + timedelta(days=1)
    monkeypatch.setattr(agent_state, "snapshot", lambda app, now: original(app, tomorrow))
    assert run(home, capsys, "worker") == {"id": 2, "day": tomorrow.date().isoformat()}
    assert run(home, capsys, "worker") is None


def test_worker_pages_large_changes_and_recovers_a_lapsed_cursor(home, capsys, monkeypatch):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("lever", str(i), "Test", "Acme", f"https://jobs.lever.co/test/{i}")
                           for i in range(4, 24)], datetime.now(timezone.utc))
        for number in range(1, 24):
            store.prepare_application(number, {"doc": "private"})
    assert run(home, capsys, "worker") == {"id": 1, "prepared": list(range(1, 21)), "through": 2}
    monkeypatch.setattr(agent_worker, "PAGE", 1)
    assert run(home, capsys, "events")["more"] is True
    assert run(home, capsys, "events", "--after", "1") == {
        "next_after": 2, "events": [{"id": 2, "prepared": [21, 22, 23]}]}
    monkeypatch.setattr(agent_worker, "KEEP", 2)
    with Store(home / "hirejutsu.db") as store:
        for number in (21, 22):
            store.set_status(number, "skipped")
            assert run(home, capsys, "worker")["skipped"] == [number]
    assert run(home, capsys, "events", "--after", "1") == {"reset": True, "next_after": 4}
    assert run(home, capsys, "events", "--after", "7") == {"reset": True, "next_after": 4}


def test_busy_worker_leaves_jobs_untouched(home, capsys):
    db = sqlite3.connect(home / agent_worker.LOG)
    try:
        db.execute("BEGIN IMMEDIATE")
        assert run(home, capsys, "worker", code=1) == {"error": "worker_busy"}
    finally:
        db.close()


def test_wait_reads_only_the_change_log(home, capsys, monkeypatch):
    calls = []

    def read(path, after):
        calls.append((path, after))
        return {} if len(calls) == 1 else {"next_after": 3}

    monkeypatch.setattr(agent_worker, "read_events", read)
    monkeypatch.setattr(agent_worker.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(agent_state, "snapshot", lambda *args: pytest.fail("scanned the inbox while waiting"))
    assert run(home, capsys, "events", "--wait", "10", "--after", "2") == {"next_after": 3}
    assert calls == [(home / agent_worker.LOG, 2)] * 2
