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
