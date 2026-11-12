from hirejutsu.bank import Bank, Bullet, Role, load_bank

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
