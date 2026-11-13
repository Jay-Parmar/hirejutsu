import pytest

from hirejutsu.applicant import School
from hirejutsu.bank import Bank, Bullet, Project, Role, load_bank
from hirejutsu.errors import ConfigError

BANK = """
summaries:
  - Backend engineer who builds payment APIs in Python and Go.
  - Engineer with a taste for clean data pipelines.
skills:
  Languages: [Python, Go, SQL]
  Tools: [Docker, Kubernetes]
work:
  - title: Senior Software Engineer
    company: Acme Payments
    location: Pune
    start: 2021-01
    end:
    bullets:
      - Built payment services in Go and Python on AWS.
      - Led the move from MySQL to PostgreSQL.
  - title: Software Engineer
    company: Globex
    start: 2018
    end: 2020
    bullets:
      - Wrote REST APIs with Django.
"""


def write(tmp_path, text):
    path = tmp_path / "resume.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_bank_holds_summaries_skills_and_jobs(tmp_path):
    bank = load_bank(write(tmp_path, BANK))
    assert bank.summaries == [
        "Backend engineer who builds payment APIs in Python and Go.",
        "Engineer with a taste for clean data pipelines.",
    ]
    assert bank.skills == {"Languages": ["Python", "Go", "SQL"], "Tools": ["Docker", "Kubernetes"]}
    assert bank.work == [
        Role("Senior Software Engineer", "Acme Payments", "Pune", "2021-01", "", [
            Bullet("Built payment services in Go and Python on AWS."),
            Bullet("Led the move from MySQL to PostgreSQL."),
        ]),
        Role("Software Engineer", "Globex", "", "2018", "2020", [Bullet("Wrote REST APIs with Django.")]),
    ]


def test_an_empty_file_is_an_empty_bank(tmp_path):
    assert load_bank(write(tmp_path, "")) == Bank()


def test_a_bullet_can_have_tags(tmp_path):
    bank = load_bank(write(tmp_path, """
work:
  - title: Engineer
    bullets:
      - text: Cut query times by 40%.
        tags: [PostgreSQL, performance]
      - text: Ran the on-call rota.
        tags: on-call
"""))
    assert bank.work[0].bullets == [
        Bullet("Cut query times by 40%.", ["PostgreSQL", "performance"]),
        Bullet("Ran the on-call rota.", ["on-call"]),
    ]


def test_bad_yaml_is_reported(tmp_path):
    with pytest.raises(ConfigError, match="resume.yaml"):
        load_bank(write(tmp_path, "work: [\n"))


def test_an_unknown_section_is_reported(tmp_path):
    with pytest.raises(ConfigError, match="Unknown section 'experience'"):
        load_bank(write(tmp_path, "experience: []\n"))


def test_sections_must_be_lists(tmp_path):
    with pytest.raises(ConfigError, match="'work' in .*resume.yaml must be a list"):
        load_bank(write(tmp_path, "work: Acme\n"))


def test_an_unknown_setting_names_the_entry(tmp_path):
    with pytest.raises(ConfigError, match="Unknown setting 'titel' in 'work' entry 2 in .*resume.yaml"):
        load_bank(write(tmp_path, "work:\n  - {title: Engineer}\n  - {titel: Developer}\n"))


def test_a_job_needs_a_title(tmp_path):
    with pytest.raises(ConfigError, match="'work' entry 1 in .*resume.yaml needs a title"):
        load_bank(write(tmp_path, "work:\n  - {company: Acme, bullets: [Built it.]}\n"))


def test_empty_entries_and_bullets_are_skipped(tmp_path):
    bank = load_bank(write(tmp_path, "work:\n  - title:\n    company:\n  - title: Engineer\n    bullets:\n      -\n"))
    assert bank.work == [Role("Engineer")]


def test_a_bullet_with_a_colon_needs_quotes(tmp_path):
    with pytest.raises(ConfigError, match="in a bullet of 'work' entry 1 in .*resume.yaml. Put quotes"):
        load_bank(write(tmp_path, "work:\n  - title: Engineer\n    bullets:\n      - Led the team: five people\n"))


def test_a_bullet_with_tags_needs_text(tmp_path):
    with pytest.raises(ConfigError, match="A bullet in 'work' entry 1 in .*resume.yaml has no text"):
        load_bank(write(tmp_path, "work:\n  - title: Engineer\n    bullets:\n      - tags: [SQL]\n"))


def test_the_bank_holds_projects_and_education(tmp_path):
    bank = load_bank(write(tmp_path, """
projects:
  - name: hirejutsu
    link: https://github.com/asha/hirejutsu
    bullets:
      - Picks the best daily job openings for a resume.
education:
  - school: University of Mumbai
    degree: B.E.
    field_of_study: Computer Engineering
    start: 2014
    end: 2018
"""))
    assert bank.projects == [
        Project("hirejutsu", "https://github.com/asha/hirejutsu", [Bullet("Picks the best daily job openings for a resume.")]),
    ]
    assert bank.education == [School("University of Mumbai", "B.E.", "Computer Engineering", "2014", "2018")]


def test_a_project_needs_a_name(tmp_path):
    with pytest.raises(ConfigError, match="'projects' entry 1 in .*resume.yaml needs a name"):
        load_bank(write(tmp_path, "projects:\n  - {link: https://asha.dev, bullets: [Built it.]}\n"))


def test_skills_can_be_one_plain_list(tmp_path):
    assert load_bank(write(tmp_path, "skills: [Python, Go]\n")).skills == {"": ["Python", "Go"]}


def test_a_skill_group_can_be_one_line(tmp_path):
    bank = load_bank(write(tmp_path, "skills:\n  Cloud: AWS (EKS, RDS), Docker, .NET\n"))
    assert bank.skills == {"Cloud": ["AWS (EKS, RDS)", "Docker", ".NET"]}


def test_skills_must_be_a_list_or_groups(tmp_path):
    with pytest.raises(ConfigError, match="'skills' in .*resume.yaml must be a list, or groups like"):
        load_bank(write(tmp_path, "skills: 42\n"))


def test_one_summary_can_be_written_as_text(tmp_path):
    assert load_bank(write(tmp_path, "summaries: Backend engineer.\n")).summaries == ["Backend engineer."]


def test_summaries_must_be_lines(tmp_path):
    with pytest.raises(ConfigError, match="'summaries' in .*resume.yaml must be a list"):
        load_bank(write(tmp_path, "summaries: {short: Engineer.}\n"))


def test_schools_have_no_bullets(tmp_path):
    with pytest.raises(ConfigError, match="Unknown setting 'bullets' in 'education' entry 1"):
        load_bank(write(tmp_path, "education:\n  - {school: Pune University, bullets: [Topped the class.]}\n"))
