"""Portal coverage uses only recent picks and safe destination counts."""

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from hirejutsu.agent_coverage import public_host
from hirejutsu.cli import main
from hirejutsu.models import Job, Match
from hirejutsu.store import Store


def coverage(home, capsys, *args, code=0):
    assert main(["--home", str(home), "agent", "coverage", *args]) == code
    out, err = capsys.readouterr()
    assert not err
    assert all(token not in out for token in ("private", "://", "@", "/", "?", "#"))
    return json.loads(out)


def seed(store, links):
    jobs = [Job(source, str(i), "private role", "private company", url)
            for i, (source, url) in enumerate(links)]
    store.upsert_jobs(jobs, datetime.now(timezone.utc))
    return [Match(store.get_job(i), 0.8) for i in range(1, len(jobs) + 1)]


def test_empty_coverage_and_date_bounds(tmp_path, capsys):
    assert coverage(tmp_path, capsys) == {"days": 30, "picks": 0, "supported": 0, "manual": 0}
    assert coverage(tmp_path, capsys, "--days", "366", code=1) == {"error": "invalid_days"}


def test_only_verified_workday_postings_are_assisted(tmp_path, capsys):
    with Store(tmp_path / "hirejutsu.db") as store:
        matches = seed(store, [
            ("linkedin", "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Engineer_R1?token=private"),
            ("workday", "https://acme.wd5.myworkdayjobs.com/External"),
        ])
        store.record_picks(date.today(), matches)
    assert coverage(tmp_path, capsys) == {
        "days": 30, "picks": 2, "supported": 0, "manual": 1, "assisted": 1,
        "sources": {"linkedin": {"assisted": 1}, "workday": {"manual": 1}},
        "manual_hosts": {"acme.wd5.myworkdayjobs.com": 1},
    }


def test_recent_picks_use_the_destination_even_when_the_source_differs(tmp_path, capsys):
    with Store(tmp_path / "hirejutsu.db") as store:
        matches = seed(store, [
            ("linkedin", "https://jobs.lever.co/team/1?token=private"),
            ("linkedin", "https://JOBS.example.org/2#private"),
            ("lever", "https://jobs.lever.co/team/3"),
            ("indeed", "https://jobs.example.org/4?token=private"),
            ("workday", "https://team.myworkdayjobs.com/en-US/jobs/5"),
            ("linkedin", "https://older.example.org/6"),
            ("linkedin", "https://tomorrow.example.org/7"),
            ("linkedin", "https://unpicked.example.org/8"),
        ])
        today = date.today()
        store.record_picks(today, matches[:3])
        store.record_picks(today - timedelta(days=6), matches[3:5])
        store.record_picks(today - timedelta(days=7), matches[5:6])
        store.record_picks(today + timedelta(days=1), matches[6:7])
        plan = {"portal": "lever", "resume": {"path": "private"}, "url": "https://jobs.lever.co/team/1/apply"}
        store.prepare_application(1, plan)
        assert store.claim_application(1, plan)
        store.finish_application(1, {"status": "needs_input", "questions": [{"label": "private"}]})
        store.release_application(1)
        # A plan from a previous destination must not count for the new URL.
        plan = {**plan, "url": "https://jobs.lever.co/team/old/apply"}
        store.prepare_application(3, plan)
        assert store.claim_application(3, plan)
        store.finish_application(3, {"status": "ready_for_review"})
        store.release_application(3)
        store.set_status(1, "applied")
        store.set_status(2, "skipped")

    assert coverage(tmp_path, capsys, "--days", "7") == {
        "days": 7, "picks": 5, "supported": 2, "manual": 3,
        "portals": {"lever": 2}, "outcomes": {"lever": {"needs_input": 1}},
        "sources": {"linkedin": {"supported": 1, "manual": 1}, "indeed": {"manual": 1},
                    "lever": {"supported": 1}, "workday": {"manual": 1}},
        "manual_hosts": {"jobs.example.org": 2, "team.myworkdayjobs.com": 1},
    }


def test_backlog_is_bounded_and_unsafe_values_stay_out(tmp_path, capsys):
    links = [("private", f"https://h{i}.example.org/private") for i in range(10)]
    links.extend([("private", "https://h9.example.org/private/2"), ("private", "https://private@user.example.org")])
    with Store(tmp_path / "hirejutsu.db") as store:
        store.record_picks(date.today(), seed(store, links))
    data = coverage(tmp_path, capsys)
    assert data["manual"] == data["other_sources"] == 12
    assert data["other_manual"] == 3
    assert list(data["manual_hosts"].values()) == [2, 1, 1, 1, 1, 1, 1, 1]
    assert list(data["manual_hosts"]) == [f"h{i}.example.org" for i in [9, *range(7)]]


def test_source_summary_has_at_most_eight_entries(tmp_path, capsys):
    sources = ["indeed", "lever", "workday", "jobicy", "arbeitnow", "remotive", "linkedin", "oracle", "ashby"]
    with Store(tmp_path / "hirejutsu.db") as store:
        links = [(source, f"https://example.org/{i}") for i, source in enumerate(sources)]
        store.record_picks(date.today(), seed(store, links))
    result = coverage(tmp_path, capsys)
    assert list(result["sources"]) == sorted(sources)[:8]
    assert result["other_sources"] == 1


@pytest.mark.parametrize("link", [
    "file:///private", "https://name:private@example.org", "https://example.org:private/path",
    "https://127.0.0.1", "http://[::1]/", "https://[", "https://private.local", "https://localhost",
    "https://example.org\\private", "https://user%40example.org", "https://private\n.example.org",
    "https://" + "x" * 70 + ".org",
])
def test_unsafe_links_have_no_public_name(link):
    assert public_host(link) is None
