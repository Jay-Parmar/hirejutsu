from datetime import date, datetime

from hirejutsu.models import Job
from hirejutsu.prep import Evidence, Pack, checklist, markdown, questions, stories
from hirejutsu.referrals import Referrer

DAY = date(2026, 11, 13)
JOB = Job("greenhouse", "1", "Backend Engineer", "Acme", "https://acme.com/jobs/1", "Bengaluru", id=42)
PRIYA = Referrer("Priya Sharma", "Acme", "SDE 2", "https://www.linkedin.com/in/priya")


def at(day, hour=10):
    """A local time on a day of November 2026."""
    return datetime(2026, 11, day, hour).astimezone()


def full_pack():
    """A pack with something in every part."""
    found = [
        Evidence("Python", "required", [("Built payment APIs in Python and Django.", "Senior Engineer at Globex"),
                                         ("Wrote billing jobs in Python.", "Engineer at Initech")]),
        Evidence("Kubernetes", "required"),
        Evidence("PostgreSQL", "other", line="Skills: Python, PostgreSQL"),
        Evidence("Rust", "nice to have"),
    ]
    history = [("applied", at(3), ""), (None, at(5), "Emailed jobs@acme.com"), ("interview", at(12), "call on Tuesday")]
    topics = {"Languages": ["Python", "Rust"], "Data stores": ["PostgreSQL"], "Cloud and infrastructure": ["Kubernetes"],
              "Practices": ["System Design"]}
    return Pack(
        JOB, history, found, stories(found), topics, "Years: the job asks 5+, you have 6",
        ["Data Engineer (id 2): applied on 2026-11-03, rejected on 2026-11-09"],
        [(PRIYA, "asked for a referral on 2026-11-02")], ["jobs@acme.com on 2026-11-05"],
        "https://job-boards.greenhouse.io/acme", questions(JOB), checklist(JOB, "backend.pdf", ["https://github.com/asha"]),
    )


def empty_pack():
    """A pack for a job that names no skills, at a company you know nothing about."""
    job = Job("lever", "2", "Office Manager", "Initech", "https://jobs.lever.co/initech/2", id=7)
    return Pack(job, [], [], [], {}, "Years: the job doesn't say, you have 6", [], [], [], "", questions(job),
                checklist(job, "resume.pdf", []))


def test_markdown_writes_every_part_of_the_pack_in_order():
    assert markdown(full_pack(), DAY) == """\
# Interview prep: Backend Engineer at Acme

Made on 2026-11-13 from what hirejutsu knows about the job and you.

## The job

Bengaluru | https://acme.com/jobs/1 | id 42 | applied on 2026-11-03

- 2026-11-03 applied
- 2026-11-05 Emailed jobs@acme.com
- 2026-11-12 interview: call on Tuesday

## What they ask, and your evidence

- Python (required)
  - Built payment APIs in Python and Django. (Senior Engineer at Globex)
  - Wrote billing jobs in Python. (Engineer at Initech)
- Kubernetes (required)
  - Your resume doesn't show it. See Gaps.
- PostgreSQL
  - From your resume: Skills: Python, PostgreSQL
- Rust (nice to have)
  - Your resume doesn't show it. See Gaps.

### Stories to prepare

Prepare a short story for each: the situation, what you did and the result.

1. Python: "Built payment APIs in Python and Django."
2. PostgreSQL: "Skills: Python, PostgreSQL"

## Gaps

They ask for these and your resume doesn't show them. Prepare an honest answer for each.

- Kubernetes (required): expect a question on it. Say what you know of it and how you would learn it.
- Rust (nice to have): say what you know of it, or how you would learn it.

## Topics to revise

- Languages: Python, Rust
- Data stores: PostgreSQL
- Cloud and infrastructure: Kubernetes
- Practices: System Design
- Years: the job asks 5+, you have 6

## The company

### Your other applications there

- Data Engineer (id 2): applied on 2026-11-03, rejected on 2026-11-09

### People you know there

- Priya Sharma, SDE 2: asked for a referral on 2026-11-02

They can tell you about the team and how interviews go there.

### Recruiters you emailed

- jobs@acme.com on 2026-11-05

Careers page: https://job-boards.greenhouse.io/acme

## Questions to ask them

1. What is the team working on, and what would I work on first?
2. How would you measure success in this role after the first three months?
3. How does the team release changes, and how does on-call work?
4. What are the next steps, and when can I expect to hear back?

## Checklist

- [ ] Have the resume you sent at hand: backend.pdf
- [ ] Links to have ready: https://acme.com/jobs/1, https://github.com/asha
- [ ] Confirm the time, the time zone and the place or video link, and who you will meet
"""


def test_markdown_says_what_it_did_not_find():
    text = markdown(empty_pack(), DAY)
    assert "## The job\n\nhttps://jobs.lever.co/initech/2 | id 7\n\n## What they ask, and your evidence\n" in text
    assert "## What they ask, and your evidence\n\nNo skills found in the job.\n\n## Gaps\n\nNone found.\n" in text
    assert "## Topics to revise\n\n- Years: the job doesn't say, you have 6\n" in text
    assert "### Your other applications there\n\nNone.\n" in text
    assert "### People you know there\n\nNobody you know there.\n\n### Recruiters you emailed\n\nNone.\n" in text
    assert "Careers page" not in text


def test_a_person_you_know_says_how_you_know_them():
    pack = full_pack()
    pack.people = [(Referrer("Rahul Verma", "Acme", how="LinkedIn connection"), "not asked yet")]
    assert "- Rahul Verma (LinkedIn connection): not asked yet\n" in markdown(pack, DAY)
