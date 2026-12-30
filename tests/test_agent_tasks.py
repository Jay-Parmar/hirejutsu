"""Small, local snapshots for agents."""

import json
from datetime import datetime, timedelta

from hirejutsu import agent_worker, followups
from hirejutsu.app import App
from hirejutsu.cli import main
from hirejutsu.models import Job, Match
from hirejutsu.store import Store


def run(home, capsys, *args):
    assert main(["--home", str(home), "agent", *args]) == 0
    output = capsys.readouterr()
    assert output.err == ""
    line, = output.out.splitlines()
    return json.loads(line)


def seed(store, now, count):
    jobs = [Job("lever", str(i), f"Role {i}", "Acme", f"https://jobs.lever.co/acme/{i}") for i in range(1, count + 1)]
    store.upsert_jobs(jobs, now - timedelta(days=60))


def test_tasks_preview_oldest_first_without_recording_no_replies(tmp_path, capsys):
    now = datetime.now().astimezone()
    with Store(tmp_path / "hirejutsu.db") as store:
        seed(store, now, 7)
        store.set_status(1, "applied", at=now - timedelta(days=12))
        store.add_note(1, "Emailed jane@example.com", at=now - timedelta(days=11))
        store.add_note(2, "Asked Ravi for a referral", at=now - timedelta(days=15))
        store.set_status(3, "applied", at=now - timedelta(days=45))
        store.set_status(4, "applied", at=now - timedelta(days=40))
        store.add_note(4, "No reply after 21 days", at=now)
        store.set_status(5, "applied", at=now - timedelta(days=35))
        store.add_note(5, "No reply after 21 days", at=now - timedelta(days=2))
        store.set_status(6, "applied", at=now - timedelta(days=14))
        store.add_note(6, "Followed up", at=now)
        store.set_status(7, "applied", at=now)
        before = store.histories()
        for _ in range(2):
            assert run(tmp_path, capsys, "tasks") == {"due": [2, 1], "quiet": [3, 4]}
        assert store.histories() == before
    assert not (tmp_path / "reports").exists()


def test_asks_only_include_eligible_picks_once_per_job(tmp_path, capsys):
    now = datetime.now().astimezone()
    (tmp_path / "people.yaml").write_text("- {name: Asha, company: Acme}\n- {name: Ravi, company: Acme}\n",
                                          encoding="utf-8")
    with Store(tmp_path / "hirejutsu.db") as store:
        seed(store, now, 6)
        store.record_picks(now.date(), [Match(store.get_job(i), 0.5) for i in range(1, 6)])
        store.add_note(2, "Asked Asha for a referral", at=now)
        store.add_note(3, "Asked Asha for a referral", at=now)
        store.add_note(3, "Asked Ravi for a referral", at=now)
        store.set_status(4, "skipped", at=now)
        store.record_listings("lever", {"Acme": {f"lever:{i}" for i in (1, 2, 3, 4, 6)}}, now)
    assert run(tmp_path, capsys, "tasks") == {"ask": [1, 2]}


def test_tasks_page_across_groups_and_drop_empty_keys(tmp_path, capsys):
    now = datetime.now().astimezone()
    with Store(tmp_path / "hirejutsu.db") as store:
        seed(store, now, 13)
        for job_id in range(1, 14):
            days = 12 if job_id <= 9 else 40
            store.set_status(job_id, "applied", at=now - timedelta(days=days))
    assert run(tmp_path, capsys, "tasks") == {"due": list(range(1, 10)), "quiet": [10], "next": 2}
    assert run(tmp_path, capsys, "tasks", "--page", "2") == {"quiet": [11, 12, 13]}
    assert run(tmp_path, capsys, "tasks", "--page", "3") == {}


def test_task_cursor_tracks_kind_and_id_after_the_first_ten_disappear(tmp_path, capsys):
    now = datetime.now().astimezone()
    with Store(tmp_path / "hirejutsu.db") as store:
        seed(store, now, 13)
        for number in range(1, 14):
            days = 12 if number > 4 else 40
            store.set_status(number, "applied", at=now - timedelta(days=days))
        page = run(tmp_path, capsys, "tasks", "--after", "0")
        assert page == {"due": list(range(5, 14)), "quiet": [1], "next_after": "quiet.1"}
        for number in page["due"] + page["quiet"]:
            store.set_status(number, "skipped")
        assert run(tmp_path, capsys, "tasks", "--after", page["next_after"]) == {"quiet": [2, 3, 4]}


def test_stats_count_an_interview_once_even_after_an_offer(tmp_path, capsys):
    now = datetime.now().astimezone()
    with Store(tmp_path / "hirejutsu.db") as store:
        seed(store, now, 4)
        store.record_picks(now.date(), [Match(store.get_job(1), 0.7)])
        for status in ("applied", "interview", "offer"):
            store.set_status(1, status, at=now)
        store.set_status(2, "applied", note="Private note", at=now)
        store.set_status(3, "rejected", at=now)
    assert run(tmp_path, capsys, "stats") == {
        "jobs": 4, "picks": 1, "applications": 3, "interview_or_offer": 1, "response_pct": 33,
        "by_status": {"new": 1, "offer": 1, "applied": 1, "rejected": 1},
    }


def test_empty_store_has_no_tasks_or_response_rate(tmp_path, capsys):
    assert run(tmp_path, capsys, "tasks") == {}
    assert run(tmp_path, capsys, "stats") == {
        "jobs": 0, "picks": 0, "applications": 0, "interview_or_offer": 0, "by_status": {},
    }


def test_inbox_and_worker_notice_a_partial_followup_without_exposing_the_recipient(tmp_path, capsys):
    now = datetime.now().astimezone()
    app = App(tmp_path)
    with app.store as store:
        seed(store, now, 1)
        store.add_note(1, "Emailed one@example.org, two@example.org", at=now - timedelta(days=11))
        before = agent_worker.checkpoint(app)
        inbox = run(tmp_path, capsys)
        assert inbox["tasks"] == {"due": 1}
        assert run(tmp_path, capsys, "--since", inbox["rev"]) == {}
        page = run(tmp_path, capsys, "tasks", "--steps", "1")
        assert len(page["steps"]) == 2
        assert set(page["steps"][0]) == {"id", "kind", "due"}
        assert "example.org" not in json.dumps([page, before, inbox])
        followups.record_action(store, 1, followups.FOLLOWUPS_DEFAULTS, "done", page["steps"][1]["id"], now)
        assert run(tmp_path, capsys, "--since", inbox["rev"])["tasks"] == {"due": 1}
        assert list(agent_worker.differences(app, before, agent_worker.checkpoint(app))) == [("due", 1)]
        updated = run(tmp_path, capsys, "tasks", "--steps", "1")
        assert updated["steps"][1]["done"] == now.date().isoformat()


def test_steps_cursor_skips_completed_replies_even_with_one_group_email(tmp_path, capsys):
    now = datetime.now().astimezone()
    with Store(tmp_path / "hirejutsu.db") as store:
        seed(store, now, 1)
        store.add_note(1, "Emailed " + ", ".join(f"person{i}@example.org" for i in range(15)))
        args = ["tasks", "--steps", "1", "--after"]
        first = run(tmp_path, capsys, *args, "0")
        assert len(first["steps"]) == 10
        followups.record_action(store, 1, followups.FOLLOWUPS_DEFAULTS, "reply", first["steps"][0]["id"], now)
        last = run(tmp_path, capsys, *args, first["next_after"])
        assert len(last["steps"]) == 5
        assert len({row["id"] for row in first["steps"] + last["steps"]}) == 15
        assert "next_after" not in last
