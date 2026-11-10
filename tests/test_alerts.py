import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
import yaml

from hirejutsu.alerts import ALERTS_DEFAULTS, load_settings, pick_alerts
from hirejutsu.companies import ATSES, star_company
from hirejutsu.config import Config, template
from hirejutsu.errors import HirejutsuError
from hirejutsu.models import Job, Match, Profile
from hirejutsu.store import MIGRATIONS, Store

NOW = datetime(2026, 10, 17, 12, 0, tzinfo=timezone.utc)
MORNING = NOW - timedelta(hours=3)
SKILLS = ["Python", "Django", "Flask", "Docker", "AWS"]
PROFILE = Profile(skills=SKILLS)


def job(name, skills, **kwargs):
    """A job at company name that mentions the first few of SKILLS, so one with more skills scores higher."""
    fields = {"title": f"Engineer {name}", "company": name, "url": f"https://x/{name}",
              "description": " ".join(SKILLS[:skills])}
    fields.update(kwargs)
    return Job("lever", name, **fields)


def names(matches):
    return [match.job.external_id for match in matches]


def alerts(store, home, **settings):
    """What a watch at NOW alerts on, with a daily top list of two."""
    config = Config({"ranking": {"top": 2}, **settings}, home)
    return names(pick_alerts(store, config, PROFILE, NOW, since=NOW))


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def test_the_store_remembers_alerted_jobs(store):
    store.upsert_jobs([Job("lever", "1", "Engineer", "Acme", "https://x/1"),
                       Job("lever", "2", "Designer", "Acme", "https://x/2")], NOW)
    first, _ = store.find_jobs()
    assert store.alerted_job_ids() == set()
    store.record_alerts([first.id], NOW)
    assert store.alerted_job_ids() == {first.id}


def test_an_older_database_gets_the_alerts_table(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    for script in MIGRATIONS[:3]:
        conn.executescript(script)
    conn.execute("PRAGMA user_version = 3")
    conn.close()
    with Store(path) as store:
        assert store.alerted_job_ids() == set()


def test_a_new_job_that_would_make_the_daily_list_is_alerted(store, tmp_path):
    store.upsert_jobs([job("old1", 5), job("old2", 3), job("old3", 1)], MORNING)
    store.upsert_jobs([job("new1", 4), job("new2", 2)], NOW)
    assert alerts(store, tmp_path) == ["new1"]


def test_alerts_join_todays_picks_after_the_earlier_ones(store, tmp_path):
    store.upsert_jobs([job("old1", 5), job("old2", 3)], MORNING)
    store.record_picks(NOW.date(), [Match(stored, 0.5) for stored in store.find_jobs()])
    store.upsert_jobs([job("new1", 4)], NOW)
    assert alerts(store, tmp_path) == ["new1"]
    assert names(store.picks(NOW.date())) == ["old1", "old2", "new1"]
    assert store.alerted_job_ids() == {store.picks(NOW.date())[2].job.id}


def test_only_jobs_first_seen_by_the_latest_fetch_are_new(store, tmp_path):
    store.upsert_jobs([job("old1", 5), job("old2", 4)], MORNING)
    store.upsert_jobs([job("old1", 5), job("old2", 4), job("new1", 1)], NOW)
    assert alerts(store, tmp_path) == []


def test_any_matching_new_job_is_alerted_while_the_daily_list_is_short(store, tmp_path):
    store.upsert_jobs([job("new1", 1), job("new2", 0)], NOW)
    assert alerts(store, tmp_path) == ["new1"]


def test_a_job_is_never_alerted_twice(store, tmp_path):
    store.upsert_jobs([job("new1", 4)], NOW)
    store.record_alerts([store.find_jobs()[0].id], NOW)
    assert alerts(store, tmp_path) == []


def test_a_watch_alerts_on_max_per_run_jobs_at_most_best_first(store, tmp_path):
    store.upsert_jobs([job("new1", 3), job("new2", 5), job("new3", 4)], NOW)
    assert alerts(store, tmp_path, ranking={"top": 10}, alerts={"max_per_run": 2}) == ["new2", "new3"]


def test_a_watch_alerts_on_five_jobs_at_most_by_default(store, tmp_path):
    store.upsert_jobs([job(f"new{number}", 1) for number in range(7)], NOW)
    assert len(alerts(store, tmp_path, ranking={"top": 10})) == 5


def test_alerts_min_score_can_be_below_the_daily_list(store, tmp_path):
    store.upsert_jobs([job("old1", 5), job("old2", 4)], MORNING)
    store.upsert_jobs([job("new1", 1)], NOW)
    assert alerts(store, tmp_path) == []
    assert alerts(store, tmp_path, alerts={"min_score": 0.1}) == ["new1"]


def test_alerts_min_score_can_be_above_the_daily_list(store, tmp_path):
    store.upsert_jobs([job("new1", 5)], NOW)
    assert alerts(store, tmp_path, alerts={"min_score": 0.99}) == []


def test_every_matching_new_job_at_a_starred_company_is_alerted(store, tmp_path):
    star_company(tmp_path, "Acme Inc")
    store.upsert_jobs([job("old1", 5), job("old2", 4)], MORNING)
    store.upsert_jobs([job("new1", 1, company="ACME"), job("new2", 1)], NOW)
    assert alerts(store, tmp_path) == ["new1"]


def test_a_new_job_at_a_starred_company_still_has_to_match(store, tmp_path):
    star_company(tmp_path, "Acme")
    store.upsert_jobs([job("old1", 5), job("old2", 4)], MORNING)
    store.upsert_jobs([job("new1", 0, company="Acme")], NOW)
    assert alerts(store, tmp_path) == []


def test_a_watch_reads_the_company_career_pages_by_default(tmp_path):
    assert load_settings(Config({}, tmp_path))["sources"] == list(ATSES)


@pytest.mark.parametrize("name", ["remotive", "linkedin", "naukri"])
def test_remotive_and_the_big_job_boards_are_never_watched(tmp_path, name):
    with pytest.raises(HirejutsuError, match=f"Take {name} out of alerts.sources"):
        load_settings(Config({"alerts": {"sources": ["lever", name]}}, tmp_path))


def test_other_sources_can_be_watched(tmp_path):
    config = Config({"alerts": {"sources": ["lever", "hackernews"]}}, tmp_path)
    assert load_settings(config)["sources"] == ["lever", "hackernews"]


def test_starter_config_has_the_alerts_defaults():
    assert yaml.safe_load(template())["alerts"] == ALERTS_DEFAULTS


def test_alerts_keep_per_company_over_the_whole_day(store, tmp_path):
    store.upsert_jobs([job("a1", 5, company="Acme"), job("a2", 5, company="Acme")], MORNING)
    store.record_picks(NOW.date(), [Match(stored, 0.5) for stored in store.find_jobs()])
    store.upsert_jobs([job("a3", 5, company="Acme")], NOW)
    assert alerts(store, tmp_path) == []


def test_a_new_job_where_you_know_someone_gets_the_referral_boost(store, tmp_path):
    store.upsert_jobs([job("old1", 5), job("old2", 4)], MORNING)
    store.upsert_jobs([job("new1", 3, company="Gamma")], NOW)
    assert alerts(store, tmp_path) == []
    (tmp_path / "people.yaml").write_text("- name: Priya Sharma\n  company: Gamma\n", encoding="utf-8")
    assert alerts(store, tmp_path, referrals={"boost": 0.5}) == ["new1"]
