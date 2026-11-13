import pytest
import yaml

from hirejutsu import tailor
from hirejutsu.applicant import Applicant, School
from hirejutsu.bank import Bank, Bullet, Project, Role
from hirejutsu.config import Config, template
from hirejutsu.errors import ConfigError
from hirejutsu.models import Job
from hirejutsu.tailor import Block

PAYMENTS = "Build payment APIs in Python and Django on PostgreSQL. Payment reliability matters, and Kafka is a plus."
ASHA = Applicant(
    first_name="Asha", last_name="Rao", email="asha@example.com", phone="9876543210", phone_code="+91",
    address={"city": "Pune", "country": "India"}, links={"linkedin": "https://www.linkedin.com/in/asha"},
)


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
    titles = [role.title for role in tailor.by_date(roles)]
    assert titles == ["Senior Engineer", "Lead", "Engineer", "Developer", "Intern"]


def test_the_newest_job_keeps_the_most_bullets_wherever_the_bank_lists_it():
    bullets = [Bullet(f"Wrote Python service {m}.") for m in range(8)]
    bank = Bank(work=[Role("Engineer", start="2015", end="2018", bullets=bullets),
                      Role("Senior Engineer", start="2018", bullets=bullets)])
    resume = tailor.resume_for(job(PAYMENTS), bank, Applicant(), 100)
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
    resume = tailor.resume_for(job(PAYMENTS), bank, Applicant(), 100)
    assert [(pick.entry, pick.bullet.text) for pick in resume.picks] == [
        (0, "Built payment APIs in Python and Django."),
        (2, "Streams events through Kafka."),
        (2, "Keeps them in Postgres."),
    ]


def test_the_resume_reads_top_to_bottom():
    bank = Bank(
        summaries=["Backend engineer who builds payment APIs in Python."],
        skills={"Languages": ["Go", "Python"], "": ["Docker"]},
        work=[
            Role("Developer", "Globex", "", "2018", "2021", [Bullet("Wrote Django views.")]),
            Role("Senior Engineer", "Acme Payments", "Pune", "2021-04", "", [Bullet("Built payment APIs in Python.")]),
        ],
        projects=[Project("Streamer", "https://github.com/asha/streamer", [Bullet("Streams events through Kafka.")])],
        education=[School("University of Mumbai", "B.E.", "Computer Engineering", "2014", "2018")],
    )
    assert tailor.markdown(tailor.blocks(tailor.resume_for(job(PAYMENTS), bank, ASHA, 100))) == """# Asha Rao

Pune, India | asha@example.com | +91 9876543210 | https://www.linkedin.com/in/asha

## Summary

Backend engineer who builds payment APIs in Python.

## Skills

**Languages:** Python, Go

Docker

## Experience

### Senior Engineer | Acme Payments | Pune | Apr 2021 - Present

- Built payment APIs in Python.

### Developer | Globex | 2018 - 2021

- Wrote Django views.

## Projects

### Streamer | https://github.com/asha/streamer

- Streams events through Kafka.

## Education

**B.E., Computer Engineering** | University of Mumbai | 2014 - 2018
"""


def test_a_job_without_bullets_is_listed_and_empty_sections_are_left_out():
    bank = Bank(work=[Role("Engineer", "Acme")], projects=[Project("Blog", bullets=[Bullet("A blog.")])])
    blocks = tailor.blocks(tailor.resume_for(job(PAYMENTS), bank, Applicant(), 100))
    assert [(block.kind, block.text) for block in blocks] == [("heading", "Experience"), ("entry", "Engineer | Acme")]


def two_jobs(current, older):
    return Bank(work=[Role("Senior Engineer", start="2021", bullets=current),
                      Role("Engineer", start="2018", end="2021", bullets=older)])


def test_the_resume_keeps_to_the_line_budget_dropping_what_fits_least():
    current = [Bullet(f"Built Python service {n}.") for n in range(3)]
    current += [Bullet(f"Planned offsite {n}.") for n in range(3)]
    older = [Bullet("Wrote Django views."), Bullet("Ran the book club."), Bullet("Hosted the hackathon.")]
    resume = tailor.resume_for(job(PAYMENTS), two_jobs(current, older), Applicant(), 9)
    assert tailor.lines(tailor.blocks(resume)) == 9
    assert texts(resume.picks) == [
        "Built Python service 0.", "Built Python service 1.", "Built Python service 2.", "Planned offsite 0.",
        "Wrote Django views.",
    ]


def test_the_current_job_keeps_more_bullets_than_older_ones():
    current = [Bullet(f"Planned offsite {n}.") for n in range(6)]
    older = [Bullet(f"Wrote Django view {n}.") for n in range(4)]
    resume = tailor.resume_for(job(PAYMENTS), two_jobs(current, older), Applicant(), 10)
    assert [pick.entry for pick in resume.picks] == [0, 0, 0, 0, 1, 1]


def test_every_job_keeps_a_bullet_even_over_the_budget():
    current = [Bullet(f"Built Python service {n}.") for n in range(3)]
    older = [Bullet(f"Wrote Django view {n}.") for n in range(3)]
    resume = tailor.resume_for(job(PAYMENTS), two_jobs(current, older), Applicant(), 3)
    assert [pick.entry for pick in resume.picks] == [0, 0, 1]


def test_long_bullets_take_more_lines():
    long = Block("bullet", "Built " + "and ran many Python services " * 6)
    assert tailor.lines([Block("heading", "Experience"), Block("entry", "Engineer"), long]) == 2 + 1 + 2


def test_the_bank_is_resume_yaml_and_a_page_is_52_lines_unless_set(tmp_path):
    assert tailor.load_settings(Config({}, tmp_path)) == {"bank": "resume.yaml", "max_lines": 52}
    assert tailor.bank_path(Config({}, tmp_path)) == tmp_path / "resume.yaml"
    assert tailor.bank_path(Config({"tailor": {"bank": "bullets.yaml"}}, tmp_path)) == tmp_path / "bullets.yaml"


def test_max_lines_must_be_a_whole_number(tmp_path):
    with pytest.raises(ConfigError, match="tailor.max_lines must be a whole number"):
        tailor.load_settings(Config({"tailor": {"max_lines": "one page"}}, tmp_path))


def test_the_starter_config_shows_the_tailor_settings_with_their_defaults():
    lines = template().splitlines()
    block = []
    for line in lines[lines.index("# tailor:"):]:
        if not line.startswith("#"):
            break
        block.append(line[2:])
    assert yaml.safe_load("\n".join(block)) == {"tailor": tailor.TAILOR_DEFAULTS}
