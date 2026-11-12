from hirejutsu.fit import job_skills
from hirejutsu.models import Job


def job(description, title="Software Engineer"):
    return Job("demo", "1", title, "Acme", "https://x/1", description=description)


def test_a_job_names_skills_from_the_list_and_your_own():
    found = job_skills(job("We build on Django and Frobnicate.\nPostgres too.", "Python Developer"),
                       ["python", "frobnicate", "Rust"])
    assert found == [("Python", "other"), ("Django", "other"), ("frobnicate", "other"), ("PostgreSQL", "other")]
