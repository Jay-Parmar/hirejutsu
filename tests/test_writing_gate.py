"""Writing-only checks for local scripts."""

import io
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from hirejutsu import agent_jobs, writing
from hirejutsu.agent_common import AgentError
from hirejutsu.app import App
from hirejutsu.backup import snapshot_db
from hirejutsu.cli import main
from hirejutsu.models import Job
from hirejutsu.store import Store


def agent(home, capsys, *args, code=0):
    assert main(["--home", str(home), "agent", *args]) == code
    out, err = capsys.readouterr()
    assert err == "" and "private" not in out
    return json.loads(out) if out else None


def seed(home, counts):
    jobs = [Job("lever", str(i), "Engineer", f"Team {i}", f"https://jobs.lever.co/team/{i}",
                description="Build Python services.") for i in range(1, len(counts) + 1)]
    with Store(home / "hirejutsu.db") as db:
        db.upsert_jobs(jobs, datetime.now(timezone.utc))
        for number, count in enumerate(counts, 1):
            plan = {"url": jobs[number - 1].url + "/apply"}
            db.prepare_application(number, plan)
            assert db.claim_application(number, plan)
            fields = [{"id": "visa", "label": "Describe your visa status", "kind": "text"}]
            fields.extend({"id": f"q{i}", "label": f"Describe project {i}", "kind": "textarea",
                           "value": "private"} for i in range(count))
            db.finish_application(number, {"status": "needs_input", "reason": "required_fields", "questions": fields})
            db.release_application(number)


def test_silent_only_suppresses_empty_success(tmp_path, capsys):
    seed(tmp_path, [0])
    assert agent(tmp_path, capsys, "writing") == {"jobs": []}
    assert agent(tmp_path, capsys, "writing", "--silent", "--context") is None
    (tmp_path / "config.yaml").write_text("token: [private", encoding="utf-8")
    assert agent(tmp_path, capsys, "writing", "--silent", code=1) == {"error": "invalid_config"}


def test_quiet_scan_batches_draft_checks_and_loads_examples_once(tmp_path):
    seed(tmp_path, [1] * 100)
    bank = tmp_path / "resume.yaml"
    bank.write_text("work:\n  - title: Developer\n    company: Acme\n    bullets: [Built Python APIs.]\n")
    args = SimpleNamespace(id=None, after=0, context=True)
    app = App(tmp_path)
    with app.store as store:
        for _ in range(20):
            page = writing.pending(app, args)
            writing.save(app, [{"job": job["job"], "rev": job["fields"][0]["rev"], "text": "Private answer"}
                               for job in page["jobs"]])
    app = App(tmp_path)
    with app.store as store:
        queries = []
        with (patch.object(agent_jobs, "load_bank", wraps=agent_jobs.load_bank) as load,
              patch.object(agent_jobs, "examples_for", wraps=agent_jobs.examples_for) as build):
            store.conn.set_trace_callback(queries.append)
            assert writing.pending(app, args) == {"jobs": []}
            store.conn.set_trace_callback(None)
            assert len(queries) == 1
            load.assert_called_once_with(bank)
            build.assert_not_called()
            assert all("body" not in sql for sql in queries)
        bank.write_text(bank.read_text().replace("Built Python APIs.", "Built Python services."))
        args.id = 100
        [job] = writing.pending(app, args)["jobs"]
        assert job["context"]["bullets"] == ["Built Python services."]
        assert job["fields"][0]["rev"] != page["jobs"][-1]["fields"][0]["rev"]


def test_open_questions_refresh_only_changed_context(tmp_path):
    seed(tmp_path, [2, 2])
    args = SimpleNamespace(id=None, after=0, context=True)
    app = App(tmp_path)
    with app.store as store:
        first = writing.pending(app, args)
        with patch.object(agent_jobs, "examples_for", wraps=agent_jobs.examples_for) as build:
            assert writing.pending(app, args) == first
            build.assert_not_called()
            with store.conn:
                store.conn.execute("UPDATE jobs SET description = 'Build Ruby apps.' WHERE id = 2")
            one, two = writing.pending(app, args)["jobs"]
            assert one == first["jobs"][0]
            assert two["fields"][0]["rev"] != first["jobs"][1]["fields"][0]["rev"]
            assert build.call_count == 1 and build.call_args.args[0].id == 2
        with store.conn:
            store.conn.execute("UPDATE jobs SET status = 'applied' WHERE id = 2")
        assert store.conn.execute("SELECT COUNT(*) FROM writing_contexts").fetchone()[0] == 1


def test_snapshot_discards_writing_cache_claims_and_drafts(tmp_path):
    seed(tmp_path, [2])
    (tmp_path / "resume.yaml").write_text(
        "work:\n  - title: Developer\n    company: Acme\n    bullets: [Built Python cache marker.]\n")
    app = App(tmp_path)
    with app.store as store:
        page = writing.pending(app, SimpleNamespace(id=1, after=0, context=True, claim=True))
        field = page["jobs"][0]["fields"][0]
        writing.save(app, [{"job": 1, "rev": field["rev"], "text": "Draft marker", "claim": field["claim"]}])
        assert "cache marker" in store.conn.execute("SELECT context FROM writing_contexts").fetchone()[0]
        assert store.conn.execute("SELECT COUNT(*) FROM writing_claims").fetchone()[0] == 1
    path = tmp_path / "copy.db"
    snapshot_db(tmp_path / "hirejutsu.db", path)
    with Store(path) as copied:
        for table in ("writing_contexts", "writing_claims", "writing_drafts"):
            assert copied.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    assert b"cache marker" not in path.read_bytes() and b"Draft marker" not in path.read_bytes()


@pytest.mark.parametrize("warm_cache", [False, True])
def test_replaced_plan_clears_examples_and_rejects_a_late_cache_write(tmp_path, warm_cache):
    seed(tmp_path, [1])
    app = App(tmp_path)
    args = SimpleNamespace(id=None, after=0, context=True)
    with app.store as store:
        if warm_cache:
            writing.pending(app, args)
            assert store.conn.execute("SELECT 1 FROM writing_contexts").fetchone()
        (tmp_path / "resume.yaml").write_text(
            "work:\n  - title: Dev\n    bullets: [Built Python services.]\n")
        delayed = []
        list(writing._reviews(app, None, 0, pending_only=True, updates=delayed))
        assert len(delayed) == 1
        with Store(tmp_path / "hirejutsu.db") as other:
            original = other.application(1)
            plan = {**original["plan"], "version": 2}
            other.prepare_application(1, plan)
            assert not other.conn.execute("SELECT 1 FROM writing_contexts").fetchone()
            assert other.claim_application(1, plan)
            other.finish_application(1, original["result"])
            other.release_application(1)
        with store.conn:
            store.cache_writing_contexts(delayed)
        assert not store.conn.execute("SELECT 1 FROM writing_contexts").fetchone()
        assert writing.pending(app, args)["jobs"][0]["context"]["bullets"] == ["Built Python services."]


def test_a_delayed_scan_cannot_replace_newer_examples(tmp_path):
    seed(tmp_path, [1])
    app = App(tmp_path)
    with app.store as store:
        delayed = []
        list(writing._reviews(app, None, 0, pending_only=True, updates=delayed))
        (tmp_path / "resume.yaml").write_text(
            "work:\n  - title: Dev\n    bullets: [Built Python services.]\n")
        writing.pending(app, SimpleNamespace(id=None, after=0, context=True))
        with store.conn:
            store.cache_writing_contexts(delayed)
        assert "Built Python services." in store.conn.execute("SELECT context FROM writing_contexts").fetchone()[0]


def test_draft_batch_checks_all_forms_in_one_read_and_rejects_a_duplicate(tmp_path):
    seed(tmp_path, [5] * 5)
    bank = tmp_path / "resume.yaml"
    bank.write_text("work:\n  - title: Developer\n    company: Acme\n    bullets: [Built Python APIs.]\n")
    app = App(tmp_path)
    with app.store as store:
        page = writing.pending(app, SimpleNamespace(id=None, after=0, context=False))
        batch = [{"job": job["job"], "rev": field["rev"], "text": "Private answer", "evidence": [1]}
                 for job in reversed(page["jobs"]) for field in job["fields"]]
        assert len(batch) == 25
        with pytest.raises(AgentError, match="stale_question"):
            writing.save(app, [*batch[:-1], batch[0]])
        assert store.conn.execute("SELECT COUNT(*) FROM writing_drafts").fetchone()[0] == 0
        queries = []
        with patch.object(agent_jobs, "load_bank", wraps=agent_jobs.load_bank) as load:
            store.conn.set_trace_callback(queries.append)
            writing.save(app, batch)
            store.conn.set_trace_callback(None)
            load.assert_called_once_with(bank)
            reads = [sql for sql in queries if sql.lstrip().startswith("SELECT")]
            assert len(reads) == 1 and "body" not in reads[0]
        assert store.conn.execute("SELECT COUNT(*) FROM writing_drafts WHERE approved = 0").fetchone()[0] == 25
        queries.clear()
        store.conn.set_trace_callback(queries.append)
        assert writing.save(app, batch) == []
        store.conn.set_trace_callback(None)
        assert len([sql for sql in queries if sql.lstrip().startswith("SELECT")]) == 1
        assert all("body" not in sql for sql in queries)


@pytest.mark.parametrize("legacy", [True, False])
def test_retry_preserves_draft_and_conflicts_rollback_other_fields(tmp_path, legacy):
    seed(tmp_path, [2])
    (tmp_path / "resume.yaml").write_text(
        "work:\n  - title: Developer\n    company: Acme\n    bullets: [Built Python APIs.]\n")
    app = App(tmp_path)
    with app.store as store:
        first, other = writing.review(app, 1, internal=True)["fields"]
        draft = {"job": 1, "rev": first["rev"], "text": "First answer", "evidence": [1]}
        assert writing.save(app, [draft]) == [(1, first["key"])]
        if legacy:
            with store.conn:
                store.conn.execute("UPDATE writing_drafts SET answer_revision = NULL")
        assert writing.save(app, [{**draft, "text": " First answer ", "evidence": [1, 1]}]) == []
        for edit in ({"text": "Another writer"}, {"evidence": []}):
            with pytest.raises(AgentError, match="draft_conflict"):
                writing.save(app, [{**draft, "rev": other["rev"]}, {**draft, **edit}])
        saved, unsaved = writing.review(app, 1)["fields"]
        assert saved["text"] == draft["text"] and saved["evidence"] == [1]
        assert "text" not in unsaved


def test_only_new_writing_after_saving_a_draft(tmp_path, capsys, monkeypatch):
    seed(tmp_path, [1])
    (tmp_path / "resume.yaml").write_text(
        "work:\n  - title: Developer\n    company: Acme\n    bullets: [Built Python APIs.]\n", encoding="utf-8")
    job, = agent(tmp_path, capsys, "writing", "1", "--silent", "--context")["jobs"]
    assert job["context"]["bullets"] == ["Built Python APIs."]
    field, = job["fields"]
    assert set(field) == {"id", "label", "rev", "limit"}
    draft = {"job": 1, "rev": field["rev"], "text": "A private draft.", "evidence": [1]}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps([draft])))
    assert agent(tmp_path, capsys, "draft") == {"drafted": 1}
    assert agent(tmp_path, capsys, "writing", "--silent") is None
    with Store(tmp_path / "hirejutsu.db") as db:
        assert db.conn.execute("SELECT approved FROM writing_drafts").fetchone()[0] == 0


def test_concurrent_writers_reserve_disjoint_pages(tmp_path):
    seed(tmp_path, [1] * 9)
    start = Barrier(2)

    def claim():
        app = App(tmp_path)
        with app.store:
            start.wait(timeout=5)
            page = writing.pending(app, SimpleNamespace(id=None, after=0, context=False, claim=True))
            return {job["job"] for job in page["jobs"]}

    with ThreadPoolExecutor(max_workers=2) as workers:
        first, other = [future.result() for future in [workers.submit(claim), workers.submit(claim)]]
    assert sorted([len(first), len(other)]) == [4, 5]
    assert first.isdisjoint(other) and first | other == set(range(1, 10))


def test_expired_claim_cannot_write_or_release_a_new_claim(tmp_path, capsys, monkeypatch):
    seed(tmp_path, [1])
    now = 100000
    monkeypatch.setattr(writing, "time", SimpleNamespace(time=lambda: now))
    page = agent(tmp_path, capsys, "writing", "--claim")
    field = page["jobs"][0]["fields"][0]
    assert agent(tmp_path, capsys, "writing", "--silent") is None
    assert agent(tmp_path, capsys, "writing", "--claim") == {"jobs": []}
    app = App(tmp_path)
    with app.store:
        assert "claim" not in str(writing.review(app, 1))
        draft = {"job": 1, "rev": field["rev"], "text": "Draft"}
        with pytest.raises(AgentError, match="stale_claim"):
            writing.save(app, [draft])
        stale = {**draft, "claim": field["claim"]}
        now += writing.CLAIM_SECONDS
        with pytest.raises(AgentError, match="stale_claim"):
            writing.save(app, [stale])
        next_page = agent(tmp_path, capsys, "writing", "--claim")
        assert writing.release_claims(app, page) == 0
        with pytest.raises(AgentError, match="stale_claim"):
            writing.save(app, [stale])
        new = {**draft, "claim": next_page["jobs"][0]["fields"][0]["claim"]}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps([new])))
        assert agent(tmp_path, capsys, "draft") == {"drafted": 1}
        assert writing.release_claims(app, next_page) == 0
        assert writing.save(app, [new]) == []
        assert writing.review(app, 1)["fields"][0]["approved"] is False


def test_failed_batch_keeps_all_claims_until_release(tmp_path):
    seed(tmp_path, [6])
    app = App(tmp_path)
    with app.store:
        args = SimpleNamespace(id=1, after=0, context=False, claim=True)
        page = writing.pending(app, args)
        other = writing.pending(app, args)
        [last] = other["jobs"][0]["fields"]
        assert last["id"] == "q5"
        first = page["jobs"][0]["fields"][0]
        draft = {"job": 1, "rev": first["rev"], "text": "Answer", "claim": first["claim"]}
        with pytest.raises(AgentError, match="stale_claim"):
            writing.save(app, [draft, {**draft, "rev": last["rev"]}])
        assert writing.release_claims(app, page) == 5
        assert writing.release_claims(app, page) == 0
        assert writing.release_claims(app, other) == 1
        assert all("text" not in field for field in writing.review(app, 1)["fields"])


def test_repeat_oversized_forms_before_advancing_the_job_cursor(tmp_path, capsys, monkeypatch):
    seed(tmp_path, [1, 6, 5, 5, 5, 5, 1, 1, 1, 1, 1])
    page = agent(tmp_path, capsys, "writing", "--after", "1", "--silent")
    assert page["repeat_after_draft"] and "next_after" not in page
    assert [job["job"] for job in page["jobs"]] == [2, 3, 4, 5, 6]
    drafts = [{"job": job["job"], "rev": field["rev"], "text": "A private draft."}
              for job in page["jobs"] for field in job["fields"]]
    assert len(drafts) == 25
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(drafts)))
    assert agent(tmp_path, capsys, "draft") == {"drafted": 25}
    again = agent(tmp_path, capsys, "writing", "--after", "1", "--silent")
    assert [job["job"] for job in again["jobs"]] == [2, 7, 8, 9, 10]
    assert [field["id"] for field in again["jobs"][0]["fields"]] == ["q5"]
    assert again["next_after"] == 10 and "repeat_after_draft" not in again
    last = agent(tmp_path, capsys, "writing", "--after", str(again["next_after"]))
    assert [job["job"] for job in last["jobs"]] == [11]
    assert "next_after" not in last
    assert agent(tmp_path, capsys, "writing", "1", "--after", "1", "--silent") is None


@pytest.mark.parametrize("text,escaped", [
    ("x" * 3000, False), ("\u4e2d" * 4000, False), ("\U0001f600" * 2000, True),
])
def test_full_page_of_large_answers_fits_draft_input(tmp_path, capsys, monkeypatch, text, escaped):
    seed(tmp_path, [5] * 5)
    (tmp_path / "resume.yaml").write_text(
        "work:\n  - title: Dev\n    bullets: [Built Python tools., Built Python services., Built Python APIs.]\n")
    page = agent(tmp_path, capsys, "writing", "--claim")
    drafts = [{"job": job["job"], "rev": field["rev"], "claim": field["claim"], "text": text,
               "evidence": [1, 2, 3]} for job in page["jobs"] for field in job["fields"]]
    assert len(drafts) == 25
    raw = json.dumps(drafts, ensure_ascii=escaped).encode("utf-8") + b"\r\n"
    assert 65536 < len(raw) <= writing.MAX_DRAFT_BYTES
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(raw)))
    assert agent(tmp_path, capsys, "draft") == {"drafted": 25}
    app = App(tmp_path)
    with app.store:
        assert writing.review(app, 5)["fields"][-1]["text"] == text


@pytest.mark.parametrize("budget", [1000, 49000])
def test_small_reply_budget_does_not_skip_or_claim_unseen_fields(tmp_path, capsys, monkeypatch, budget):
    seed(tmp_path, [2, 3, 1, 1, 1, 1])
    seen = []
    for _ in range(10):
        page = agent(tmp_path, capsys, "writing", "--claim", "--max-bytes", str(budget))
        if not page["jobs"]:
            break
        batch = []
        for job in page["jobs"]:
            for field in job["fields"]:
                seen.append((job["job"], field["id"]))
                batch.append({"job": job["job"], "rev": field["rev"], "claim": field["claim"],
                              "text": "\u4e2d" * field["limit"]})
        if len(seen) < 9:
            assert page["repeat_after_draft"] and "next_after" not in page
        payload = json.dumps(batch) + "\r\n"
        assert len(payload.encode()) <= budget
        monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
        assert agent(tmp_path, capsys, "draft") == {"drafted": len(batch)}
    assert seen == [(1, "q0"), (1, "q1"), (2, "q0"), (2, "q1"), (2, "q2"),
                    (3, "q0"), (4, "q0"), (5, "q0"), (6, "q0")]


def test_invalid_reply_sizes_and_malformed_unicode_leave_question_available(tmp_path, capsys, monkeypatch):
    seed(tmp_path, [1])
    assert agent(tmp_path, capsys, "writing", "--max-bytes", "1", "--claim", code=1) == {
        "error": "draft_budget_too_small"}
    field = agent(tmp_path, capsys, "writing")["jobs"][0]["fields"][0]
    draft = {"job": 1, "rev": field["rev"], "text": "\ud800"}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps([draft])))
    assert agent(tmp_path, capsys, "draft", code=1) == {"error": "invalid_answer"}
    monkeypatch.setattr(sys, "stdin", io.StringIO("\u4e2d" * (writing.MAX_DRAFT_BYTES // 3 + 1)))
    assert agent(tmp_path, capsys, "draft", code=1) == {"error": "drafts_too_large"}
    assert agent(tmp_path, capsys, "writing")["jobs"][0]["fields"] == [field]
