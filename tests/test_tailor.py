from hirejutsu import tailor
from hirejutsu.bank import Bank, Bullet, Project, Role
from hirejutsu.models import Job

PAYMENTS = "Build payment APIs in Python and Django on PostgreSQL. Payment reliability matters, and Kafka is a plus."


def job(description="", title="Backend Engineer", company="Acme"):
    return Job("greenhouse", "1", title, company, "https://acme.com/jobs/1", description=description, id=7)


def texts(picks):
    return [pick.bullet.text for pick in picks]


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


def test_a_job_keeps_the_bullets_that_fit_best_in_bank_order():
    role = Role("Engineer", bullets=[
        Bullet("Planned the team offsite."), Bullet("Built payment APIs in Python."), Bullet("Ran the book club."),
        Bullet("Wrote Django views."), Bullet("Hosted the hackathon."), Bullet("Tuned PostgreSQL queries."),
        Bullet("Organised the office party."), Bullet("Ran the Kafka cluster."),
    ])
    bank = Bank(work=[role])
    assert texts(tailor.role_picks(bank.work, tailor.wanted(job(PAYMENTS), bank))) == [
        "Planned the team offsite.", "Built payment APIs in Python.", "Ran the book club.", "Wrote Django views.",
        "Tuned PostgreSQL queries.", "Ran the Kafka cluster.",
    ]


def test_the_newest_job_keeps_the_most_bullets():
    bank = Bank(work=[Role(f"Engineer {n}", bullets=[Bullet(f"Wrote Python service {m}.") for m in range(8)])
                      for n in range(5)])
    picks = tailor.role_picks(bank.work, tailor.wanted(job(PAYMENTS), bank))
    assert [sum(pick.entry == n for pick in picks) for n in range(5)] == [6, 4, 3, 2, 2]


def test_tags_count_like_the_text():
    bullet = Bullet("Cut report times by 40%.", ["PostgreSQL", "Lightdash"])
    bank = Bank(work=[Role("Analyst", bullets=[bullet])])
    assert tailor.fit(bullet, tailor.wanted(job("PostgreSQL and Lightdash dashboards."), bank)) == (2, 0)


def test_words_the_job_uses_more_than_once_count_after_skills():
    wanted = tailor.wanted(job(PAYMENTS), Bank())
    bullets = [Bullet("Owned payment reliability for the engineers."), Bullet("Wrote Django views.")]
    picks = [tailor.Pick(0, bullet, tailor.fit(bullet, wanted)) for bullet in bullets]
    assert [pick.fit for pick in picks] == [(0, 2), (1, 0)]
    assert texts(tailor.best(picks, 1)) == ["Wrote Django views."]


def test_jobs_go_newest_first_with_current_ones_on_top():
    roles = [
        Role("Intern", start="2016", end="2017"), Role("Lead", start="2019", end="Present"),
        Role("Engineer", start="2017-07", end="Dec 2020"), Role("Senior Engineer", start="Jan 2021"),
        Role("Developer", start="2017", end="2020"),
    ]
    assert [role.title for role in tailor.by_date(roles)] == ["Senior Engineer", "Lead", "Engineer", "Developer", "Intern"]


def test_the_newest_job_keeps_the_most_bullets_wherever_the_bank_lists_it():
    bullets = [Bullet(f"Wrote Python service {m}.") for m in range(8)]
    bank = Bank(work=[Role("Engineer", start="2015", end="2018", bullets=bullets),
                      Role("Senior Engineer", start="2018", bullets=bullets)])
    resume = tailor.resume_for(job(PAYMENTS), bank)
    assert [role.title for role in resume.roles] == ["Senior Engineer", "Engineer"]
    assert [pick.entry for pick in resume.picks] == [0] * 6 + [1] * 4


def test_projects_are_added_only_for_skills_the_jobs_do_not_show():
    bank = Bank(
        work=[Role("Engineer", bullets=[Bullet("Built payment APIs in Python and Django.")])],
        projects=[
            Project("Blog", bullets=[Bullet("A Django blog.")]),
            Project("Streamer", "https://github.com/asha/streamer", bullets=[
                Bullet("Streams events through Kafka."), Bullet("Has a web page."), Bullet("Keeps them in Postgres."),
            ]),
            Project("Cache", bullets=[Bullet("Caches Kafka offsets.")]),
        ],
    )
    resume = tailor.resume_for(job(PAYMENTS), bank)
    assert [(pick.entry, pick.bullet.text) for pick in resume.picks] == [
        (0, "Built payment APIs in Python and Django."),
        (2, "Streams events through Kafka."),
        (2, "Keeps them in Postgres."),
    ]
