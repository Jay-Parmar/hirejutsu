"""What the What works part of Insights gets: how your applications went, as hirejutsu stats shows it."""

from datetime import date, datetime, timedelta, timezone

import pytest

from hirejutsu import usage
from hirejutsu.models import Job, Match
from hirejutsu.referrals import asked_note
from hirejutsu.skips import skipped_note
from hirejutsu.store import Store
from test_application_receipts import JOB, PLAN, review
from uiclient import AppClient

NOW = datetime.now(timezone.utc)


def days_ago(days):
    return NOW - timedelta(days=days)


def apply(store, name, source="lever", answer=None, days=10, company=None):
    """Save a job and apply to it days ago. An answer comes two days later."""
    store.upsert_jobs([Job(source, name, f"Engineer {name}", company or name, f"https://x/{name}")], days_ago(days))
    job_id = max(job.id for job in store.find_jobs())
    store.set_status(job_id, "applied", at=days_ago(days))
    if answer:
        store.set_status(job_id, answer, at=days_ago(days - 2))
    return job_id


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "hirejutsu.db") as store:
        yield store


@pytest.fixture
def client(tmp_path):
    with AppClient(tmp_path) as client:
        yield client


def monday(day: date) -> str:
    start = day - timedelta(days=day.weekday())
    return f"{start.day} {start:%b}"


def test_automation_summary_has_no_answers_or_prompts(store, client):
    for status, seconds in [("ready_for_review", 4), ("needs_input", 10), ("needs_input", 1)]:
        usage.handoff(store, "lever", {"status": status, "reason": "required_fields", "questions": ["private"]}, seconds)
    usage.reuse(store, "score", 4)
    data = client.get("/api/automation")
    assert data["tasks"][0]["reused"] == 4
    assert data["portals"] == [
        {"portal": "lever", "runs": 3, "ready": 1, "seconds": 5.0, "issue": "required_fields"}
    ]
    assert "private" not in str(data)
    assert data["interventions"] == [{"portal": "lever", "reason": "required_fields", "attempts": 2}]
    assert data["weeks"] == [{"ready": 1, "runs": 3}, {"ready": 0, "runs": 0}]


def test_automation_compares_adjacent_weeks_without_double_counting(store, client):
    with store.conn:
        for days in (-1, 0, 6, 7, 13, 14, 29, 30):
            day = (date.today() - timedelta(days=days)).isoformat()
            store.conn.execute("INSERT INTO form_usage VALUES (?, 'lever', 'ready_for_review', '', 1, 1)", (day,))
    usage.handoff(store, "ashby", {"status": "needs_user", "reason": "form_changed"}, 5)
    data = client.get("/api/automation")
    assert data["weeks"] == [{"ready": 2, "runs": 3}, {"ready": 2, "runs": 2}]
    assert sum(row["runs"] for row in data["portals"]) == 7
    assert data["interventions"] == [{"portal": "ashby", "reason": "form_changed", "attempts": 1}]


def test_stats_before_any_application(client):
    data = client.get("/api/stats")
    assert data["statuses"] == [{"status": status, "jobs": 0} for status in
                                ("new", "saved", "applied", "interview", "offer", "rejected", "skipped")]
    assert [week["applied"] for week in data["weeks"]] == [0] * 8
    assert data["weeks"][-1]["week"] == monday(date.today())
    assert (data["applied"], data["rate"], data["picks"], data["top"]) == (0, "", 0, [])
    assert (data["answers"], data["median"], data["skips"], data["recent"]) == ([], "", [], 30)


def test_stats_show_only_the_current_confirmed_resume(client, store):
    store.upsert_jobs([JOB], NOW)
    review(store)
    store.set_status(1, "applied", confirm_plan=PLAN)
    store.set_status(1, "interview")
    store.set_status(1, "offer")
    [row] = client.get("/api/stats")["resumes"]
    assert row.pop("window") == {"mature": 0, "interviews": 0, "offers": 0, "positive": 0,
                                 "rates": {"interviews": None, "offers": None, "positive": None}}
    assert row == {"name": "one.pdf", "version": "aaaaaaaa", "jobs": 1,
                   "interviews": 1, "offers": 1, "waiting": 0}
    store.set_status(1, "new")
    store.set_status(1, "applied")
    assert client.get("/api/stats")["resumes"] == []


def test_versions_compare_only_confirmed_bytes_and_full_windows(client, store, tmp_path):
    (tmp_path / "config.yaml").write_text("learning:\n  wait_days: 7\n  enabled: false\n", encoding="utf-8")
    for number in range(1, 9):
        found = Job("lever", str(number), "Engineer", f"Co {number}", f"https://jobs.lever.co/x/{number}")
        store.upsert_jobs([found], days_ago(20))
        name = "renamed" if number == 2 else "one"
        digest = ("c" if number == 7 else "a") * 64
        plan = {**PLAN, "job_key": found.key, "url": found.url,
                "resume": {"path": f"private/{name}.pdf", "sha256": digest}}
        store.prepare_application(number, plan)
        assert store.claim_application(number, plan)
        store.finish_application(number, {"status": "ready_for_review"})
        store.release_application(number)
        age = 2 if number == 6 else 10
        store.set_status(number, "applied", at=days_ago(age), confirm_plan=plan if number != 8 else None)
        if number in (1, 2, 3, 6, 7, 8):
            store.set_status(number, "interview", at=days_ago(1 if number == 3 else age - 1))
        if number == 1:
            store.set_status(number, "offer", at=days_ago(3))
        if number == 4:
            store.set_status(number, "rejected", at=days_ago(7))
    data = client.get("/api/stats")
    original, changed = data["resumes"]
    assert "private" not in str(data["resumes"])
    assert "a" * 64 not in str(data["resumes"])
    assert (original["name"], original["jobs"], original["interviews"], original["offers"]) == ("one.pdf", 6, 4, 1)
    assert original["window"] == {"mature": 5, "interviews": 2, "offers": 1, "positive": 2,
                                  "rates": {"interviews": "40%", "offers": "20%", "positive": "40%"}}
    assert (changed["name"], changed["version"], changed["jobs"]) == ("one.pdf", "cccccccc", 1)
    assert changed["window"]["rates"]["positive"] is None
    comparison = data["comparison"]
    assert comparison["days"] == 7 and comparison["enabled"] is False
    [channel] = comparison["channels"]
    assert (channel["label"], channel["jobs"], channel["window"]["mature"]) == ("on a career page", 8, 7)
    assert channel["window"]["positive"] == 4


def test_stats_counts_the_jobs_of_each_status_and_the_applications_of_each_week(client, store):
    apply(store, "a", days=0)
    apply(store, "b", answer="interview", days=7)
    apply(store, "c", days=7)
    store.upsert_jobs([Job("lever", "d", "Engineer d", "d", "https://x/d")], NOW)
    data = client.get("/api/stats")
    assert {row["status"]: row["jobs"] for row in data["statuses"]} == {
        "new": 1, "saved": 0, "applied": 2, "interview": 1, "offer": 0, "rejected": 0, "skipped": 0,
    }
    assert [week["applied"] for week in data["weeks"]] == [0, 0, 0, 0, 0, 0, 2, 1]
    assert data["weeks"][-2]["week"] == monday(date.today() - timedelta(days=7))


def test_outcomes_without_dates_count_towards_response_rate_but_not_weekly_submissions(client, store):
    apply(store, "first", days=7)
    for index, outcome in enumerate(("interview", "offer", "rejected"), start=2):
        store.upsert_jobs([Job("demo", str(index), "Engineer", "Acme", f"https://x/{index}")], NOW)
        store.set_status(index, outcome)
    data = client.get("/api/stats")
    assert (data["applied"], data["rate"]) == (4, "50%")
    assert [week["applied"] for week in data["weeks"]] == [0, 0, 0, 0, 0, 0, 1, 0]
    assert [data["weeks"][-1][status] for status in ("interview", "offer", "rejected")] == [1, 1, 1]


def test_weekly_activity_uses_first_outcome_dates_on_the_current_attempt(client, store):
    first = apply(store, "first", days=14)
    store.set_status(first, "interview", at=days_ago(7))
    store.set_status(first, "interview", at=NOW)
    store.set_status(first, "offer", at=NOW)
    second = apply(store, "second", days=14)
    store.set_status(second, "rejected", at=days_ago(7))
    store.set_status(second, "applied", at=NOW)
    store.set_status(second, "interview", at=NOW + timedelta(days=1))
    weeks = client.get("/api/stats")["weeks"]
    assert [row["applied"] for row in weeks[-3:]] == [1, 0, 1]
    assert [row["interview"] for row in weeks[-3:]] == [0, 1, 0]
    assert [row["offer"] for row in weeks[-3:]] == [0, 0, 1]
    assert [row["rejected"] for row in weeks[-3:]] == [0, 0, 0]


def test_stats_gives_the_response_rate_the_picks_shown_and_the_top_companies(client, store):
    for number in range(3):
        apply(store, f"acme{number}", company="Acme", answer="offer" if number == 0 else None)
    apply(store, "globex", company="Globex", answer="rejected")
    store.record_picks(date.today(), [Match(store.get_job(1), 0.7)])
    data = client.get("/api/stats")
    assert (data["applied"], data["rate"]) == (4, "25%")
    assert data["response"] == "1 of 4 applications got an interview or offer"
    assert data["picks"] == 1
    assert data["top"] == ["Acme (3)", "Globex (1)"]


def test_stats_shows_what_gets_answers_with_a_rate_for_groups_big_enough(client, store):
    for number, answer in enumerate(["interview", "offer", "rejected", None, None, None]):
        apply(store, f"page{number}", "greenhouse", answer)
    for number, answer in enumerate(["interview", None, None, None]):
        job_id = apply(store, f"board{number}", "remoteok", answer)
        store.add_note(job_id, asked_note("Priya Sharma"), at=days_ago(10))
    channels, timing = client.get("/api/stats")["answers"]
    assert channels == [
        {"label": "on a career page", "jobs": 6, "answers": 3, "rate": "50%", "share": 0.5},
        {"label": "on a job board", "jobs": 4, "answers": 1, "rate": "too few to tell", "share": None},
        {"label": "with a referral ask", "jobs": 4, "answers": 1, "rate": "too few to tell", "share": None},
    ]
    assert timing == [{"label": "posting date unknown", "jobs": 10, "answers": 4, "rate": "40%", "share": 0.4}]


def test_stats_shows_what_gets_answers_by_the_score_of_the_pick(client, store):
    for number in range(5):
        job_id = apply(store, f"high{number}", answer="interview" if number < 2 else None)
        store.record_picks(days_ago(10).date(), [Match(store.get_job(job_id), 0.72)])
    assert client.get("/api/stats")["answers"][-1] == [
        {"label": "to picks scoring 0.70 and up", "jobs": 5, "answers": 2, "rate": "40%", "share": 0.4},
    ]


def test_stats_gives_the_median_days_until_an_answer(client, store):
    for number, wait in enumerate([2, 4, 9, 12, 30]):
        job_id = apply(store, f"job{number}", days=40)
        store.set_status(job_id, "interview", at=days_ago(40 - wait))
    assert client.get("/api/stats")["median"] == "Median days until an answer: 9 (from 5 answers)"


def test_the_median_of_a_few_answers_is_too_few_to_tell(client, store):
    apply(store, "a", answer="interview")
    assert client.get("/api/stats")["median"] == "Median days until an answer: 2 (from 1 answer, too few to tell)"


def skip(store, name: str, reason: str) -> None:
    store.upsert_jobs([Job("lever", name, f"Engineer {name}", f"Company {name}", f"https://x/{name}")], NOW)
    job_id = max(job.id for job in store.find_jobs())
    store.set_status(job_id, "skipped")
    store.add_note(job_id, skipped_note(reason))


def test_stats_gives_the_reasons_you_skipped_for_with_a_setting_to_try(client, store):
    for number in range(3):
        skip(store, f"senior{number}", "too senior")
    for number, reason in enumerate(["pay", "night shifts", "travel", "contract", "agency", "fintech"]):
        skip(store, f"other{number}", reason)
    rows = client.get("/api/stats")["skips"]
    assert rows[0] == {"reason": "too senior", "skips": 3, "tip": "try ranking.max_years_over: 2"}
    assert len(rows) == 5 and all(row["skips"] == 1 and row["tip"] == "" for row in rows[1:])
