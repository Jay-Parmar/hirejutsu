import logging

import pytest
from fakes import FakeClient, fixture, http_error

from hirejutsu.alumni import alumni_in, backgrounds, search
from hirejutsu.applicant import Applicant, Position, School
from hirejutsu.referrals import Referrer

TAVILY = "https://api.tavily.com/search"
RUNGTA = "Rungta College of Engineering and Technology"
ASHA = Applicant(
    work=[
        Position("SDE 2", "Razorpay Software", start="2023-01"),
        Position("SDE 1", "Razorpay", start="2021-06", end="2022-12"),
        Position("Software Engineer", "Josh Technology Group", start="2019-07", end="2021-05"),
        Position("Intern", "Josh Technology Group", start="2019-01", end="2019-06"),
    ],
    education=[School(RUNGTA, "B.E.")],
)
SHARED = [("school", RUNGTA), ("work", "Josh Technology Group")]


def test_your_background_is_your_schools_and_where_you_worked_before():
    assert backgrounds(ASHA) == SHARED


def test_jobs_without_an_end_date_are_where_you_work_now():
    assert backgrounds(Applicant(work=[Position("Developer", "Initech"), Position("Developer", "Globex")])) == []


def test_people_at_the_company_who_share_your_background_are_read_from_results():
    company = "Razorpay Software Private Limited"
    assert alumni_in(fixture("tavily_alumni.json")["results"], company, SHARED) == [
        Referrer("Rohan Mehta", company, "Software Engineer", "https://in.linkedin.com/in/rohan-mehta-5c6d7e",
                 how=f"Went to {RUNGTA} too", opener=f"Like you, I went to {RUNGTA}."),
        Referrer("Kavya Iyer", company, "", "https://www.linkedin.com/in/kavya-iyer",
                 how="Also worked at Josh Technology Group", opener="Like you, I worked at Josh Technology Group."),
    ]


@pytest.mark.parametrize("title, content", [
    ("Rohan - Software Engineer - Razorpay | LinkedIn", f"Education: {RUNGTA}"),
    ("Rohan Mehta - Software Engineer - Globex | LinkedIn", f"Education: {RUNGTA}. Formerly at Razorpay."),
    ("Rohan Mehta - Software Engineer - Razorpay | LinkedIn", "Education: Rungta College of Engineering"),
])
def test_results_need_a_name_the_company_and_your_whole_school_or_employer(title, content):
    result = {"title": title, "content": content, "url": "https://www.linkedin.com/in/rohan"}
    assert alumni_in([result], "Razorpay", SHARED) == []


def test_at_most_three_people_are_kept_for_a_company():
    results = [{"title": f"{name} Rao - Razorpay | LinkedIn", "content": f"Studied at {RUNGTA}",
                "url": f"https://www.linkedin.com/in/{name}"} for name in ("Anil", "Bina", "Chitra", "Dev")]
    assert [person.name for person in alumni_in(results, "Razorpay", SHARED)] == ["Anil Rao", "Bina Rao", "Chitra Rao"]


def searches(client):
    return [call[3] for call in client.calls if call[1] == TAVILY]


def test_each_company_is_searched_once_for_people_with_your_background():
    client = FakeClient({TAVILY: fixture("tavily_alumni.json")})
    found = search(client, "tvly-test", ["Razorpay", "Razorpay Software", "Initech"], SHARED, 5)
    query = f'"{RUNGTA}" OR "Josh Technology Group"'
    assert searches(client) == [
        {"query": f"Razorpay {query}", "include_domains": ["linkedin.com"], "max_results": 10},
        {"query": f"Initech {query}", "include_domains": ["linkedin.com"], "max_results": 10},
    ]
    assert [person.name for person in found["razorpay"]] == ["Rohan Mehta", "Kavya Iyer"]
    assert found["initech"] == []


def test_at_most_max_searches_companies_are_searched():
    client = FakeClient({TAVILY: {"results": []}})
    assert list(search(client, "tvly-test", ["Acme", "Globex", "Initech"], SHARED, 2)) == ["acme", "globex"]
    assert len(searches(client)) == 2


def test_a_past_employer_is_left_out_of_its_own_search():
    client = FakeClient({TAVILY: {"results": []}})
    search(client, "tvly-test", ["Josh Technology Group"], SHARED, 5)
    assert searches(client)[0]["query"] == f'Josh Technology Group "{RUNGTA}"'
    client = FakeClient({TAVILY: {"results": []}})
    assert search(client, "tvly-test", ["Josh Technology Group"], [("work", "Josh Technology Group")], 5) == {}
    assert searches(client) == []


def test_a_failed_search_is_reported_once_and_not_tried_again(caplog):
    client = FakeClient({TAVILY: http_error(401, TAVILY)})
    with caplog.at_level(logging.WARNING, logger="hirejutsu.alumni"):
        assert search(client, "tvly-wrong", ["Acme", "Globex"], SHARED, 5) == {}
    assert len(searches(client)) == 1
    assert "HTTP 401" in caplog.text
