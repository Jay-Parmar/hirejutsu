import re
from datetime import datetime, timedelta, timezone

from hirejutsu.cli import main
from hirejutsu.models import Job, Match
from hirejutsu.outreach import sent_note
from hirejutsu.referrals import asked_note
from hirejutsu.store import Store

NOW = datetime.now(timezone.utc)


def days_ago(days):
    return NOW - timedelta(days=days)


def apply(store, name, source="lever", answer=None, days=10, **fields):
    """Save a job and apply to it days ago. An answer comes two days later."""
    store.upsert_jobs([Job(source, name, f"Engineer {name}", name, f"https://x/{name}", **fields)], days_ago(days))
    job_id = max(job.id for job in store.find_jobs())
    store.set_status(job_id, "applied", at=days_ago(days))
    if answer:
        store.set_status(job_id, answer, at=days_ago(days - 2))
    return job_id


def pick(store, job_id, score):
    store.record_picks(days_ago(10).date(), [Match(store.get_job(job_id), score)])


def stats(home, capsys) -> str:
    assert main(["--home", str(home), "stats"]) == 0
    return capsys.readouterr().out


def shows(out, *cells):
    """True when a line of out has these cells in order, with only spaces and table lines between them."""
    return re.search(r"\W+".join(re.escape(cell) for cell in cells), out) is not None


def test_stats_shows_the_answer_rate_on_career_pages_and_job_boards(tmp_path, capsys):
    with Store(tmp_path / "hirejutsu.db") as store:
        for number, answer in enumerate(["interview", "offer", "rejected", None, None, None]):
            apply(store, f"page{number}", "greenhouse", answer)
        for number, answer in enumerate(["interview", None, None, None, None]):
            apply(store, f"board{number}", "remoteok", answer)
    out = stats(tmp_path, capsys)
    assert "What gets answers" in out
    assert shows(out, "on a career page", "6", "3", "50%")
    assert shows(out, "on a job board", "5", "1", "20%")
    assert "referral" not in out


def test_stats_counts_referral_asks_recruiter_emails_and_alerts(tmp_path, capsys):
    with Store(tmp_path / "hirejutsu.db") as store:
        for number in range(5):
            job_id = apply(store, f"job{number}", answer="interview" if number < 2 else None)
            store.add_note(job_id, asked_note("Priya Sharma"), at=days_ago(10))
            store.add_note(job_id, sent_note(["jane@acme.com"]), at=days_ago(9))
            store.record_alerts([job_id], days_ago(10))
    out = stats(tmp_path, capsys)
    assert shows(out, "with a referral ask", "5", "2", "40%")
    assert shows(out, "with a recruiter email", "5", "2", "40%")
    assert shows(out, "from a fresh alert", "5", "2", "40%")


def test_stats_shows_the_answer_rate_by_how_soon_you_applied(tmp_path, capsys):
    with Store(tmp_path / "hirejutsu.db") as store:
        for number in range(5):
            apply(store, f"soon{number}", answer="interview" if number < 4 else None, posted_at=days_ago(10))
        for number in range(5):
            apply(store, f"late{number}", answer="rejected" if number < 1 else None, posted_at=days_ago(20))
    out = stats(tmp_path, capsys)
    assert shows(out, "within a day of posting", "5", "4", "80%")
    assert shows(out, "8 or more days after posting", "5", "1", "20%")
    assert "2 to 3 days" not in out


def test_stats_shows_the_answer_rate_by_the_score_of_the_pick(tmp_path, capsys):
    with Store(tmp_path / "hirejutsu.db") as store:
        for number in range(5):
            pick(store, apply(store, f"high{number}", answer="interview" if number < 1 else None), 0.72)
            pick(store, apply(store, f"mid{number}", answer="interview" if number < 4 else None), 0.55)
        apply(store, "never-picked")
    out = stats(tmp_path, capsys)
    assert shows(out, "to picks scoring 0.70 and up", "5", "1", "20%")
    assert shows(out, "to picks scoring 0.50 to 0.59", "5", "4", "80%")
    assert shows(out, "on a career page", "11", "5", "45%")


def test_groups_of_fewer_than_five_applications_are_too_few_to_tell(tmp_path, capsys):
    with Store(tmp_path / "hirejutsu.db") as store:
        for number in range(5):
            apply(store, f"page{number}", "greenhouse", "interview" if number < 2 else None)
        for number in range(4):
            apply(store, f"board{number}", "remoteok", "interview" if number < 2 else None)
    out = stats(tmp_path, capsys)
    assert shows(out, "on a career page", "5", "2", "40%")
    assert shows(out, "on a job board", "4", "2", "too few to tell")


def test_stats_shows_the_median_days_until_an_answer(tmp_path, capsys):
    with Store(tmp_path / "hirejutsu.db") as store:
        for number, wait in enumerate([2, 4, 9, 12, 30]):
            job_id = apply(store, f"job{number}", days=40)
            store.set_status(job_id, "interview", at=days_ago(40 - wait))
        apply(store, "quiet")
    assert "Median days until an answer: 9 (from 5 answers)" in stats(tmp_path, capsys)


def test_the_median_of_a_few_answers_is_too_few_to_tell(tmp_path, capsys):
    with Store(tmp_path / "hirejutsu.db") as store:
        apply(store, "a", answer="interview")
        store.set_status(apply(store, "b", days=20), "rejected", at=days_ago(13))
    assert "Median days until an answer: 4.5 (from 2 answers, too few to tell)" in stats(tmp_path, capsys)


def test_stats_says_what_counts_as_an_answer(tmp_path, capsys):
    with Store(tmp_path / "hirejutsu.db") as store:
        apply(store, "a")
    assert "An answer is an interview, offer or rejection" in stats(tmp_path, capsys)


def test_stats_leaves_out_what_gets_answers_without_applications(tmp_path, capsys):
    assert "What gets answers" not in stats(tmp_path, capsys)
