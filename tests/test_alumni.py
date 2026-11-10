from hirejutsu.alumni import backgrounds
from hirejutsu.applicant import Applicant, Position, School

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


def test_your_background_is_your_schools_and_where_you_worked_before():
    assert backgrounds(ASHA) == [("school", RUNGTA), ("work", "Josh Technology Group")]


def test_jobs_without_an_end_date_are_where_you_work_now():
    assert backgrounds(Applicant(work=[Position("Developer", "Initech"), Position("Developer", "Globex")])) == []
