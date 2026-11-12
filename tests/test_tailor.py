from hirejutsu import tailor
from hirejutsu.bank import Bank
from hirejutsu.models import Job


def job(description="", title="Backend Engineer", company="Acme"):
    return Job("greenhouse", "1", title, company, "https://acme.com/jobs/1", description=description, id=7)


def test_the_summary_is_the_line_that_names_the_most_of_the_jobs_skills():
    bank = Bank(summaries=[
        "Data engineer who builds pipelines in Spark and Airflow.",
        "Backend engineer who builds APIs in Python, Django and Postgres.",
    ])
    wanted = tailor.wanted(job("You know Python, Django and PostgreSQL."), bank)
    assert tailor.summary(bank, wanted) == "Backend engineer who builds APIs in Python, Django and Postgres."


def test_the_first_summary_wins_a_tie():
    bank = Bank(summaries=["Engineer who writes Go.", "Engineer who writes Rust."])
    assert tailor.summary(bank, tailor.wanted(job("We use Java."), bank)) == "Engineer who writes Go."


def test_no_summaries_means_no_summary():
    assert tailor.summary(Bank(), tailor.wanted(job("Python"), Bank())) == ""


def test_the_jobs_skills_go_first_in_each_group():
    bank = Bank(skills={"Languages": ["Python", "Golang", "SQL"], "Tools": ["Docker", "K8s", "Temporal"]})
    wanted = tailor.wanted(job("Go and SQL on Kubernetes, with Temporal for workflows."), bank)
    assert tailor.skill_groups(bank, wanted) == {
        "Languages": ["Golang", "SQL", "Python"],
        "Tools": ["K8s", "Temporal", "Docker"],
    }


def test_skills_of_the_bank_that_the_job_names_are_wanted_once():
    bank = Bank(skills={"": ["Golang", "Temporal", "Airbyte"]})
    wanted = tailor.wanted(job("Go services that run Temporal workflows.", title="Engineer"), bank)
    assert list(wanted.skills) == ["Go", "Temporal"]
