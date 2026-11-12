from fakes import fixture

from hirejutsu.bank import Bullet, Role, from_resume


def test_the_summary_and_skills_of_a_resume_go_to_the_bank():
    bank, _ = from_resume(fixture("resume_sample.txt"))
    assert bank.summaries == ["Backend engineer with 6+ years of experience building payment APIs in Python and Go."]
    assert bank.skills == {
        "Languages": ["Python", "Go", "SQL", "JavaScript"],
        "Developer Tools": ["Git", "Docker", "Kubernetes", "Linux", "Jira"],
    }


def test_a_summary_paragraph_becomes_one_line_and_each_bullet_another():
    bank, _ = from_resume("## Profile\nBackend engineer who builds payment APIs\nin Python and Go.\n- Led a team of five.")
    assert bank.summaries == ["Backend engineer who builds payment APIs in Python and Go.", "Led a team of five."]


def test_skills_without_groups_are_one_list():
    bank, _ = from_resume("SKILLS:\nPython, Go, AWS (EKS, RDS)\n\N{BULLET} Docker | Kubernetes")
    assert bank.skills == {"": ["Python", "Go", "AWS (EKS, RDS)", "Docker", "Kubernetes"]}


def test_a_skill_line_that_wraps_stays_in_its_group():
    bank, _ = from_resume("Skills & Tools\nLanguages: Python, Go,\nRust\nTools: Git\nJira")
    assert bank.skills == {"Languages": ["Python", "Go", "Rust"], "Tools": ["Git"], "Other": ["Jira"]}


def test_jobs_and_their_bullets_go_to_the_bank():
    bank, _ = from_resume(fixture("resume_sample.txt"))
    assert bank.work == [
        Role("Senior Software Engineer", "Acme Payments", "", "Jan 2021", "", [
            Bullet("Built payment services in Go and Python on AWS (EKS, RDS, SQS)."),
            Bullet("Led the move from MySQL to PostgreSQL and cut query times by 40%."),
        ]),
        Role("Software Engineer", "Globex Corp", "", "Jul 2018", "Dec 2020", [
            Bullet("Developed REST APIs with Django and Celery, backed by Redis."),
            Bullet("Set up CI/CD with Jenkins and Docker; wrote unit tests with pytest."),
        ]),
        Role("Software Engineering Intern", "Initech", "", "May 2017", "Jul 2017", [
            Bullet("Built internal dashboards with React and Node.js."),
        ]),
        Role("Freelance Web Developer", "", "", "2016", "2017", [Bullet("Built WordPress sites for local shops.")]),
    ]


def test_a_heading_can_take_two_lines_and_a_bullet_can_wrap():
    bank, _ = from_resume(
        "Experience\n"
        "Acme Payments, Pune\n"
        "Senior Engineer    Jan 2021 - Present\n"
        "\N{BULLET} Built payment services in Go and Python on AWS (EKS, RDS,\n"
        "SQS) and kept them running.\n"
        "Software Engineer\n"
        "Globex | 2018 to 2020\n"
        "- Wrote Django views.\n"
    )
    assert bank.work == [
        Role("Senior Engineer", "Acme Payments", "Pune", "Jan 2021", "", [
            Bullet("Built payment services in Go and Python on AWS (EKS, RDS, SQS) and kept them running."),
        ]),
        Role("Software Engineer", "Globex", "", "2018", "2020", [Bullet("Wrote Django views.")]),
    ]


def test_bullets_without_marks_follow_a_dated_heading():
    bank, _ = from_resume(
        "WORK EXPERIENCE\n"
        "Senior Engineer at Acme, Jan 2021 - Present\n"
        "Built payment services in Go and Python on AWS.\n"
        "Led the move from MySQL to PostgreSQL\n"
        "Engineer at Globex, 2018 - 2020\n"
        "Wrote Django views for the shop.\n"
    )
    assert [(role.title, role.company, [bullet.text for bullet in role.bullets]) for role in bank.work] == [
        ("Senior Engineer", "Acme", ["Built payment services in Go and Python on AWS.",
                                     "Led the move from MySQL to PostgreSQL"]),
        ("Engineer", "Globex", ["Wrote Django views for the shop."]),
    ]


def test_lines_under_headings_the_bank_has_no_place_for_are_left_over():
    _, left = from_resume("Asha Rao\nasha@example.com\nCERTIFICATIONS\nAWS Certified Developer, 2023\nAwards:\n- Hackathon winner")
    assert left == ["AWS Certified Developer, 2023", "- Hackathon winner"]
