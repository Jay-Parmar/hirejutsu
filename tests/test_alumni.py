import pytest
from fakes import fixture

from hirejutsu.alumni import alumni_in, backgrounds
from hirejutsu.applicant import Applicant, Position, School
from hirejutsu.referrals import Referrer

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
                 how=f"Went to {RUNGTA} too"),
        Referrer("Kavya Iyer", company, "", "https://www.linkedin.com/in/kavya-iyer",
                 how="Also worked at Josh Technology Group"),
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
