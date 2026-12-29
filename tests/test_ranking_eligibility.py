from datetime import datetime, timezone

import pytest

from hirejutsu import ranking
from hirejutsu.cli import main
from hirejutsu.config import Config
from hirejutsu.daily import ranking_settings
from hirejutsu.models import Job, Profile
from hirejutsu.ranking import RANKING_DEFAULTS, breakdown, rank
from hirejutsu.store import Store

NOW = datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc)
YEARS = Profile(skills=["python"], years=3.5)


def job(number, title="Python Engineer", description="python", **fields):
    return Job("demo", str(number), title, f"Company {number}", f"https://x/{number}", description=description,
               id=number, **fields)


def settings(**values):
    return {**RANKING_DEFAULTS, **values}


def picks(jobs, profile=YEARS, **values):
    return [match.job.id for match in rank(jobs, profile, settings(**values), NOW)]


@pytest.mark.parametrize("title, kept", [
    ("Senior Python Engineer", True),
    ("Lead Python Engineer", True),
    ("Staff Python Engineer", False),
    ("Principal Python Engineer", False),
    ("Director of Engineering, Python", False),
])
def test_titles_far_above_your_years_are_skipped(title, kept):
    assert bool(picks([job(1, title)])) is kept


def test_title_level_shows_in_explain():
    result = breakdown(job(1, "Staff Python Engineer"), [], YEARS, settings(), NOW)
    assert ("title_level", "staff level means 8+ years, you have 3.5") in result.checks


def test_max_years_over_sets_how_far_above_is_too_far():
    assert picks([job(1, "Staff Python Engineer")], max_years_over=5) == [1]


def test_title_level_is_off_without_your_years():
    assert picks([job(1, "Principal Python Engineer")], Profile(skills=["python"])) == [1]


def test_empty_max_years_over_turns_the_years_filter_off():
    assert picks([job(1, "Principal Python Engineer")], max_years_over=None) == [1]


@pytest.mark.parametrize("asks, kept", [
    ("5+ years of experience", True),
    ("6+ years of experience", True),
    ("7+ years of experience", False),
    ("8-10 years of experience", False),
])
def test_jobs_asking_far_more_years_are_skipped(asks, kept):
    assert bool(picks([job(1, description=f"python. {asks}")])) is kept


def test_years_asked_show_in_explain():
    result = breakdown(job(1, description="python, 8+ years of experience"), [], YEARS, settings(), NOW)
    assert ("years_asked", "asks 8+ years, you have 3.5") in result.checks


def test_years_asked_are_off_without_your_years():
    assert picks([job(1, description="python, 9+ years of experience")], Profile(skills=["python"])) == [1]


def test_jobs_skipped_for_years_leave_room_for_others():
    profile = Profile(skills=["python"], titles=["Python Engineer"], years=3.5)
    jobs = [job(n, description="python, 10+ years of experience") for n in range(1, 4)]
    jobs.append(job(9, "Analyst", description="python, 3+ years of experience"))
    assert picks(jobs, profile, top=1, max_years_over=None) == [1]
    assert picks(jobs, profile, top=1) == [9]


def test_jobs_requiring_a_language_you_dont_speak_are_skipped():
    jobs = [job(1, description="python. Fluent German required."), job(2, description="python. German is a plus.")]
    assert picks(jobs) == [2]


def test_languages_lists_the_ones_you_speak():
    assert picks([job(1, description="python. Fluent German required.")], languages=["English", "German"]) == [1]


def test_empty_languages_turns_the_language_filter_off():
    assert picks([job(1, description="python. Fluent German required.")], languages=[]) == [1]


def test_required_language_shows_in_explain():
    result = breakdown(job(1, description="python. Fluent German required."), [], YEARS, settings(), NOW)
    assert ("languages", "requires German") in result.checks


def test_jobs_wanting_joiners_sooner_than_your_notice_are_skipped():
    jobs = [job(1, description="python. Notice period: up to 30 days."), job(2, description="python. Notice: 90 days.")]
    assert picks(jobs, notice_days=60) == [2]


def test_jobs_without_a_clear_notice_limit_are_kept():
    assert picks([job(1, description="python. Immediate joiners preferred.")], notice_days=60) == [1]


def test_notice_filter_is_off_without_your_notice_period():
    assert picks([job(1, description="python. Immediate joiners only.")]) == [1]


@pytest.mark.parametrize("description, problem", [
    ("python. Can join within 15 days.", "wants joiners within 15 days, your notice is 60"),
    ("python. Immediate joiners only.", "wants immediate joiners, your notice is 60"),
])
def test_notice_limit_shows_in_explain(description, problem):
    result = breakdown(job(1, description=description), [], YEARS, settings(notice_days=60), NOW)
    assert ("notice_days", problem) in result.checks


def notice_settings(home, section=None, applicant=None):
    if applicant is not None:
        (home / "applicant.yaml").write_text(applicant, encoding="utf-8")
    return ranking_settings(Config({"ranking": section or {}}, home))


def test_your_notice_period_comes_from_applicant_yaml(tmp_path):
    assert notice_settings(tmp_path, applicant="answers:\n  notice_period: 2 months\n")["notice_days"] == 60


def test_notice_days_in_the_config_wins(tmp_path):
    assert notice_settings(tmp_path, {"notice_days": 15}, "answers:\n  notice_period: 60 days\n")["notice_days"] == 15


@pytest.mark.parametrize("value, days", [("60 days", 60), ("2 months", 60), ("Immediate", 0), ("30", 30)])
def test_notice_days_in_the_config_may_be_text(tmp_path, value, days):
    assert notice_settings(tmp_path, {"notice_days": value})["notice_days"] == days


def test_notice_days_text_that_cant_be_read_counts_as_empty(tmp_path):
    assert notice_settings(tmp_path, {"notice_days": "soon"}, "answers:\n  notice_period: 45 days\n")["notice_days"] == 45


@pytest.mark.parametrize("applicant", [None, "first_name: Asha\n", "answers:\n  notice_period: serving\n", "answers: [\n"])
def test_notice_filter_is_off_without_a_clear_notice_period(tmp_path, applicant):
    assert notice_settings(tmp_path, applicant=applicant)["notice_days"] is None


@pytest.mark.parametrize("where, remote_from", [
    ("Remote (U.S.)", ["USA"]),
    ("Remote, U.K.", ["UK"]),
    ("Remote - EU", ["Europe"]),
    ("Remote, Europe", ["EU"]),
])
def test_remote_from_matches_other_spellings_of_a_place(where, remote_from):
    profile = Profile(skills=["python"], locations=["remote"])
    assert picks([job(1, location=where, remote=True)], profile, remote_from=remote_from) == [1]


def test_jobs_only_for_people_who_can_work_elsewhere_are_skipped():
    jobs = [
        job(1, description="python. Must be authorized to work in the US."),
        job(2, description="python. Must be authorized to work in India."),
        job(3, description="python. Must be authorized to work in the US with no visa sponsorship."),
    ]
    assert picks(jobs, remote_from=["India", "APAC", "Asia"]) == [2]


def test_work_limits_are_kept_when_remote_from_is_empty():
    assert picks([job(1, description="python. US citizens only.")]) == [1]


def test_work_limits_match_other_spellings_of_your_places():
    assert picks([job(1, description="python. Must be a U.S. citizen.")], remote_from=["USA"]) == [1]


def test_work_limits_match_your_locations_too():
    profile = Profile(skills=["python"], locations=["remote", "Bangalore"])
    assert picks([job(1, description="python. Must be located in Bengaluru.")], profile, remote_from=["APAC"]) == [1]


def test_work_limit_shows_in_explain():
    target = job(1, description="python. Must be authorized to work in the US.")
    result = breakdown(target, [], YEARS, settings(remote_from=["India"]), NOW)
    assert ("work_authorization", "only for people who can work in the US") in result.checks


def test_explain_says_why_a_job_is_out_of_reach(tmp_path, capsys):
    (tmp_path / "resume.txt").write_text("Python developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text(
        "resume: resume.txt\nprofile: {skills: [python], years: 3}\nranking: {remote_from: [India]}\n", encoding="utf-8",
    )
    (tmp_path / "applicant.yaml").write_text("answers:\n  notice_period: 60 days\n", encoding="utf-8")
    description = "Python. Fluent German required. Immediate joiners only. Must be authorized to work in the US."
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([Job("demo", "1", "Staff Python Engineer", "Acme", "https://x/1", description=description)], NOW)
    assert main(["--home", str(tmp_path), "explain", "1"]) == 0
    out = capsys.readouterr().out
    assert "title_level: failed, staff level means 8+ years, you have 3" in out
    assert "languages: failed, requires German" in out
    assert "notice_days: failed, wants immediate joiners, your notice is 60" in out
    assert "work_authorization: failed, only for people who can work in the US" in out


def test_descriptions_are_checked_only_until_the_picks_are_found(monkeypatch):
    read = []
    monkeypatch.setattr(ranking, "missing_language", lambda text, spoken: read.append(text) or "")
    assert len(picks([job(n) for n in range(1, 51)], top=3)) == 3
    assert len(read) < 10
