from datetime import datetime, timedelta, timezone

import pytest
from fakes import CLAUDE_URL, FakeClient, claude_scorer

from hirejutsu.config import Config
from hirejutsu.daily import pick_more, pick_today
from hirejutsu.models import Job, Match, Profile
from hirejutsu.store import Store

MORNING = datetime(2026, 10, 17, 9, 0, tzinfo=timezone.utc)
AFTERNOON = MORNING + timedelta(hours=5)
SKILLS = ["Python", "Django", "Flask", "Docker", "AWS"]
PROFILE = Profile(skills=SKILLS)


def entry(number, company="", title="", score=0.5):
    """A match for job number, at its own company unless one is given."""
    job = Job("demo", str(number), title or f"Engineer {number}", company or f"Company {number}",
              f"https://x/{number}", id=number)
    return Match(job, score)


def job(name, skills=1, **kwargs):
    """A job at company name that mentions the first few of SKILLS, so one with more skills scores higher."""
    fields = {"title": f"Engineer {name}", "company": name, "url": f"https://x/{name}",
              "description": " ".join(SKILLS[:skills])}
    fields.update(kwargs)
    return Job("demo", name, **fields)


def names(matches):
    return [match.job.external_id for match in matches]


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def test_pick_more_never_picks_a_job_twice_in_a_day():
    original = entry(2)
    original.job.url = "https://jobs.lever.co/company/2"
    repost = Match(Job("other", "9", "Engineer 2", "Company 2", original.job.url + "/apply", id=9), 0.9)
    assert pick_more([repost, entry(1), entry(3)], [entry(1), original], 10, 2) == [entry(3)]


def test_pick_more_counts_the_earlier_picks_per_company():
    matches = [entry(2, company="acme "), entry(3, company="Acme"), entry(4)]
    assert pick_more(matches, [entry(1, company="Acme")], 10, 2) == [entry(2, company="acme "), entry(4)]


def test_pick_more_takes_up_to_top_after_the_earlier_picks():
    assert pick_more([entry(number) for number in range(2, 6)], [entry(1)], 2, 2) == [entry(2), entry(3)]


def test_a_later_run_keeps_the_earlier_picks_and_adds_new_ones_after_them(store, tmp_path):
    config = Config({"ranking": {"top": 2}}, tmp_path)
    store.upsert_jobs([job("a", 3), job("b", 2), job("c", 1)], MORNING)
    assert names(pick_today(store, config, PROFILE, MORNING)) == ["a", "b"]
    store.upsert_jobs([job("d", 5), job("e", 4)], AFTERNOON)
    assert names(pick_today(store, config, PROFILE, AFTERNOON)) == ["d", "e"]
    assert names(store.picks(MORNING.date())) == ["a", "b", "d", "e"]


def test_a_later_run_adds_up_to_top_more_even_when_the_earlier_picks_rank_first(store, tmp_path):
    config = Config({"ranking": {"top": 2}}, tmp_path)
    store.upsert_jobs([job("a", 5), job("b", 4)], MORNING)
    pick_today(store, config, PROFILE, MORNING)
    store.upsert_jobs([job("c", 3), job("d", 2), job("e", 1)], AFTERNOON)
    assert names(pick_today(store, config, PROFILE, AFTERNOON)) == ["c", "d"]


def test_a_later_run_skips_a_job_picked_earlier_from_another_site(store, tmp_path):
    url = "https://jobs.lever.co/company/a"
    store.upsert_jobs([job("a", url=url)], MORNING)
    pick_today(store, Config({}, tmp_path), PROFILE, MORNING)
    store.upsert_jobs([Job("other", "a", "Engineer a", "a", url + "/apply", description="python django")], AFTERNOON)
    assert pick_today(store, Config({}, tmp_path), PROFILE, AFTERNOON) == []


def test_per_company_counts_the_picks_of_the_whole_day(store, tmp_path):
    store.upsert_jobs([job("a1", company="Acme")], MORNING)
    pick_today(store, Config({}, tmp_path), PROFILE, MORNING)
    store.upsert_jobs([job("a2", 3, company="Acme"), job("a3", 2, company="Acme")], AFTERNOON)
    assert names(pick_today(store, Config({}, tmp_path), PROFILE, AFTERNOON)) == ["a2"]


def test_the_ai_shortlist_leaves_room_for_the_earlier_picks(store, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    config = Config({"ranking": {"top": 1}, "ai": {"enabled": True, "candidates": 1}}, tmp_path)
    store.upsert_jobs([job("a", 3)], MORNING)
    store.upsert_jobs([job("b", 2)], AFTERNOON)
    client = FakeClient({CLAUDE_URL: claude_scorer({stored.id: 8 for stored in store.find_jobs()})})
    store.record_picks(MORNING.date(), [Match(store.find_jobs()[0], 0.9)])
    assert names(pick_today(store, config, PROFILE, AFTERNOON, client=client)) == ["b"]
