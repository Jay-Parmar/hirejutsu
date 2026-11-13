from dataclasses import replace
from datetime import date, datetime

from hirejutsu.config import Config
from hirejutsu.models import Job
from hirejutsu.prep import Evidence, Pack, checklist, html_page, markdown, pack_paths, questions, save_pages, stories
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
    topics = {"Languages": ["Python", "Rust"], "Data stores": ["PostgreSQL"],
              "Cloud and infrastructure": ["Kubernetes"], "Practices": ["System Design"]}
    return Pack(
        JOB, history, found, stories(found), topics, "Years: the job asks 5+, you have 6",
        ["Data Engineer (id 2): applied on 2026-11-03, rejected on 2026-11-09"],
        [(PRIYA, "asked for a referral on 2026-11-02")], ["jobs@acme.com on 2026-11-05"],
        "https://job-boards.greenhouse.io/acme", questions(JOB),
        checklist(JOB, "backend.pdf", ["https://github.com/asha"]),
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
- PostgreSQL
  - From your resume: Skills: Python, PostgreSQL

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


def test_a_pack_with_nothing_to_show_points_to_the_gaps():
    pack = full_pack()
    pack.evidence = [Evidence("Kubernetes", "required")]
    pack.stories = []
    said = "Nothing on your resume shows what they ask. See Gaps."
    assert f"## What they ask, and your evidence\n\n{said}\n\n## Gaps\n" in markdown(pack, DAY)
    assert f"<p>{said}</p>" in html_page(pack, DAY)


def test_the_job_post_closes_the_pack_as_it_was_saved():
    pack = full_pack()
    pack.job = replace(JOB, description="We build payment APIs.\n\nRequirements:\n- Python <3\n")
    assert markdown(pack, DAY).endswith("\n## The job post\n\nWe build payment APIs.\n\nRequirements:\n- Python <3\n")
    page = html_page(pack, DAY)
    assert "<h2>The job post</h2>\n<p>We build payment APIs.</p><p>Requirements:</p><p>- Python &lt;3</p>" in page
    assert page.index("<h2>Checklist</h2>") < page.index("<h2>The job post</h2>")


def test_a_job_saved_without_its_post_has_no_such_part():
    assert "The job post" not in markdown(full_pack(), DAY)
    assert "The job post" not in html_page(full_pack(), DAY)


def test_a_person_you_know_says_how_you_know_them():
    pack = full_pack()
    pack.people = [(Referrer("Rahul Verma", "Acme", how="LinkedIn connection"), "not asked yet")]
    assert "- Rahul Verma (LinkedIn connection): not asked yet\n" in markdown(pack, DAY)


def test_html_page_shows_every_part_of_the_pack_in_order():
    page = html_page(full_pack(), DAY)
    assert "<title>Interview prep: Backend Engineer at Acme</title>" in page
    assert "Made on Friday, 13 November 2026 from what hirejutsu knows about the job and you." in page
    parts = ["The job", "What they ask, and your evidence", "Gaps", "Topics to revise", "The company",
             "Questions to ask them", "Checklist"]
    places = [page.index(f"<h2>{part}</h2>") for part in parts]
    assert places == sorted(places)
    assert ('<p class="facts"><span>Bengaluru</span><span><a href="https://acme.com/jobs/1" target="_blank" '
            'rel="noopener noreferrer">Job post</a></span><span>id 42</span><span>applied on 2026-11-03</span>'
            "</p>") in page
    assert '<li><span class="date">2026-11-12</span> interview: call on Tuesday</li>' in page


def test_html_page_gives_each_skill_its_evidence_and_the_stories_to_prepare():
    page = html_page(full_pack(), DAY)
    assert ('<li><strong>Python</strong> <span class="part">required</span><ul><li>Built payment APIs in Python and '
            'Django. <span class="where">Senior Engineer at Globex</span></li>') in page
    assert '<li><strong>PostgreSQL</strong><ul><li>From your resume: Skills: Python, PostgreSQL</li></ul></li>' in page
    assert "<li><strong>Kubernetes</strong>" not in page
    assert '<li><strong>Python</strong>: "Built payment APIs in Python and Django."</li>' in page
    assert "<li>Kubernetes (required): expect a question on it." in page
    assert "<li>Practices: System Design</li><li>Years: the job asks 5+, you have 6</li>" in page


def test_html_page_links_the_people_you_know_and_the_careers_page():
    page = html_page(full_pack(), DAY)
    assert ('<li><a href="https://www.linkedin.com/in/priya" target="_blank" rel="noopener noreferrer">Priya Sharma</a>'
            ", SDE 2: asked for a referral on 2026-11-02</li>") in page
    assert 'Careers page: <a href="https://job-boards.greenhouse.io/acme"' in page
    assert '<li><label><input type="checkbox"> Have the resume you sent at hand: backend.pdf</label></li>' in page


def test_html_page_says_what_it_did_not_find():
    page = html_page(empty_pack(), DAY)
    assert "<p>No skills found in the job.</p>" in page
    assert "<h2>Gaps</h2>\n<p>None found.</p>" in page
    assert '<h3>People you know there</h3>\n<p class="none">Nobody you know there.</p>' in page
    assert "Stories to prepare" not in page
    assert "Careers page" not in page


def test_html_page_escapes_what_it_shows():
    nasty = Job("lever", "5", '<script>alert("hi")</script>', "Fish & Chips", "javascript:alert(1)", id=5)
    eve = Referrer("<b>Eve</b>", "Fish & Chips", "<i>Boss</i>", "javascript:alert(2)")
    found = [Evidence("<u>Go</u>", "required", [("<s>Wrote Go.</s>", "<em>Acme</em>")])]
    pack = Pack(nasty, [(None, at(3), "<img src=x>")], found, stories(found), {"Other": ["<u>Go</u>"]}, "Years",
                ["<b>Job</b> (id 9): applied on 2026-11-03"], [(eve, "not asked yet")], ["<b>x</b>@acme.com"],
                "", questions(nasty), checklist(nasty, "<b>cv</b>.pdf", []))
    page = html_page(pack, DAY)
    for raw in ("<script>alert", "<b>", "<i>", "<u>", "<s>", "<em>", "<img"):
        assert raw not in page
    assert "Fish &amp; Chips" in page
    assert 'href="javascript:' not in page


def test_the_pages_are_plain_ascii_so_they_have_no_long_dashes():
    for pack in (full_pack(), empty_pack()):
        assert markdown(pack, DAY).isascii()
        assert html_page(pack, DAY).isascii()


def test_the_pack_is_saved_as_markdown_and_html_named_for_the_company_and_day(tmp_path):
    paths = save_pages(full_pack(), Config({}, tmp_path), DAY)
    folder = tmp_path / "reports"
    assert paths == [folder / "prep-Acme-2026-11-13.md", folder / "prep-Acme-2026-11-13.html"]
    assert paths[0].read_text(encoding="utf-8") == markdown(full_pack(), DAY)
    assert paths[1].read_text(encoding="utf-8") == html_page(full_pack(), DAY)


def test_another_interview_at_the_company_that_day_gets_pages_of_its_own(tmp_path):
    config = Config({}, tmp_path)
    first = save_pages(full_pack(), config, DAY)
    other = full_pack()
    other.job = Job("lever", "9", "Data Engineer", "Acme", "https://jobs.lever.co/acme/9", id=9)
    assert [path.name for path in save_pages(other, config, DAY)] == [
        "prep-Acme-2026-11-13_2.md", "prep-Acme-2026-11-13_2.html",
    ]
    assert first[0].read_text(encoding="utf-8").startswith("# Interview prep: Backend Engineer at Acme\n")
    again = full_pack()
    again.questions = ["What does a normal week look like?"]
    assert save_pages(again, config, DAY) == first
    assert "1. What does a normal week look like?\n" in first[0].read_text(encoding="utf-8")
    assert save_pages(other, config, DAY)[0].name == "prep-Acme-2026-11-13_2.md"


def test_the_company_goes_in_the_file_name_with_underscores_for_spaces_and_punctuation(tmp_path):
    job = Job("lever", "9", "Data Engineer", "Fish & Chips Ltd.", "https://jobs.lever.co/fish/9", id=9)
    assert pack_paths(tmp_path, job, DAY)[0].name == "prep-Fish_Chips_Ltd-2026-11-13.md"
