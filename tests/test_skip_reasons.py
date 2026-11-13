from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.app import App
from hirejutsu.cli import main
from hirejutsu.commands import track
from hirejutsu.models import Job, Match
from hirejutsu.ranking import RANKING_DEFAULTS
from hirejutsu.skips import suggestion
from hirejutsu.store import Store

NOW = datetime.now(timezone.utc)


def job(name, **kwargs):
    fields = {"title": f"Engineer {name}", "company": f"Company {name}", "url": f"https://x/{name}"}
    fields.update(kwargs)
    return Job("lever", name, **fields)


@pytest.fixture
def home(tmp_path):
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job(name) for name in "abcdef"], NOW)
    return tmp_path


def hj(home, *args) -> int:
    return main(["--home", str(home), *args])


def notes(home, job_id) -> list[str]:
    with Store(home / "hirejutsu.db") as store:
        return [note for _, _, note in store.history(job_id) if note]


def status(home, job_id) -> str:
    with Store(home / "hirejutsu.db") as store:
        return store.get_job(job_id).status


def test_skip_keeps_the_reason_as_a_note(home):
    assert hj(home, "skip", "1", "2", "--reason", "too senior") == 0
    assert [status(home, job_id) for job_id in (1, 2)] == ["skipped", "skipped"]
    assert notes(home, 1) == notes(home, 2) == ["Skipped: too senior"]


def test_skip_keeps_a_note_and_a_reason_both(home):
    assert hj(home, "skip", "1", "--note", "saw it on LinkedIn", "--reason", " onsite ") == 0
    assert notes(home, 1) == ["saw it on LinkedIn", "Skipped: onsite"]


def test_skip_without_a_reason_adds_no_note(home):
    assert hj(home, "skip", "1", "--reason", "  ") == 0
    assert status(home, 1) == "skipped"
    assert notes(home, 1) == []


class Replies:
    """Stands in for input(): gives these replies in order, then the end of input, and keeps the prompts."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        if not self.replies:
            raise EOFError
        return self.replies.pop(0)


def review(home, ask, *job_ids) -> int:
    """Pick the jobs today and go through them with review."""
    with Store(home / "hirejutsu.db") as store:
        matches = [Match(store.get_job(job_id), 0.5) for job_id in job_ids]
        store.record_picks(datetime.now().astimezone().date(), matches)
    app = App(home)
    return track.review_picks(app, track.todays_picks(app.store), ask)


def test_review_asks_why_you_skip_a_pick(home):
    ask = Replies("s", "too senior", "s", "", "a")
    assert review(home, ask, 1, 2, 3) == 0
    assert ask.prompts[1] == "Reason (optional): "
    assert [status(home, job_id) for job_id in (1, 2, 3)] == ["skipped", "skipped", "applied"]
    assert notes(home, 1) == ["Skipped: too senior"]
    assert notes(home, 2) == notes(home, 3) == []


def test_review_skips_without_a_reason_at_the_end_of_input(home):
    assert review(home, Replies("s"), 1, 2) == 0
    assert (status(home, 1), notes(home, 1), status(home, 2)) == ("skipped", [], "new")


def skip(home, reason, *job_ids):
    assert hj(home, "skip", *map(str, job_ids), "--reason", reason) == 0


def stats(home, capsys) -> str:
    capsys.readouterr()
    assert hj(home, "stats") == 0
    return capsys.readouterr().out


def test_stats_lists_the_common_skip_reasons(home, capsys):
    skip(home, "Too senior.", 1)
    skip(home, "too  senior", 2, 3)
    skip(home, "onsite", 4, 5)
    skip(home, "boring", 6)
    assert "Skip reasons in the last 30 days: too senior (3), onsite (2), boring (1)" in stats(home, capsys)


def test_stats_counts_only_jobs_still_skipped_and_skipped_lately(home, capsys):
    skip(home, "onsite", 1, 2)
    assert hj(home, "applied", "2") == 0
    with Store(home / "hirejutsu.db") as store:
        store.set_status(3, "skipped", at=NOW - timedelta(days=31))
        store.add_note(3, "Skipped: onsite", at=NOW - timedelta(days=31))
    assert "Skip reasons in the last 30 days: onsite (1)" in stats(home, capsys)


def test_stats_says_nothing_about_skips_without_reasons(home, capsys):
    assert hj(home, "skip", "1") == 0
    assert "Skip reasons" not in stats(home, capsys)


def test_stats_suggests_a_setting_for_a_clear_reason(home, capsys):
    skip(home, "too senior", 1, 2, 3)
    skip(home, "boring", 4, 5, 6)
    out = stats(home, capsys)
    assert "3 skips said too senior: try ranking.max_years_over: 2" in out
    assert "skips said boring" not in out


def skipped(count=3, **fields):
    return [job(str(number), **fields) for number in range(count)]


@pytest.mark.parametrize("over, tip", [
    (3, "try ranking.max_years_over: 2"),
    (5, "try ranking.max_years_over: 4"),
    (None, "try ranking.max_years_over: 3"),
    (0, "check profile.years"),
])
def test_too_senior_suggests_a_lower_max_years_over(over, tip):
    assert suggestion("too senior", skipped(), {**RANKING_DEFAULTS, "max_years_over": over}) == tip
    assert suggestion("asks 10 years", skipped(), {**RANKING_DEFAULTS, "max_years_over": over}) == tip


def test_a_reason_needs_three_skips_for_a_suggestion():
    assert suggestion("too senior", skipped(2), RANKING_DEFAULTS) == ""


@pytest.mark.parametrize("reason", ["onsite", "on-site only", "hybrid", "not remote", "needs relocation"])
def test_onsite_reasons_suggest_the_location_settings(reason):
    assert suggestion(reason, skipped(), RANKING_DEFAULTS) == "check profile.locations and ranking.remote_from"


def test_the_city_the_skipped_jobs_are_in_suggests_the_location_settings():
    tip = "check profile.locations and ranking.remote_from"
    assert suggestion("mumbai", skipped(location="Mumbai, India"), RANKING_DEFAULTS) == tip
    assert suggestion("mumbai", skipped(location="Pune, India"), RANKING_DEFAULTS) == ""


@pytest.mark.parametrize("reason", ["salary", "low pay", "pays too little", "ctc too low"])
def test_salary_reasons_suggest_min_salary(reason):
    assert suggestion(reason, skipped(), RANKING_DEFAULTS) == "check ranking.min_salary"


def test_company_reasons_suggest_leaving_out_those_companies():
    jobs = [job("a", company="Acme, Inc."), job("b", company="Initech"), job("c", company="Initech")]
    assert suggestion("bad company", jobs, RANKING_DEFAULTS) == "try ranking.exclude_companies: ['Acme, Inc.', Initech]"
    assert suggestion("initech", skipped(company="Initech Ltd"), RANKING_DEFAULTS) == (
        "try ranking.exclude_companies: [Initech Ltd]")


def test_companies_left_out_already_are_not_suggested_again():
    jobs = [job("a", company="Acme"), job("b", company="Initech"), job("c", company="Initech")]
    settings = {**RANKING_DEFAULTS, "exclude_companies": ["initech"]}
    assert suggestion("bad company", jobs, settings) == "try ranking.exclude_companies: [Acme]"
    assert suggestion("initech", skipped(company="Initech"), settings) == ""


@pytest.mark.parametrize("reason", ["php", "react", ".net", "manual testing"])
def test_a_skill_suggests_exclude_keywords(reason):
    assert suggestion(reason, skipped(), RANKING_DEFAULTS) == f"try ranking.exclude_keywords: [{reason}]"


def test_a_skill_left_out_already_is_not_suggested_again():
    assert suggestion("php", skipped(), {**RANKING_DEFAULTS, "exclude_keywords": ["PHP"]}) == ""


def test_an_unclear_reason_gets_no_suggestion():
    assert suggestion("boring", skipped(), RANKING_DEFAULTS) == ""
