from datetime import datetime, timedelta, timezone

import pytest
import yaml

from hirejutsu.companies import ATSES
from hirejutsu.config import template
from hirejutsu.learning import (
    LEARNING_DEFAULTS,
    Application,
    Lessons,
    Outcomes,
    application,
    answer_days,
    better_channel,
    by_channel,
    by_score,
    by_timing,
    channel,
    ignored_companies,
    load_applications,
    outcomes,
)
from hirejutsu.models import Job, Match
from hirejutsu.outreach import sent_note
from hirejutsu.referrals import asked_note
from hirejutsu.store import Store

NOW = datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc)


def job(name, source="lever", **kwargs):
    fields = {"title": f"Engineer {name}", "company": name, "url": f"https://x/{name}"}
    fields.update(kwargs)
    return Job(source, name, **fields)


def days_ago(days):
    return NOW - timedelta(days=days)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def ids(store):
    return {stored.external_id: stored.id for stored in store.find_jobs()}


def applied_to(name, source="lever", answer_after=None, posted_at=None, **fields):
    """An application made ten days ago to a job first seen that day, answered answer_after days later."""
    answered = None if answer_after is None else days_ago(10 - answer_after)
    found = job(name, source, first_seen=days_ago(10), posted_at=posted_at)
    return Application(found, days_ago(10), answered, **fields)


def counts(groups):
    """Each group's label with its number of applications and answers."""
    return {group.label: (len(group.applications), group.answers) for group in groups}


def test_each_application_knows_when_you_applied_and_when_they_answered(store):
    store.upsert_jobs([job("a"), job("b"), job("c")], days_ago(30))
    found = ids(store)
    store.set_status(found["a"], "saved", at=days_ago(20))
    store.set_status(found["a"], "applied", at=days_ago(19))
    store.set_status(found["a"], "interview", at=days_ago(10))
    store.set_status(found["a"], "rejected", at=days_ago(5))
    store.set_status(found["b"], "applied", at=days_ago(3))
    store.set_status(found["c"], "skipped", at=days_ago(3))
    applications = load_applications(store)
    assert [(application.job.external_id, application.applied, application.answered)
            for application in applications] == [("a", days_ago(19), days_ago(10)), ("b", days_ago(3), None)]


@pytest.mark.parametrize("reset", ["new", "saved", "skipped"])
def test_reset_starts_a_fresh_attempt_and_keeps_earlier_history(store, reset):
    store.upsert_jobs([job("a")], days_ago(50))
    store.record_picks(days_ago(48).date(), [Match(store.get_job(1), 0.8)])
    store.record_alerts([1], days_ago(48))
    store.add_note(1, asked_note("Priya Sharma"), at=days_ago(46))
    store.set_status(1, "applied", at=days_ago(45))
    store.set_status(1, "interview", at=days_ago(38))
    store.set_status(1, reset, at=days_ago(35))
    store.add_note(1, sent_note(["new@example.org"]), at=days_ago(2))
    store.set_status(1, "applied", at=days_ago(1))
    assert store.applications() == [("a", days_ago(1), False)]
    [current] = load_applications(store)
    assert (current.applied, current.answered) == (days_ago(1), None)
    assert (current.asked, current.emailed, current.alerted, current.score) == (False, True, False, None)
    assert len(store.history(1)) == 6


def test_applying_after_a_rejection_only_counts_the_new_outcome(store):
    store.upsert_jobs([job("a")], days_ago(50))
    for status in ("applied", "interview", "rejected", "applied"):
        store.set_status(1, status, at=NOW)
    assert store.applications() == [("a", NOW, False)]
    [current] = load_applications(store)
    assert current.answered is None


def test_a_rejection_is_an_answer(store):
    store.upsert_jobs([job("a")], days_ago(30))
    store.set_status(ids(store)["a"], "applied", at=days_ago(9))
    store.set_status(ids(store)["a"], "rejected", at=days_ago(2))
    [application] = load_applications(store)
    assert application.answered == days_ago(2)


def test_a_referral_ask_counts_when_made_before_or_soon_after_applying(store):
    store.upsert_jobs([job("before"), job("soon"), job("late"), job("none")], days_ago(30))
    found = ids(store)
    for job_id in found.values():
        store.set_status(job_id, "applied", at=days_ago(20))
    store.add_note(found["before"], asked_note("Priya Sharma"), at=days_ago(22))
    store.add_note(found["soon"], asked_note("Priya Sharma"), at=days_ago(17))
    store.add_note(found["late"], asked_note("Priya Sharma"), at=days_ago(10))
    store.add_note(found["none"], "recruiter called", at=days_ago(19))
    asked = {application.job.external_id: application.asked for application in load_applications(store)}
    assert asked == {"before": True, "soon": True, "late": False, "none": False}


def test_a_recruiter_email_counts_when_sent_before_or_soon_after_applying(store):
    store.upsert_jobs([job("soon"), job("late"), job("asked")], days_ago(30))
    found = ids(store)
    for job_id in found.values():
        store.set_status(job_id, "applied", at=days_ago(20))
    store.add_note(found["soon"], sent_note(["jane@acme.com"]), at=days_ago(19))
    store.add_note(found["late"], sent_note(["jane@acme.com"]), at=days_ago(5))
    store.add_note(found["asked"], asked_note("Priya Sharma"), at=days_ago(19))
    emailed = {application.job.external_id: application.emailed for application in load_applications(store)}
    assert emailed == {"soon": True, "late": False, "asked": False}


def test_an_application_knows_when_the_job_came_from_a_fresh_alert(store):
    store.upsert_jobs([job("alerted"), job("picked")], days_ago(30))
    found = ids(store)
    store.record_alerts([found["alerted"]], days_ago(30))
    for job_id in found.values():
        store.set_status(job_id, "applied", at=days_ago(29))
    alerted = {application.job.external_id: application.alerted for application in load_applications(store)}
    assert alerted == {"alerted": True, "picked": False}


def test_an_application_keeps_the_score_the_job_was_picked_with(store):
    store.upsert_jobs([job("picked"), job("found")], days_ago(30))
    found = ids(store)
    store.record_picks(days_ago(30).date(), [Match(store.get_job(found["picked"]), 0.64)])
    for job_id in found.values():
        store.set_status(job_id, "applied", at=days_ago(29))
    scores = {application.job.external_id: application.score for application in load_applications(store)}
    assert scores == {"picked": 0.64, "found": None}


@pytest.mark.parametrize("source", ATSES)
def test_jobs_from_the_ats_sources_come_from_career_pages(source):
    assert channel(source) == "career page"


@pytest.mark.parametrize("source", ["linkedin", "naukri", "indeed", "remoteok", "weworkremotely", "hackernews"])
def test_jobs_from_the_big_and_remote_boards_come_from_job_boards(source):
    assert channel(source) == "job board"


def test_applications_group_by_where_and_how_you_applied():
    applications = [
        applied_to("a", "greenhouse", answer_after=3, asked=True),
        applied_to("b", "workday", emailed=True),
        applied_to("c", "remoteok", answer_after=5, asked=True, emailed=True, alerted=True),
    ]
    assert counts(by_channel(applications)) == {
        "on a career page": (2, 1),
        "on a job board": (1, 1),
        "with a referral ask": (2, 2),
        "with a recruiter email": (2, 1),
        "from a fresh alert": (1, 1),
    }


def test_a_group_knows_its_answer_rate():
    [career, board, *_] = by_channel([applied_to("a", answer_after=1), applied_to("b"), applied_to("c")])
    assert round(career.rate, 2) == 0.33
    assert board.rate == 0.0


def test_applications_group_by_how_soon_after_posting_you_applied():
    applications = [
        applied_to("seen"),
        applied_to("next", posted_at=days_ago(11), answer_after=4),
        applied_to("two", posted_at=days_ago(12)),
        applied_to("three", posted_at=days_ago(13)),
        applied_to("week", posted_at=days_ago(17), answer_after=2),
        applied_to("late", posted_at=days_ago(18)),
        applied_to("future", posted_at=days_ago(9)),
    ]
    assert counts(by_timing(applications)) == {
        "within a day of posting": (1, 1),
        "posting date unknown": (2, 0),
        "2 to 3 days after posting": (2, 0),
        "4 to 7 days after posting": (1, 1),
        "8 or more days after posting": (1, 0),
    }


def test_manual_channels_do_not_inflate_job_board_or_same_day_results(store):
    store.upsert_jobs([job("a", "manual"), job("b", "lever"), job("c", "manual")], days_ago(1))
    store.set_status(1, "applied", at=days_ago(10))
    store.set_status(2, "applied", at=days_ago(10), channel="referral")
    store.set_status(3, "applied", at=days_ago(10), channel="career")
    store.record_picks(days_ago(1).date(), [Match(store.get_job(2), 0.91)])
    store.record_alerts([2], days_ago(1))
    apps = load_applications(store)
    assert not any(app.alerted or app.score for app in apps)
    groups = counts(by_channel(apps))
    assert groups["channel unknown"] == groups["by referral"] == groups["on a career page"] == (1, 0)
    assert groups["on a job board"] == (0, 0)
    assert counts(by_timing(apps))["posting date unknown"] == (3, 0)


def test_applications_group_by_the_score_the_job_was_picked_with():
    applications = [
        applied_to("top", score=0.81, answer_after=6),
        applied_to("edge", score=0.7),
        applied_to("good", score=0.64),
        applied_to("fair", score=0.5, answer_after=3),
        applied_to("low", score=0.38),
        applied_to("never"),
    ]
    assert counts(by_score(applications)) == {
        "to picks scoring 0.70 and up": (2, 1),
        "to picks scoring 0.60 to 0.69": (1, 0),
        "to picks scoring 0.50 to 0.59": (1, 1),
        "to picks scoring below 0.50": (1, 0),
    }


def test_days_until_an_answer_leave_out_jobs_marked_answered_right_away():
    marked = Application(job("marked", first_seen=days_ago(10)), days_ago(10), days_ago(10))
    applications = [applied_to("a", answer_after=2), applied_to("b", answer_after=9), applied_to("c"), marked]
    assert answer_days(applications) == [2, 9]


def test_a_job_counts_from_when_it_was_first_seen_when_that_was_before_its_post_date(store):
    store.upsert_jobs([job("a", posted_at=days_ago(2))], days_ago(9))
    store.set_status(ids(store)["a"], "applied", at=days_ago(1))
    [application] = load_applications(store)
    assert application.days_after_posting == 8


def applied_at(company, days=40, answer_after=None, source="lever"):
    """An application to a job at company made days ago."""
    answered = None if answer_after is None else days_ago(days - answer_after)
    return Application(job(f"{company}{days}", source, company=company), days_ago(days), answered)


def test_a_company_that_answered_none_of_three_old_applications_is_ignoring_you():
    applications = [applied_at("Globex Pvt Ltd", days) for days in (40, 50, 60)] + [applied_at("Initech")]
    assert ignored_companies(applications, LEARNING_DEFAULTS, NOW) == {"globex": 3}


def test_one_answer_or_too_little_waiting_means_a_company_is_not_ignoring_you():
    answered = [applied_at("Acme", 40), applied_at("Acme", 50), applied_at("Acme", 60, answer_after=20)]
    recent = [applied_at("Hooli", 40), applied_at("Hooli", 50), applied_at("Hooli", 10)]
    assert ignored_companies(answered + recent, LEARNING_DEFAULTS, NOW) == {}


def test_jobs_at_a_company_that_ignores_you_lose_the_penalty():
    matches = [Match(job("a", company="Globex"), 0.7, ["Skills: Python (1 of 2)"]), Match(job("b"), 0.65)]
    moved = Lessons(LEARNING_DEFAULTS, ignored={"globex": 4}).rerank(matches)
    assert [(match.job.external_id, match.score) for match in moved] == [("b", 0.65), ("a", 0.6)]
    assert moved[1].reasons == ["No answer to 4 applications here", "Skills: Python (1 of 2)"]


def test_the_matches_stay_as_they_are_when_nothing_was_learned():
    matches = [Match(job("a"), 0.5), Match(job("b"), 0.6)]
    assert Lessons(LEARNING_DEFAULTS).rerank(matches) is matches


def several(source, count, positives, days=40):
    return [Application(job(f"{source}{n}", source), days_ago(days),
                        milestones={"interview": days_ago(days - 3)} if n < positives else {})
            for n in range(count)]


def test_boost_only_when_the_positive_rate_is_at_least_double():
    assert better_channel(several("greenhouse", 10, 4) + several("remoteok", 12, 2), NOW, 30) == (
        "career page", "Interview or offer within 30 days on career pages 4/10 (40%), job boards 2/12 (17%)")
    assert better_channel(several("greenhouse", 10, 1) + several("remoteok", 10, 2), NOW, 30)[0] == "job board"


@pytest.mark.parametrize("pages, page_answers, boards, board_answers",
                         [(9, 4, 10, 1), (10, 4, 9, 1), (10, 3, 10, 2), (10, 0, 10, 0)])
def test_no_channel_is_better_with_too_few_applications_or_close_rates(pages, page_answers, boards, board_answers):
    applications = several("greenhouse", pages, page_answers) + several("remoteok", boards, board_answers)
    assert better_channel(applications, NOW, 30) is None


def test_a_quick_answer_still_needs_a_complete_response_window():
    recent = several("remoteok", 10, 8, days=29)
    pages = several("greenhouse", 10, 3)
    assert better_channel(recent + pages, NOW, 30) is None
    assert better_channel(recent + pages, NOW + timedelta(days=1), 30)[0] == "job board"
    assert better_channel(recent + pages, NOW, 7)[0] == "job board"
    assert better_channel(recent + several("remoteok", 10, 1) + pages, NOW, 30)[0] == "career page"


def test_first_valid_milestones_count_once_with_equal_follow_up():
    history = [("applied", days_ago(45), ""), ("interview", days_ago(46), ""),
               ("offer", days_ago(15), ""), ("interview", days_ago(14), ""),
               ("interview", days_ago(20), ""), ("rejected", days_ago(13), "")]
    both = application(job("both"), history)
    late = application(job("late"), [history[0], history[3]])
    rejected = application(job("rejected"), [history[0], ("rejected", days_ago(40), "")])
    undated = application(job("undated"), [("offer", days_ago(60), "")])
    assert both.answered == days_ago(20)
    assert outcomes([both, late, rejected, undated], NOW, 30) == Outcomes(mature=3, interviews=1, offers=1, positive=1)
    assert outcomes([both, late], NOW, 31) == Outcomes(mature=2, interviews=2, offers=1, positive=2)


def test_jobs_from_the_better_channel_gain_the_boost():
    reason = "Interview or offer within 30 days on job boards 3/10 (30%), career pages 1/10 (10%)"
    matches = [Match(job("a", "greenhouse"), 0.6), Match(job("b", "remoteok"), 0.58, ["Remote"])]
    moved = Lessons(LEARNING_DEFAULTS, better=("job board", reason)).rerank(matches)
    assert [(match.job.external_id, match.score) for match in moved] == [("b", 0.63), ("a", 0.6)]
    assert moved[0].reasons == [reason, "Remote"]


def test_the_starter_config_has_the_learning_defaults():
    assert yaml.safe_load(template())["learning"] == LEARNING_DEFAULTS
