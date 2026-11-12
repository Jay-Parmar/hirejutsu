from hirejutsu.fit import job_skills
from hirejutsu.models import Job


def job(description, title="Software Engineer"):
    return Job("demo", "1", title, "Acme", "https://x/1", description=description)


def test_a_job_names_skills_from_the_list_and_your_own():
    found = job_skills(job("We build on Django and Frobnicate.\nPostgres too.", "Python Developer"),
                       ["python", "frobnicate", "Rust"])
    assert found == [("Python", "other"), ("Django", "other"), ("frobnicate", "other"), ("PostgreSQL", "other")]


def test_skills_under_a_required_heading_come_first():
    description = "You will build services in Go and Kafka\nRequirements:\n- Python and SQL\nAbout us:\n- We run on AWS"
    assert job_skills(job(description), []) == [
        ("Python", "required"), ("SQL", "required"), ("Go", "other"), ("Apache Kafka", "other"), ("AWS", "other"),
    ]


def test_headings_can_be_plain_bold_or_markdown():
    for heading in ("What you\u2019ll need", "**Must have**", "## Minimum qualifications"):
        assert job_skills(job(f"Intro\n{heading}\n- Python"), []) == [("Python", "required")]


def test_a_line_that_names_a_skill_is_not_a_heading():
    description = "Requirements\n**Python**: 3+ years\n**Responsibilities**\n- Go services"
    assert job_skills(job(description), []) == [("Python", "required"), ("Go", "other")]
