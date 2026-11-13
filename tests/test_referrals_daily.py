import logging
from datetime import datetime, timezone

import pytest
from fakes import CLAUDE_URL, FakeClient, claude_scorer

from hirejutsu.config import Config
from hirejutsu.daily import candidates, pick_today, ranking_settings
from hirejutsu.models import Job, Profile
from hirejutsu.ranking import rank
from hirejutsu.store import Store

NOW = datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc)
PROFILE = Profile(text="Python and Django developer", skills=["python", "django"])
PRIYA = "- {name: Priya Sharma, company: Razorpay, position: SDE 2}\n"


def job(external_id, company, description="python"):
    return Job("demo", external_id, f"Python Engineer {external_id}", company, f"https://x/{external_id}",
               description=description)


def know(home, people):
    (home / "people.yaml").write_text(people, encoding="utf-8")


def picked(matches):
    return [match.job.external_id for match in matches]


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def test_a_job_where_you_know_someone_moves_into_the_picks(store, tmp_path):
    store.upsert_jobs([job("a", "Globex", "python django"), job("b", "Razorpay Software Private Limited")], NOW)
    know(tmp_path, PRIYA)
    config = Config({"ranking": {"top": 1}, "referrals": {"boost": 0.5}}, tmp_path)
    assert picked(pick_today(store, config, PROFILE, NOW)) == ["b"]
    assert store.picks(NOW.date())[0].reasons[0] == "You know Priya Sharma (SDE 2) here"


@pytest.mark.parametrize("people", ["", "- {name: Anita Rao, company: Initech}\n"])
def test_the_picks_stay_the_same_without_anyone_you_know_there(store, tmp_path, people):
    store.upsert_jobs([job(str(n), f"Company {n % 5}", "python django" if n % 2 else "python") for n in range(10)],
                      NOW)
    know(tmp_path, people)
    config = Config({"ranking": {"top": 4, "per_company": 1}}, tmp_path)
    expected = rank(candidates(store, NOW), PROFILE, ranking_settings(config), NOW)
    assert len(expected) == 4
    assert pick_today(store, config, PROFILE, NOW) == expected


def test_the_boost_comes_after_the_ai_second_opinion(store, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    store.upsert_jobs([job("a", "Globex"), job("b", "Razorpay")], NOW)
    ids = {stored.external_id: stored.id for stored in store.find_jobs()}
    client = FakeClient({CLAUDE_URL: claude_scorer({ids["a"]: 8, ids["b"]: 6})})
    know(tmp_path, PRIYA)
    config = Config({"ranking": {"top": 1}, "ai": {"enabled": True, "candidates": 2}, "referrals": {"boost": 0.5}},
                    tmp_path)
    matches = pick_today(store, config, PROFILE, NOW, client=client)
    assert picked(matches) == ["b"]
    assert matches[0].reasons[:2] == ["You know Priya Sharma (SDE 2) here", "AI: Fit 6"]


def test_a_broken_people_file_does_not_stop_the_picks(store, tmp_path, caplog):
    store.upsert_jobs([job("a", "Razorpay")], NOW)
    know(tmp_path, "- {name: Anita Rao}\n")
    (tmp_path / "Connections.csv").write_text(
        "First Name,Last Name,URL,Email Address,Company,Position,Connected On\nPriya,Sharma,,,Razorpay,SDE 2,\n",
        encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="hirejutsu.referrals"):
        matches = pick_today(store, Config({}, tmp_path), PROFILE, NOW)
    assert picked(matches) == ["a"]
    assert matches[0].reasons[0] == "You know Priya Sharma (SDE 2) here"
    assert "needs a name and company" in caplog.text
