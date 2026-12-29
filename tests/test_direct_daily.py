import logging
from datetime import datetime, timezone

import pytest
from fakes import CLAUDE_URL, FakeClient, claude_scorer

from hirejutsu.config import Config
from hirejutsu.daily import pick_today
from hirejutsu.models import Job, Profile
from hirejutsu.outreach import OUTREACH_DEFAULTS, picks_to_write
from hirejutsu.store import Store

NOW = datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc)
PROFILE = Profile(text="Python developer", skills=["python", "django"])
CAREERS_REASON = "Apply on Acme's careers page: https://jobs.lever.co/acme"


def job(source, external_id="1", **fields):
    values = {"title": "Python Engineer", "company": "Acme", "url": f"https://{source}.example/{external_id}",
              "description": "python"}
    values.update(fields)
    return Job(source, external_id, **values)


def list_acme(home):
    (home / "companies.yaml").write_text("lever:\n  acme: Acme\n", encoding="utf-8")
    return Config({"companies": {"builtin": False}}, home)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def test_a_job_board_pick_gives_way_to_its_career_page_copy(store, tmp_path):
    url = "https://jobs.lever.co/acme/1"
    store.upsert_jobs([job("linkedin", url=url + "?source=linkedin", description="python django"),
                       job("lever", url=url)], NOW)
    matches = pick_today(store, Config({}, tmp_path), PROFILE, NOW)
    assert [match.job.source for match in matches] == ["lever"]
    assert matches[0].reasons[0] == "Skills: python (1 of 2)"
    assert store.picks(NOW.date()) == matches
    assert picks_to_write(matches, OUTREACH_DEFAULTS) == matches


def test_the_career_page_copy_wins_with_the_ai_second_opinion_too(store, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    url = "https://jobs.lever.co/acme/1"
    store.upsert_jobs([job("linkedin", url=url + "?source=linkedin", description="python django"),
                       job("lever", url=url)], NOW)
    ids = {stored.source: stored.id for stored in store.find_jobs()}
    client = FakeClient({CLAUDE_URL: claude_scorer({ids["linkedin"]: 9, ids["lever"]: 5})})
    config = Config({"ai": {"enabled": True}}, tmp_path)
    matches = pick_today(store, config, PROFILE, NOW, client=client)
    assert [(match.job.source, match.reasons[0]) for match in matches] == [("lever", "AI: Fit 5")]


def test_a_job_board_pick_at_a_company_you_list_leads_with_its_careers_page(store, tmp_path):
    store.upsert_jobs([job("naukri")], NOW)
    pick_today(store, list_acme(tmp_path), PROFILE, NOW)
    assert store.picks(NOW.date())[0].reasons[0] == CAREERS_REASON


def test_the_careers_page_comes_before_who_you_know(store, tmp_path):
    (tmp_path / "people.yaml").write_text("- {name: Priya Sharma, company: Acme, position: SDE 2}\n", encoding="utf-8")
    store.upsert_jobs([job("indeed")], NOW)
    pick_today(store, list_acme(tmp_path), PROFILE, NOW)
    assert store.picks(NOW.date())[0].reasons[:2] == [CAREERS_REASON, "You know Priya Sharma (SDE 2) here"]


def test_a_broken_companies_file_does_not_stop_the_picks(store, tmp_path, caplog):
    (tmp_path / "companies.yaml").write_text("lever: [\n", encoding="utf-8")
    store.upsert_jobs([job("linkedin", url="https://jobs.lever.co/acme/1")], NOW)
    with caplog.at_level(logging.WARNING, logger="hirejutsu.direct"):
        matches = pick_today(store, Config({}, tmp_path), PROFILE, NOW)
    assert matches[0].reasons[0] == CAREERS_REASON
    assert "Cannot read" in caplog.text
