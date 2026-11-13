from docx import Document
from fakes import fixture

from hirejutsu.applicant import School
from hirejutsu.bank import Bank, Bullet, Project, Role, from_resume, load_bank, read_resume, starter_text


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


def test_the_list_paragraphs_of_a_word_resume_are_bullets(tmp_path):
    document = Document()
    for line, style in [
        ("Experience", "Heading 1"), ("Senior Engineer | Acme | Jan 2021 - Present", None),
        ("Built payment services in Go.", "List Bullet"), ("Mentored four engineers", "List Bullet"),
        ("Engineer | Globex | 2018 - 2020", None), ("Wrote Django views", "List Bullet"),
    ]:
        document.add_paragraph(line, style=style)
    path = tmp_path / "resume.docx"
    document.save(str(path))
    bank, _ = from_resume(read_resume(path))
    assert [(role.title, role.company, [bullet.text for bullet in role.bullets]) for role in bank.work] == [
        ("Senior Engineer", "Acme", ["Built payment services in Go.", "Mentored four engineers"]),
        ("Engineer", "Globex", ["Wrote Django views"]),
    ]


def test_other_resumes_are_read_as_they_are(tmp_path):
    path = tmp_path / "resume.txt"
    path.write_text("Experience\nEngineer | Acme | 2018 - 2020\nWrote Django views\n", encoding="utf-8")
    assert read_resume(path) == "Experience\nEngineer | Acme | 2018 - 2020\nWrote Django views\n"


def test_projects_go_to_the_bank_with_their_links():
    bank, _ = from_resume(
        "Personal Projects\n"
        "Streamer | github.com/asha/streamer\n"
        "- Streams events through Kafka.\n"
        "hirejutsu (https://github.com/asha/hirejutsu) 2024\n"
        "Picks the best jobs every morning.\n"
        "Job Board\n"
        "- Lists jobs.\n"
    )
    assert bank.projects == [
        Project("Streamer", "github.com/asha/streamer", [Bullet("Streams events through Kafka.")]),
        Project("hirejutsu", "https://github.com/asha/hirejutsu", [Bullet("Picks the best jobs every morning.")]),
        Project("Job Board", "", [Bullet("Lists jobs.")]),
    ]


def test_schools_go_to_the_bank():
    bank, left = from_resume(fixture("resume_sample.txt"))
    assert bank.education == [School("University of Mumbai", "B.E. Computer Engineering", start="2014", end="2018")]
    assert left == []


def test_a_long_line_with_dates_is_part_of_the_heading_not_a_bullet():
    bank, left = from_resume(
        "Education\n"
        "Rungta College of Engineering and Technology\n"
        "Bachelor of Engineering in Computer Science and Engineering 2015 - 2019\n"
    )
    assert bank.education == [School("Rungta College of Engineering and Technology",
                                     "Bachelor of Engineering in Computer Science and Engineering",
                                     start="2015", end="2019")]
    assert left == []


def test_a_school_with_a_grade_and_one_year():
    bank, left = from_resume(
        "EDUCATION\n"
        "B.Tech in Computer Science, IIT Bombay, CGPA 8.5/10, 2018\n"
        "- Topped the class in algorithms.\n"
        "HSC, Pune Junior College 2012 - 2014\n"
    )
    assert bank.education == [
        School("IIT Bombay", "B.Tech in Computer Science", end="2018", grade="CGPA 8.5/10"),
        School("Pune Junior College", "HSC", start="2012", end="2014"),
    ]
    assert left == ["Topped the class in algorithms."]


def test_lines_under_headings_the_bank_has_no_place_for_are_left_over():
    _, left = from_resume("Asha Rao\nasha@example.com\nCERTIFICATIONS\nAWS Certified Developer, 2023\nAwards:\n- Hackathon winner")
    assert left == ["AWS Certified Developer, 2023", "- Hackathon winner"]


def write_starter(tmp_path, bank, left=()):
    path = tmp_path / "resume.yaml"
    path.write_text(starter_text(bank, list(left)), encoding="utf-8")
    return path


def test_the_starter_file_reads_back_as_the_same_bank(tmp_path):
    bank, left = from_resume(fixture("resume_sample.txt"))
    assert load_bank(write_starter(tmp_path, bank, left)) == bank


def test_the_starter_file_explains_itself_and_keeps_what_fits_nowhere_as_comments(tmp_path):
    bank, left = from_resume("Projects\nStreamer | github.com/asha/streamer\n- Streams events: fast.\nAwards\n- Hackathon")
    path = write_starter(tmp_path, bank, left)
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Your resume as a bank of true lines to pick from.")
    assert text.endswith("\n# - Hackathon\n")
    assert load_bank(path) == bank


def test_a_starter_file_without_anything_found_is_an_empty_bank(tmp_path):
    assert load_bank(write_starter(tmp_path, Bank())) == Bank()
