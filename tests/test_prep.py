from hirejutsu.bank import Bank, Bullet, Project, Role
from hirejutsu.prep import Evidence, evidence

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


def shown(asked, bank=BANK):
    return evidence(asked, bank)


def test_each_skill_comes_with_your_bullets_that_show_it_newest_job_first():
    asked = [("Python", "required"), ("PostgreSQL", "required"), ("Apache Kafka", "nice to have")]
    assert shown(asked) == [
        Evidence("Python", "required", [("Built payment APIs in Python and Django.", "Senior Engineer at Globex"),
                                         ("Wrote billing jobs in Python.", "Engineer at Initech")]),
        Evidence("PostgreSQL", "required", [("Cut report times by 40% with a read replica.",
                                              "Senior Engineer at Globex")]),
        Evidence("Apache Kafka", "nice to have", [("Streams card payments through Kafka.", "Streamer")]),
    ]


def test_a_job_without_a_company_is_named_by_its_title():
    bank = Bank(work=[Role("Freelance Developer", bullets=[Bullet("Built shops in Python.")])])
    assert shown([("Python", "other")], bank)[0].bullets == [("Built shops in Python.", "Freelance Developer")]
