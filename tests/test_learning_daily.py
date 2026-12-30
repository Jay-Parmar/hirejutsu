from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.alerts import pick_alerts
from hirejutsu.config import Config
from hirejutsu.daily import candidates, pick_today, ranking_settings
from hirejutsu.followups import FOLLOWUPS_DEFAULTS, for_job, record_action
from hirejutsu.learning import LEARNING_DEFAULTS, Outcomes, ignored_companies, load_applications, outcomes
from hirejutsu.models import Job, Profile
from hirejutsu.ranking import rank
from hirejutsu.store import Store

NOW = datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc)
PROFILE = Profile(text="Python and Django developer", skills=["python", "django"])


def job(name, company, description="python", source="lever"):
    return Job(source, name, f"Python Engineer {name}", company, f"https://x/{name}", description=description)


def apply(store, company, count, days=40, answered=0, source="lever", answer="rejected"):
    """Apply to count jobs at company days ago, of which the first answered got an answer."""
    for number in range(count):
        store.upsert_jobs([job(f"{company}-{source}-{number}", company, source=source)], NOW - timedelta(days=days))
        job_id = max(stored.id for stored in store.find_jobs())
        store.set_status(job_id, "applied", at=NOW - timedelta(days=days))
        if number < answered:
            store.set_status(job_id, answer, at=NOW - timedelta(days=days - 5))


def picked(matches):
    return [match.job.external_id for match in matches]


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def test_jobs_at_a_company_that_never_answers_move_down(store, tmp_path):
    apply(store, "Globex", 3)
    store.upsert_jobs([job("a", "Globex", "python django"), job("b", "Initech")], NOW)
    matches = pick_today(store, Config({"learning": {"penalty": 0.5}}, tmp_path), PROFILE, NOW)
    assert picked(matches) == ["b", "a"]
    assert matches[1].reasons[0] == "No answer to 3 applications here"
    assert store.picks(NOW.date())[1].reasons[0] == "No answer to 3 applications here"


def test_hiring_team_reply_lifts_the_penalty_only_for_the_current_attempt(store):
    apply(store, "Globex", 3, days=60)
    [step] = for_job(store, 1, FOLLOWUPS_DEFAULTS)
    record_action(store, 1, FOLLOWUPS_DEFAULTS, "reply", step.key, NOW - timedelta(days=50))
    applications = load_applications(store)
    assert ignored_companies(applications, LEARNING_DEFAULTS, NOW) == {}
    assert outcomes(applications, NOW, 30) == Outcomes(mature=3)
    assert all(item.answered is None for item in applications)

    store.set_status(1, "saved", at=NOW - timedelta(days=45))
    store.set_status(1, "applied", at=NOW - timedelta(days=40))
    assert ignored_companies(load_applications(store), LEARNING_DEFAULTS, NOW) == {"globex": 3}


@pytest.mark.parametrize("note", ["Asked Ravi for a referral", "Emailed one@example.org"])
def test_contact_replies_and_plain_notes_do_not_lift_the_company_penalty(store, note):
    apply(store, "Globex", 3)
    store.add_note(1, note, at=NOW - timedelta(days=39))
    applied, contact = for_job(store, 1, FOLLOWUPS_DEFAULTS)
    record_action(store, 1, FOLLOWUPS_DEFAULTS, "done", applied.key, NOW)
    record_action(store, 1, FOLLOWUPS_DEFAULTS, "reply", contact.key, NOW)
    store.add_note(1, "Reply from the hiring team", at=NOW)
    assert ignored_companies(load_applications(store), LEARNING_DEFAULTS, NOW) == {"globex": 3}


def test_interviews_and_offers_move_jobs_up_even_if_another_channel_rejects_more(store, tmp_path):
    apply(store, "Pages", 10, answered=10)
    apply(store, "Boards", 10, answered=5, source="remoteok", answer="offer")
    store.upsert_jobs([job("a", "Globex", "python django"), job("b", "Initech", source="remoteok")], NOW)
    matches = pick_today(store, Config({"learning": {"boost": 0.5}}, tmp_path), PROFILE, NOW)
    assert picked(matches) == ["b", "a"]
    assert matches[0].reasons[0] == "Interview or offer within 30 days on job boards 5/10 (50%), career pages 0/10 (0%)"


def test_rejections_or_late_interviews_alone_never_earn_a_boost(store, tmp_path):
    apply(store, "Pages", 10, answered=10)
    apply(store, "Boards", 10, answered=5, source="remoteok", answer="interview")
    store.upsert_jobs([job("a", "Globex", "python django"), job("b", "Initech", source="remoteok")], NOW)
    config = Config({"learning": {"boost": 0.5, "wait_days": 4}}, tmp_path)
    matches = pick_today(store, config, PROFILE, NOW)
    assert picked(matches) == ["a", "b"]
    assert all("Interview or offer" not in reason for match in matches for reason in match.reasons)


def test_learning_enabled_false_leaves_the_picks_alone(store, tmp_path):
    apply(store, "Globex", 3)
    store.upsert_jobs([job("a", "Globex", "python django"), job("b", "Initech")], NOW)
    config = Config({"learning": {"enabled": False, "penalty": 0.5}}, tmp_path)
    matches = pick_today(store, config, PROFILE, NOW)
    assert picked(matches) == ["a", "b"]
    assert "No answer to 3 applications here" not in matches[0].reasons


@pytest.mark.parametrize("count, answered, days", [(0, 0, 40), (2, 0, 40), (3, 1, 40), (3, 0, 20)])
def test_the_picks_stay_the_same_until_there_is_enough_to_learn_from(store, tmp_path, count, answered, days):
    apply(store, "Company 1", count, days, answered)
    store.upsert_jobs([job(str(n), f"Company {n % 5}", "python django" if n % 2 else "python") for n in range(10)],
                      NOW)
    config = Config({"ranking": {"top": 4, "per_company": 1}}, tmp_path)
    expected = rank(candidates(store, NOW), PROFILE, ranking_settings(config), NOW)
    assert len(expected) == 4
    assert pick_today(store, config, PROFILE, NOW) == expected


@pytest.mark.parametrize("enabled, alerted", [(True, []), (False, ["new"])])
def test_alerts_learn_from_your_applications_like_the_daily_picks(store, tmp_path, enabled, alerted):
    apply(store, "Globex", 3)
    store.upsert_jobs([job("old1", "Initech", "python django"), job("old2", "Hooli", "python django")],
                      NOW - timedelta(hours=3))
    store.upsert_jobs([job("new", "Globex", "python django")], NOW)
    config = Config({"ranking": {"top": 2}, "learning": {"enabled": enabled}}, tmp_path)
    assert picked(pick_alerts(store, config, PROFILE, NOW, since=NOW)) == alerted
