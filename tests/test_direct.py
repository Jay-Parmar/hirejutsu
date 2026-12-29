from datetime import datetime, timezone

import pytest
import yaml

from hirejutsu.companies import ATSES, Company, detect, read_user
from hirejutsu.config import Config, template
from hirejutsu.daily import ranking_settings
from hirejutsu.direct import CAREERS_PAGES, DIRECT_DEFAULTS, JOB_BOARDS, add_companies, careers_page, point
from hirejutsu.models import Job, Match, Profile
from hirejutsu.sources import available

NOW = datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc)
PROFILE = Profile(text="Python developer", skills=["python"], locations=["Bengaluru"])


def job(source, external_id="1", **fields):
    values = {"title": "Python Engineer", "company": "Acme", "url": f"https://{source}.example/{external_id}",
              "location": "Bengaluru", "description": "python"}
    values.update(fields)
    return Job(source, external_id, **values)


def pointed(home, matches, jobs=(), **data):
    config = Config(data, home)
    return point(matches, list(jobs), PROFILE, ranking_settings(config), NOW, config)


@pytest.mark.parametrize("board, page", [
    (Company("greenhouse", "stripe"), "https://job-boards.greenhouse.io/stripe"),
    (Company("lever", "palantir"), "https://jobs.lever.co/palantir"),
    (Company("ashby", "hippocratic ai"), "https://jobs.ashbyhq.com/hippocratic%20ai"),
    (Company("smartrecruiters", "ServiceNow"), "https://jobs.smartrecruiters.com/ServiceNow"),
    (Company("recruitee", "channable"), "https://channable.recruitee.com"),
    (Company("workable", "huggingface"), "https://apply.workable.com/huggingface"),
    (Company("workday", "nvidia.wd5/NVIDIAExternalCareerSite"), "https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite"),
    (Company("personio", "tado"), "https://tado.jobs.personio.de"),
    (Company("breezy", "breezy"), "https://breezy.breezy.hr"),
    (Company("bamboohr", "nomadic"), "https://nomadic.bamboohr.com/careers"),
    (Company("teamtailor", "quinyx"), "https://quinyx.teamtailor.com/jobs"),
])
def test_careers_page_of_a_board(board, page):
    assert careers_page(board) == page
    assert detect(page) == (board.ats, board.slug)


def test_every_ats_has_a_careers_page():
    assert {*CAREERS_PAGES, "workday", "darwinbox", "oracle"} == set(ATSES)


def test_darwinbox_careers_pages_follow_the_board_name():
    slugs = ("atherenergy", "careers.acme.com", "godigit/a651fd")
    assert [careers_page(Company("darwinbox", slug)) for slug in slugs] == [
        "https://atherenergy.darwinbox.in/ms/candidatev2/main/careers",
        "https://careers.acme.com/ms/candidatev2/main/careers",
        "https://godigit.darwinbox.in/ms/candidatev2/a651fd/careers",
    ]


def test_job_boards_are_sources_other_than_career_pages():
    assert set(JOB_BOARDS) <= set(available())
    assert not set(JOB_BOARDS) & set(ATSES)


def test_a_job_board_pick_gives_way_to_its_career_page_copy(tmp_path):
    copy = job("lever", url="https://jobs.lever.co/acme/1")
    original = job("linkedin", url=copy.url + "/apply?source=linkedin")
    reasons = ["Skills: python (1 of 1)", "In Bengaluru"]
    assert pointed(tmp_path, [Match(original, 0.8, reasons)], [copy]) == [Match(copy, 0.8, reasons)]


def test_a_similar_title_cannot_replace_a_job_board_pick(tmp_path):
    pick = Match(job("linkedin"), 0.8)
    assert pointed(tmp_path, [pick], [job("lever", url="https://jobs.lever.co/acme/1")]) == [pick]


@pytest.mark.parametrize("change", [
    {"url": "https://jobs.lever.co/acme/2"},
    {"location": "London"},
    {"title": "C# Developer"},
])
def test_matching_titles_and_acceptable_cities_cannot_redirect_a_pick(tmp_path, change):
    fields = {"url": "https://jobs.lever.co/acme/1", "location": "Pune", "title": "C++ Developer"}
    pick = Match(job("linkedin", **fields), 0.8, ["In Pune"])
    other = job("lever", **{**fields, **change})
    profile = Profile(skills=["python"], locations=["Pune", "London"])
    config = Config({}, tmp_path)
    chosen = point([pick], [other], profile, ranking_settings(config), NOW, config)[0]
    assert chosen.job == pick.job
    assert "In Pune" in chosen.reasons


def test_a_copy_in_a_city_you_cannot_work_in_is_not_swapped_in(tmp_path):
    pick = Match(job("indeed"), 0.8)
    assert pointed(tmp_path, [pick], [job("lever", location="San Francisco")]) == [pick]


def test_the_copy_in_your_city_is_taken_from_several(tmp_path):
    here = job("greenhouse", "1", url="https://job-boards.greenhouse.io/acme/jobs/1")
    other = job("greenhouse", "2", url="https://job-boards.greenhouse.io/acme/jobs/2", location="San Francisco")
    original = job("naukri", url="https://boards.greenhouse.io/acme/jobs/1")
    assert pointed(tmp_path, [Match(original, 0.8)], [here, other])[0].job == here


@pytest.mark.parametrize("source", ["greenhouse", "hackernews"])
def test_picks_from_other_sources_stay_as_they_are(tmp_path, source):
    pick = Match(job(source, company="Stripe"), 0.8)
    assert pointed(tmp_path, [pick], [job("lever", "2", company="Stripe")]) == [pick]


def test_a_pick_at_a_company_you_list_leads_with_its_careers_page(tmp_path):
    (tmp_path / "companies.yaml").write_text("lever:\n  acme: Acme\n", encoding="utf-8")
    pick = Match(job("linkedin", company="ACME Pvt. Ltd."), 0.8, ["In Bengaluru"])
    assert pointed(tmp_path, [pick], companies={"builtin": False})[0].reasons == [
        "Apply on ACME Pvt. Ltd.'s careers page: https://jobs.lever.co/acme", "In Bengaluru",
    ]


def test_built_in_companies_are_listed_too(tmp_path):
    pick = Match(job("remoteok", company="Stripe"), 0.8)
    assert pointed(tmp_path, [pick])[0].reasons == ["Apply on Stripe's careers page: https://job-boards.greenhouse.io/stripe"]


def test_a_board_you_removed_is_not_linked(tmp_path):
    (tmp_path / "companies.yaml").write_text("removed:\n  - greenhouse:stripe\n", encoding="utf-8")
    pick = Match(job("remoteok", company="Stripe"), 0.8)
    assert pointed(tmp_path, [pick]) == [pick]


def test_a_pick_whose_link_is_on_a_careers_page_leads_with_that_page(tmp_path):
    pick = Match(job("himalayas", url="https://jobs.lever.co/acme/0b5a6c1e"), 0.8)
    assert pointed(tmp_path, [pick])[0].reasons == ["Apply on Acme's careers page: https://jobs.lever.co/acme"]


def test_a_careers_page_named_in_the_description_is_linked(tmp_path):
    pick = Match(job("linkedin", description="Python. Apply at https://acme.recruitee.com/o/python-engineer."), 0.8)
    assert pointed(tmp_path, [pick])[0].reasons == ["Apply on Acme's careers page: https://acme.recruitee.com"]


def test_a_pick_without_a_company_name_gets_the_link_too(tmp_path):
    pick = Match(job("indeed", company="", url="https://jobs.lever.co/acme/0b5a6c1e"), 0.8)
    assert pointed(tmp_path, [pick])[0].reasons == ["Apply on the company's careers page: https://jobs.lever.co/acme"]


def test_a_description_that_names_two_boards_is_not_linked(tmp_path):
    text = "Python. See https://jobs.lever.co/acme and https://job-boards.greenhouse.io/globex"
    pick = Match(job("linkedin", description=text), 0.8)
    assert pointed(tmp_path, [pick]) == [pick]


def test_a_board_a_job_board_pick_names_is_added_to_your_companies(tmp_path):
    pick = Match(job("linkedin", description="Python. Apply at https://jobs.lever.co/acme/1"), 0.8)
    assert add_companies(Config({}, tmp_path), [pick]) == [(Company("lever", "acme", "Acme"), pick.job)]
    assert read_user(tmp_path) == ([Company("lever", "acme", "Acme")], [])


def test_starter_config_has_the_direct_defaults():
    assert yaml.safe_load(template())["direct"] == DIRECT_DEFAULTS


def test_no_board_is_added_with_add_companies_off(tmp_path):
    pick = Match(job("linkedin", url="https://jobs.lever.co/acme/1"), 0.8)
    assert add_companies(Config({"direct": {"add_companies": False}}, tmp_path), [pick]) == []
    assert not (tmp_path / "companies.yaml").exists()


def test_a_board_from_a_pick_without_a_company_name_is_named_after_the_board(tmp_path):
    pick = Match(job("indeed", company="", url="https://jobs.lever.co/acme/1"), 0.8)
    assert add_companies(Config({}, tmp_path), [pick]) == [(Company("lever", "acme", "acme"), pick.job)]


def test_boards_listed_removed_or_named_twice_are_added_once_at_most(tmp_path):
    (tmp_path / "companies.yaml").write_text("removed:\n  - lever:gone\n", encoding="utf-8")
    picks = [
        Match(job("linkedin", "1", company="Stripe Payments", url="https://job-boards.greenhouse.io/stripe/jobs/1"), 0.9),
        Match(job("indeed", "2", company="Gone", url="https://jobs.lever.co/gone/2"), 0.8),
        Match(job("naukri", "3", company="Zoox", url="https://jobs.lever.co/zoox/3"), 0.7),
        Match(job("glassdoor", "4", company="Zoox Inc", url="https://jobs.lever.co/zoox/4"), 0.6),
        Match(job("hackernews", "5", company="Initech", description="https://jobs.lever.co/initech"), 0.5),
    ]
    added = add_companies(Config({}, tmp_path), picks)
    assert [(board.key, found.external_id) for board, found in added] == [("lever:zoox", "3")]
    assert read_user(tmp_path) == ([Company("lever", "zoox", "Zoox")], ["lever:gone"])
