from datetime import date, datetime, timedelta, timezone

import pytest
from fakes import CLAUDE_URL, FakeClient, claude_scorer

from hirejutsu import ai
from hirejutsu.config import Config
from hirejutsu.daily import candidates, pick_today
from hirejutsu.models import Job, Match, Profile
from hirejutsu.store import Store

NOW = datetime(2026, 10, 17, 9, 0, tzinfo=timezone.utc)


def job(external_id, **kwargs):
    fields = {"title": f"Python Engineer {external_id}", "company": external_id, "url": f"https://x/{external_id}",
              "description": "python"}
    fields.update(kwargs)
    return Job("demo", external_id, **fields)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def test_candidates_skip_tracked_stale_and_already_picked(store):
    store.upsert_jobs([job("fresh"), job("applied"), job("picked")], NOW)
    store.upsert_jobs([job("stale")], NOW - timedelta(days=10))
    ids = {stored.external_id: stored.id for stored in store.find_jobs()}
    store.set_status(ids["applied"], "applied")
    store.record_picks(date(2026, 10, 16), [Match(store.get_job(ids["picked"]), 0.5)])
    assert [found.external_id for found in candidates(store, NOW)] == ["fresh"]


def test_candidates_keep_todays_picks(store):
    store.upsert_jobs([job("a")], NOW)
    store.record_picks(NOW.date(), [Match(store.find_jobs()[0], 0.5)])
    assert len(candidates(store, NOW)) == 1


def test_pick_today_records_picks(store, tmp_path):
    store.upsert_jobs([job("a"), job("b", title="Java Engineer", description="java")], NOW)
    matches = pick_today(store, Config({}, tmp_path), Profile(skills=["python"]), NOW)
    assert [match.job.external_id for match in matches] == ["a"]
    assert [match.job.external_id for match in store.picks(NOW.date())] == ["a"]


def test_pick_today_skips_jobs_older_than_the_search_limit(store, tmp_path):
    store.upsert_jobs([job("new", posted_at=NOW - timedelta(days=2)), job("old", posted_at=NOW - timedelta(days=20))], NOW)
    matches = pick_today(store, Config({}, tmp_path), Profile(skills=["python"]), NOW)
    assert [match.job.external_id for match in matches] == ["new"]


def test_ranking_age_limit_wins_over_the_search_one(store, tmp_path):
    store.upsert_jobs([job("a", posted_at=NOW - timedelta(days=20))], NOW)
    config = Config({"search": {"max_age_days": 14}, "ranking": {"max_age_days": 30}}, tmp_path)
    assert len(pick_today(store, config, Profile(skills=["python"]), NOW)) == 1


def test_pick_today_leaves_ai_off_by_default(store, tmp_path):
    store.upsert_jobs([job("a")], NOW)
    client = FakeClient()
    pick_today(store, Config({}, tmp_path), Profile(skills=["python"]), NOW, client=client)
    assert client.calls == []


def test_pick_today_lets_the_ai_rerank_a_longer_shortlist(store, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    store.upsert_jobs([job("a", description="python django"), job("b")], NOW)
    ids = {stored.external_id: stored.id for stored in store.find_jobs()}
    client = FakeClient({CLAUDE_URL: claude_scorer({ids["a"]: 0, ids["b"]: 10})})
    config = Config({"ranking": {"top": 1}, "ai": {"enabled": True, "candidates": 2}}, tmp_path)
    profile = Profile(text="Python developer", skills=["python", "django"])
    matches = pick_today(store, config, profile, NOW, client=client)
    assert [match.job.external_id for match in matches] == ["b"]
    assert store.picks(NOW.date())[0].reasons[0] == "AI: Fit 10"


def local_scores(store, monkeypatch, *scores, companies=None):
    companies = companies or {}
    store.upsert_jobs([job(str(i), company=companies.get(i, str(i))) for i in range(1, len(scores) + 1)], NOW)
    matches = [Match(store.get_job(i), score) for i, score in enumerate(scores, 1)]
    monkeypatch.setattr("hirejutsu.daily.rank_all", lambda *args: matches)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    return matches


def test_only_close_calls_are_rescored_and_pick_changes_counted(store, tmp_path, monkeypatch, caplog):
    local_scores(store, monkeypatch, 0.94, 0.65, 0.60, 0.55, 0.10)
    client = FakeClient({CLAUDE_URL: claude_scorer({1: 0, 2: 6, 3: 1, 4: 7, 5: 10})})
    config = Config({"ai": {"enabled": True, "borderline_margin": 0.05}, "ranking": {"top": 3}}, tmp_path)
    with caplog.at_level("INFO", logger="hirejutsu.daily"):
        matches = pick_today(store, config, Profile(text="Private resume"), NOW, client=client)
    assert [match.job.id for match in matches] == [1, 2, 4]
    assert matches[0].score == 0.94
    assert len(client.calls) == 1
    prompt = client.calls[0][3]["messages"][0]["content"]
    assert [i for i in range(1, 6) if f'<job id="{i}">' in prompt] == [2, 3, 4]
    assert "Borderline scoring selected 3 of 5 roles and changed 1 of 3 local picks" in caplog.messages
    assert "Private resume" not in caplog.text


def test_close_calls_reuse_existing_scores(store, tmp_path, monkeypatch):
    scored = local_scores(store, monkeypatch, 0.90, 0.65, 0.60)
    config = Config({"ai": {"enabled": True, "borderline_margin": 0.05}, "ranking": {"top": 2}}, tmp_path)
    client = FakeClient({CLAUDE_URL: claude_scorer({2: 1, 3: 9})})
    profile = Profile(text="Python developer")
    ai.rerank(scored[1:], profile, ai.load_settings(config), store, client)
    offline = FakeClient()
    matches = pick_today(store, config, profile, NOW, client=offline)
    assert [match.job.id for match in matches] == [1, 3]
    assert offline.calls == []


def test_tied_scores_respect_earlier_picks_company_limits_and_budget(store, tmp_path, monkeypatch):
    scored = local_scores(store, monkeypatch, 0.94, 0.90, 0.80, 0.60, 0.60, 0.60, companies={1: "Acme", 2: "Acme"})
    store.record_picks(NOW.date(), [scored[0]])
    client = FakeClient({CLAUDE_URL: claude_scorer({4: 1, 5: 9})})
    config = Config({"ai": {"enabled": True, "borderline_margin": 0, "candidates": 2},
                     "ranking": {"top": 2, "per_company": 1}}, tmp_path)
    matches = pick_today(store, config, Profile(), NOW, client=client)
    assert [match.job.id for match in matches] == [3, 5]
    assert len(client.calls) == 1
    prompt = client.calls[0][3]["messages"][0]["content"]
    assert [i for i in range(1, 7) if f'<job id="{i}">' in prompt] == [4, 5]


@pytest.mark.parametrize("top, overrides", [
    (3, {}), (1, {}), (2, {"weight": 0}), (2, {"candidates": 0}), (2, {"enabled": False}),
])
def test_uncontested_or_disabled_picks_never_start_a_scorer(store, tmp_path, monkeypatch, top, overrides):
    local_scores(store, monkeypatch, 0.9, 0.65, 0.60)
    monkeypatch.setattr("hirejutsu.daily.ai.make_client", lambda *args: pytest.fail("unexpected model client"))
    settings = {"enabled": True, "borderline_margin": 0.05, **overrides}
    config = Config({"ai": settings, "ranking": {"top": top}}, tmp_path)
    matches = pick_today(store, config, Profile(), NOW)
    assert [match.job.id for match in matches] == list(range(1, top + 1))
