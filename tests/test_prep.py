from datetime import datetime
from pathlib import Path

import pytest
import yaml

from hirejutsu.bank import Bank, Bullet, Project, Role
from hirejutsu.config import template
from hirejutsu.fit import Fit
from hirejutsu.models import Job
from hirejutsu.prep import (
    PREP_DEFAULTS, Evidence, applications, applied_on, checklist, company_jobs, evidence, gaps, known_people,
    questions, recruiter_emails, sent_resume, stories, topics,
)
from hirejutsu.referrals import Referrer
from hirejutsu.store import Store

JOB = Job("greenhouse", "1", "Backend Engineer", "Acme", "https://acme.com/jobs/1", "Bengaluru",
          description="Requirements:\n- Python and Django\n- PostgreSQL\nNice to have:\n- Kafka", id=42)
BANK = Bank(
    work=[
        Role("Engineer", "Initech", start="2016-01", end="2018-06", bullets=[Bullet("Wrote billing jobs in Python.")]),
        Role("Senior Engineer", "Globex", start="2021-04", bullets=[
            Bullet("Built payment APIs in Python and Django."),
            Bullet("Cut report times by 40% with a read replica.", ["PostgreSQL"]),
            Bullet("Ran the book club."),
        ]),
    ],
    projects=[Project("Streamer", bullets=[Bullet("Streams card payments through Kafka.")])],
)
RESUME = Fit(Path("resume.pdf"), shown=[("Python", "Python developer"), ("Go", "Skills: Python, Go")])


def shown(asked, bank=BANK):
    return evidence(JOB, asked, RESUME, bank)


def test_each_skill_comes_with_your_bullets_that_show_it_newest_job_first():
    asked = [("Python", "required"), ("PostgreSQL", "required"), ("Apache Kafka", "nice to have")]
    assert shown(asked) == [
        Evidence("Python", "required", [("Built payment APIs in Python and Django.", "Senior Engineer at Globex"),
                                         ("Wrote billing jobs in Python.", "Engineer at Initech")]),
        Evidence("PostgreSQL", "required", [("Cut report times by 40% with a read replica.",
                                              "Senior Engineer at Globex")]),
        Evidence("Apache Kafka", "nice to have", [("Streams card payments through Kafka.", "Streamer")]),
    ]


def test_a_skill_keeps_the_three_bullets_that_fit_the_job_best():
    bank = Bank(work=[Role("Engineer", bullets=[
        Bullet("Wrote Python scripts."), Bullet("Taught Python."), Bullet("Built Django apps in Python on PostgreSQL."),
        Bullet("Ran Python meetups."),
    ])])
    assert [text for text, _ in shown([("Python", "required")], bank)[0].bullets] == [
        "Built Django apps in Python on PostgreSQL.", "Wrote Python scripts.", "Taught Python.",
    ]


def test_a_job_without_a_company_is_named_by_its_title():
    bank = Bank(work=[Role("Freelance Developer", bullets=[Bullet("Built shops in Python.")])])
    assert shown([("Python", "other")], bank)[0].bullets == [("Built shops in Python.", "Freelance Developer")]


def test_a_skill_no_bullet_shows_comes_with_the_resume_line_that_does():
    assert shown([("Go", "other"), ("Rust", "required")]) == [
        Evidence("Go", "other", line="Skills: Python, Go"), Evidence("Rust", "required"),
    ]


def test_your_resume_works_without_a_bank():
    assert shown([("Python", "required")], Bank()) == [Evidence("Python", "required", line="Python developer")]


def test_a_skill_only_the_skills_or_summaries_of_your_bank_name_comes_with_that_line():
    bank = Bank(summaries=["Backend engineer who builds APIs in Python and Scala."],
                skills={"Languages": ["Golang", "Rust"], "": ["Terraform"]})
    asked = [("Rust", "required"), ("Scala", "other"), ("Terraform", "other"), ("Go", "other"), ("Kubernetes", "other")]
    assert shown(asked, bank) == [
        Evidence("Rust", "required", line="Languages: Golang, Rust"),
        Evidence("Scala", "other", line="Backend engineer who builds APIs in Python and Scala."),
        Evidence("Terraform", "other", line="Terraform"),
        Evidence("Go", "other", line="Skills: Python, Go"),
        Evidence("Kubernetes", "other"),
    ]


def test_what_neither_a_bullet_nor_your_resume_shows_is_a_gap():
    found = [Evidence("Python", "required", [("Built APIs in Python.", "Engineer")]),
             Evidence("Kubernetes", "required"), Evidence("Go", "other", line="Skills: Python, Go"),
             Evidence("Rust", "nice to have")]
    assert gaps(found) == [Evidence("Kubernetes", "required"), Evidence("Rust", "nice to have")]


def bullets(*texts):
    return [(text, "Engineer at Globex") for text in texts]


def test_stories_go_to_the_skills_your_bullets_show_required_ones_first():
    found = [
        Evidence("Python", "required", bullets("Built APIs in Python.")),
        Evidence("SQL", "required", bullets("Tuned SQL queries.", "Wrote SQL reports.")),
        Evidence("Kubernetes", "required"),
        Evidence("Go", "other", bullets("Wrote Go services.", "Ran Go jobs.", "Taught Go.")),
        Evidence("Docker", "other", line="Skills: Docker"),
        Evidence("Rust", "nice to have", bullets("Wrote a Rust parser.")),
    ]
    assert stories(found) == [("SQL", "Tuned SQL queries."), ("Python", "Built APIs in Python."),
                              ("Go", "Wrote Go services."), ("Rust", "Wrote a Rust parser.")]


def test_there_are_at_most_five_stories():
    found = [Evidence(f"Skill {number}", "other", bullets(f"Did {number}.")) for number in range(7)]
    assert [skill for skill, _ in stories(found)] == ["Skill 0", "Skill 1", "Skill 2", "Skill 3", "Skill 4"]


def test_skills_only_your_resume_shows_make_up_three_stories():
    found = [Evidence("Go", "required", line="Skills: Python, Go"),
             Evidence("Python", "other", bullets("Built APIs in Python.")),
             Evidence("Docker", "other", line="Used Docker daily"), Evidence("Rust", "nice to have", line="Rust")]
    assert stories(found) == [("Python", "Built APIs in Python."), ("Go", "Skills: Python, Go"),
                              ("Docker", "Used Docker daily")]
    assert stories([Evidence("Go", "required")]) == []


def test_a_skill_takes_a_bullet_no_story_uses_yet_or_else_shares_a_story():
    payments = "Built payment APIs in Python and Django."
    found = [Evidence("Python", "required", bullets(payments, "Wrote Python jobs.")),
             Evidence("Django", "required", bullets(payments)),
             Evidence("REST", "other", bullets(payments, "Designed REST APIs."))]
    assert stories(found) == [("Python, Django", payments), ("REST", "Designed REST APIs.")]


def test_five_stories_can_show_more_than_five_skills():
    found = [Evidence(f"Skill {number}", "other", bullets(f"Did {max(number, 1)}.")) for number in range(7)]
    assert stories(found) == [("Skill 0, Skill 1", "Did 1."), ("Skill 2", "Did 2."), ("Skill 3", "Did 3."),
                              ("Skill 4", "Did 4."), ("Skill 5", "Did 5.")]


def test_skills_on_one_line_of_your_resume_share_a_story():
    found = [Evidence("Go", "required", line="Languages: Python, Go, SQL"), Evidence("Docker", "other", line="Docker"),
             Evidence("Linux", "other", line="Linux"), Evidence("Git", "other", line="Git"),
             Evidence("SQL", "other", line="Languages: Python, Go, SQL")]
    assert stories(found) == [("Go, SQL", "Languages: Python, Go, SQL"), ("Docker", "Docker"), ("Linux", "Linux")]


def test_topics_to_revise_are_the_skills_the_job_names_in_plain_groups():
    asked = [("Python", "required"), ("PostgreSQL", "required"), ("Django", "other"), ("AWS", "other"),
             ("Unit Testing", "other"), ("frobnicate", "other"), ("Go", "nice to have"), ("Figma", "nice to have")]
    assert list(topics(JOB, asked).items()) == [
        ("Languages", ["Python", "Go"]),
        ("Frameworks and tools", ["Django"]),
        ("Data stores", ["PostgreSQL"]),
        ("Cloud and infrastructure", ["AWS"]),
        ("Practices", ["Unit Testing"]),
        ("Other", ["frobnicate", "Figma"]),
    ]


def test_each_skill_goes_in_the_group_of_its_heading_in_the_skill_list():
    asked = [("Apache Kafka", "other"), ("Redis", "other"), ("Kubernetes", "other"), ("Agile", "other")]
    assert topics(JOB, asked) == {"Frameworks and tools": ["Apache Kafka"], "Data stores": ["Redis"],
                                  "Cloud and infrastructure": ["Kubernetes"], "Practices": ["Agile"]}
    assert topics(JOB, []) == {}


def posting(description, title="Backend Engineer"):
    return Job("greenhouse", "2", title, "Acme", "https://acme.com/jobs/2", description=description, id=43)


@pytest.mark.parametrize("description", [
    "You will build services that run at scale.",
    "Design scalable APIs.",
    "Large-scale data processing.",
    "Own the architecture of our payments platform.",
    "Experience with distributed systems.",
])
def test_system_design_is_a_topic_when_the_job_talks_about_scale_or_architecture(description):
    assert topics(posting(description), [("Python", "other")])["Practices"] == ["System Design"]


@pytest.mark.parametrize("description", [
    "We are a distributed team across four time zones.",
    "Pay scale: band 3.",
    "You will own the information architecture of the app.",
])
def test_system_design_is_not_a_topic_otherwise(description):
    assert "Practices" not in topics(posting(description), [("Python", "other")])


def test_system_design_is_named_once():
    assert topics(posting("Distributed systems."), [("System Design", "required")]) == {"Practices": ["System Design"]}


def test_the_questions_to_ask_are_about_the_team_success_and_the_next_steps():
    assert questions(posting("", "Account Manager")) == [
        "What is the team working on, and what would I work on first?",
        "How would you measure success in this role after the first three months?",
        "What are the next steps, and when can I expect to hear back?",
    ]


@pytest.mark.parametrize("title", ["Backend Engineer", "Senior Software Developer", "SDE 2", "Engineering Manager",
                                   "DevOps Lead", "Technical Lead", "SDET", "Member of Technical Staff"])
def test_engineering_roles_also_ask_about_releases_and_on_call(title):
    asked = questions(posting("", title))
    assert asked[2] == "How does the team release changes, and how does on-call work?"
    assert len(asked) == 4


def at(day, hour=10):
    """A local time on a day of November 2026."""
    return datetime(2026, 11, day, hour).astimezone()


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        store.upsert_jobs([
            Job("greenhouse", "1", "Backend Engineer", "Acme", "https://acme.com/jobs/1"),
            Job("lever", "2", "Data Engineer", "Acme Inc.", "https://jobs.lever.co/acme/2"),
            Job("lever", "3", "Platform Engineer", "ACME", "https://jobs.lever.co/acme/3"),
            Job("lever", "4", "Site Reliability Engineer", "Acme", "https://jobs.lever.co/acme/4"),
            Job("lever", "5", "Data Engineer", "Globex", "https://jobs.lever.co/globex/5"),
            Job("lever", "6", "Frontend Engineer", "Acme", "https://jobs.lever.co/acme/6"),
        ], at(1))
        yield store


def test_the_jobs_at_the_company_are_those_with_a_history(store):
    for job_id in (5, 4, 2, 1):
        store.set_status(job_id, "saved", at=at(2))
    assert [job.id for job, _ in company_jobs(store, store.get_job(1))] == [4, 2, 1]


def test_your_other_applications_at_the_company_say_how_they_went(store):
    store.set_status(1, "applied", at=at(2))
    store.set_status(2, "applied", at=at(3))
    store.set_status(2, "rejected", at=at(9))
    store.set_status(3, "applied", at=at(4))
    store.add_note(3, "No reply after 21 days", at=at(25))
    store.set_status(4, "saved", at=at(5))
    store.set_status(5, "applied", at=at(5))
    job = store.get_job(1)
    assert applications(company_jobs(store, job), job) == [
        "Data Engineer (id 2): applied on 2026-11-03, rejected on 2026-11-09",
        "Platform Engineer (id 3): applied on 2026-11-04, no reply after 21 days",
    ]


PRIYA = Referrer("Priya Sharma", "Acme", "SDE 2", "https://www.linkedin.com/in/priya")
RAHUL = Referrer("Rahul Verma", "Acme")
ANITA = Referrer("Anita Rao", "Acme")


def test_the_people_you_know_there_say_whether_you_asked_them(store):
    store.add_note(2, "Asked Priya Sharma for a referral", at=at(3))
    store.add_note(1, "Asked priya sharma for a referral", at=at(2))
    store.add_note(2, "Asked Rahul Verma for a referral", at=at(4))
    store.add_note(5, "Asked Anita Rao for a referral", at=at(4))
    job = store.get_job(1)
    assert known_people(company_jobs(store, job), [PRIYA, RAHUL, ANITA], job) == [
        (PRIYA, "asked for a referral on 2026-11-02"),
        (RAHUL, "asked for a referral on 2026-11-04 for Data Engineer (id 2)"),
        (ANITA, "not asked yet"),
    ]


def test_the_recruiters_you_emailed_there_come_oldest_first(store):
    store.add_note(1, "Emailed jane@acme.com, jobs@acme.com", at=at(5))
    store.add_note(2, "Emailed hr@acme.com", at=at(3))
    store.add_note(5, "Emailed jobs@globex.com", at=at(4))
    job = store.get_job(1)
    assert recruiter_emails(company_jobs(store, job), job) == [
        "hr@acme.com on 2026-11-03 about Data Engineer (id 2)",
        "jane@acme.com, jobs@acme.com on 2026-11-05",
    ]


def test_you_applied_when_you_last_marked_the_job_applied():
    history = [("saved", at(1), ""), ("applied", at(2), ""), (None, at(3), "Emailed jobs@acme.com"),
               ("applied", at(4), ""), ("interview", at(9), "")]
    assert applied_on(history) == at(4)
    assert applied_on([("interview", at(9), "")]) is None


def test_the_resume_you_sent_is_the_newest_tailored_for_the_company_by_the_day_you_applied(tmp_path):
    for name in ("Asha_Rao_Resume_Acme_2026-11-02.docx", "Asha_Rao_Resume_Acme_2026-11-03.docx",
                 "Asha_Rao_Resume_Acme_2026-11-03_2.docx", "Asha_Rao_Resume_Acme_2026-11-09.docx",
                 "Asha_Rao_Resume_Acme_Robotics_2026-11-03.docx", "Asha_Rao_Cover_Note_Acme_2026-11-03.docx",
                 "Asha_Rao_Resume_Acme_2026-11-03.md"):
        (tmp_path / name).write_text("", encoding="utf-8")
    fit = Fit(tmp_path / "backend.pdf")
    by_then, newest = sent_resume(tmp_path, JOB, at(3), fit, True), sent_resume(tmp_path, JOB, None, fit, True)
    assert by_then == "Asha_Rao_Resume_Acme_2026-11-03_2.docx in the tailored folder"
    assert newest == "Asha_Rao_Resume_Acme_2026-11-09.docx in the tailored folder"


def test_without_a_tailored_resume_you_sent_the_version_that_fits_best(tmp_path):
    fit, folder = Fit(tmp_path / "backend.pdf"), tmp_path / "tailored"
    assert sent_resume(folder, JOB, at(3), fit, True) == "backend.pdf, the version that fits this job best"
    assert sent_resume(folder, JOB, at(3), fit, False) == "backend.pdf"


def test_the_checklist_has_the_resume_you_sent_the_links_to_have_ready_and_what_to_confirm():
    assert checklist(JOB, "backend.pdf", ["https://www.linkedin.com/in/asha", "https://github.com/asha"]) == [
        "Have the resume you sent at hand: backend.pdf",
        "Links to have ready: https://acme.com/jobs/1, https://www.linkedin.com/in/asha, https://github.com/asha",
        "Confirm the time, the time zone and the place or video link, and who you will meet",
    ]


def test_starter_config_has_the_prep_defaults():
    assert yaml.safe_load(template())["prep"] == PREP_DEFAULTS
