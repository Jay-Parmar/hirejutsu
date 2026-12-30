import html
import csv
import hashlib
import json
from datetime import date, datetime, timezone
from email import policy
from email.parser import BytesParser
from pathlib import Path

import pytest
import yaml

from hirejutsu import outreach, outreach_batches
from hirejutsu.applicant import Applicant
from hirejutsu.config import Config, template
from hirejutsu.contacts import Contact, Person, guesses
from hirejutsu.errors import HirejutsuError
from hirejutsu.models import Job, Match, Profile

DAY = date(2026, 11, 4)
SKILLS = "Skills: Python, Django, PostgreSQL (5 of 20)"
ASHA = Applicant(
    first_name="Asha", last_name="Rao", phone="9876543210", phone_code="+91",
    links={"linkedin": "https://www.linkedin.com/in/asha", "github": "https://github.com/asha"},
)


def settings(**values):
    return outreach.load_settings(Config({"outreach": values}, Path(".")))


def pick(source="greenhouse", reasons=(SKILLS,), **fields):
    values = {"title": "Backend Engineer", "company": "Acme", "url": "https://jobs.acme.com/1"}
    values.update(fields)
    return Match(Job(source, "1", **values, id=12), 0.8, list(reasons))


def draft(match=None, years=6, applicant=ASHA, contacts=(), people=(), **values):
    match = match or pick()
    return outreach.draft(match, list(contacts), list(people), Profile(years=years), applicant, settings(**values))


def test_board_picks_are_left_out_by_default():
    picks = [pick("greenhouse"), pick("remoteok"), pick("hackernews"), pick("linkedin"), pick("workday")]
    kept = outreach.picks_to_write(picks, settings())
    assert [match.job.source for match in kept] == ["greenhouse", "hackernews", "workday"]


def test_sources_setting_changes_the_list():
    kept = outreach.picks_to_write([pick("greenhouse"), pick("remoteok")], settings(sources=["remoteok"]))
    assert [match.job.source for match in kept] == ["remoteok"]


def test_the_draft_says_where_you_saw_the_role_and_why_you_fit():
    email = draft()
    assert email.subject == "Backend Engineer role at Acme"
    assert outreach.email_text(email) == (
        "Hi Acme team,\n"
        "\n"
        "I saw the Backend Engineer role at Acme (https://jobs.acme.com/1) and wanted to write to you directly.\n"
        "I have 6 years of experience, much of it with Python, Django and PostgreSQL, which the role asks for.\n"
        "Could you pass my profile to the hiring manager, or would you have time for a short call?\n"
        "Thank you for your time.\n"
        "\n"
        "Best regards,\n"
        "Asha Rao\n"
        "+91 9876543210\n"
        "https://www.linkedin.com/in/asha\n"
        "https://github.com/asha"
    )


def test_the_pitch_gets_a_line_of_its_own():
    email = draft(pitch="Last year I cut our API response times in half.")
    assert "which the role asks for.\nLast year I cut our API response times in half.\nCould you" in email.body


def test_a_pitch_left_empty_in_the_config_adds_nothing():
    assert draft(pitch=None).body == draft().body


@pytest.mark.parametrize("reasons, years, line", [
    ([SKILLS], 1, "I have 1 year of experience, much of it with Python, Django and PostgreSQL, which"),
    (["Skills: Go (1 of 9)"], 9.7, "I have 9+ years of experience, much of it with Go, which the role asks for."),
    (["Skills: Go (1 of 9)"], 0.5, "I work with Go, which the role asks for."),
    ([SKILLS], None, "I work with Python, Django and PostgreSQL, which the role asks for."),
    (["AI: Strong fit", "Posted today"], 6, "I have 6 years of experience and would like to bring it to Acme."),
])
def test_the_fit_line_uses_what_is_known(reasons, years, line):
    assert line in draft(pick(reasons=reasons), years=years).body


def test_without_skills_or_years_the_fit_line_is_left_out():
    assert draft(pick(reasons=[]), years=None).body.splitlines()[1].startswith("Could you pass my profile")


def test_a_title_that_already_says_roles_is_not_doubled():
    email = draft(pick(title="Open roles"))
    assert email.subject == "Open roles at Acme"
    assert email.body.startswith("I saw the Open roles at Acme (")


def test_the_sign_off_has_what_the_applicant_details_have():
    assert draft(applicant=Applicant(first_name="Asha", phone="9876543210")).signature == "Best regards,\nAsha\n9876543210"
    assert draft(applicant=Applicant()).signature == "Best regards,"


def test_mailto_link_fills_in_the_address_subject_and_text():
    link = outreach.mailto("jobs@acme.com", "Backend Engineer role at Acme", "Hi Acme team,\n\nYes & no")
    assert link == (
        "mailto:jobs@acme.com?subject=Backend%20Engineer%20role%20at%20Acme"
        "&body=Hi%20Acme%20team%2C%0D%0A%0D%0AYes%20%26%20no"
    )


def test_mailto_link_without_an_address_leaves_the_to_line_empty():
    assert outreach.mailto("", "Hello", "Hi") == "mailto:?subject=Hello&body=Hi"


def test_markdown_lists_each_job_with_its_contacts_and_draft():
    email = draft(contacts=[Contact("jobs@acme.com", "job post", "stated"),
                            Contact("careers@acme.com", "https://acme.com/careers", "site")])
    text = outreach.markdown([email], DAY)
    assert text.startswith("# Recruiter emails for 2026-11-04\n")
    assert "## 1. Backend Engineer at Acme\nhttps://jobs.acme.com/1 | via Greenhouse career pages | id 12\n" in text
    assert "- jobs@acme.com (stated): job post\n- careers@acme.com (site): https://acme.com/careers\n" in text
    assert "```\nSubject: Backend Engineer role at Acme\n\nHi Acme team,\n\nI saw the Backend Engineer role" in text
    assert f"[Write email]({outreach.mailto('jobs@acme.com', email.subject, outreach.email_text(email))})" in text
    assert "After sending it: `hirejutsu outreach sent 12 jobs@acme.com`" in text


def test_markdown_without_contacts_leaves_the_address_to_you():
    text = outreach.markdown([draft()], DAY)
    assert "- Nobody found." in text
    assert "[Write email](mailto:?subject=" in text
    assert "`hirejutsu outreach sent 12 <address>`" in text


def test_html_page_shows_each_job_with_its_contacts_and_draft():
    email = draft(contacts=[Contact("jobs@acme.com", "job post", "stated"),
                            Contact("careers@acme.com", "https://acme.com/careers", "site")])
    page = outreach.html_page([email], DAY)
    assert "<title>Recruiter emails for 2026-11-04</title>" in page
    assert "Wednesday, 4 November 2026" in page
    assert "1 job to write about" in page
    assert '<a href="https://jobs.acme.com/1" target="_blank" rel="noopener noreferrer">Backend Engineer</a>' in page
    assert ">Acme</p>" in page
    assert "<span>via Greenhouse career pages</span><span>id 12</span>" in page
    assert '<span class="sure">stated</span> <span class="found">job post</span>' in page
    assert '<span class="sure">site</span> <span class="found">https://acme.com/careers</span>' in page
    assert '<pre class="draft">Subject: Backend Engineer role at Acme' in page
    write = html.escape(outreach.mailto("jobs@acme.com", email.subject, outreach.email_text(email)))
    assert f'<a class="open" href="{write}">Write email</a>' in page
    other = html.escape(outreach.mailto("careers@acme.com", email.subject, outreach.email_text(email)))
    assert f'<a href="{other}">careers@acme.com</a>' in page
    assert 'data-command="hirejutsu outreach sent 12 jobs@acme.com"' in page


def test_html_page_counts_the_jobs():
    assert "2 jobs to write about" in outreach.html_page([draft(), draft()], DAY)


def test_html_page_without_contacts_says_so():
    assert "<li>Nobody found.</li>" in outreach.html_page([draft()], DAY)


def test_html_page_escapes_job_text():
    nasty = pick(title='<script>alert("hi")</script>', company="Fish & Chips", url='https://x/a?b=1&c="2"')
    page = outreach.html_page([draft(nasty, contacts=[Contact("a@b.com", "<b>post</b>", "stated")])], DAY)
    assert "<script>alert" not in page
    assert "&lt;script&gt;alert(&quot;hi&quot;)&lt;/script&gt;" in page
    assert "Fish &amp; Chips" in page
    assert "&lt;b&gt;post&lt;/b&gt;" in page
    assert 'href="https://x/a?b=1&amp;c=&quot;2&quot;"' in page


def test_html_page_loads_nothing_from_the_internet():
    page = outreach.html_page([draft()], DAY)
    for loads in ("src=", "url(", "<link", "@import"):
        assert loads not in page


def test_html_page_links_jobs_only_to_web_addresses():
    assert 'href="javascript:' not in outreach.html_page([draft(pick(url="javascript:alert(1)"))], DAY)


def test_drafts_are_saved_next_to_the_daily_reports(tmp_path):
    paths = outreach.save_drafts([draft()], Config({}, tmp_path), DAY)
    assert paths == [tmp_path / "reports" / "outreach-2026-11-04.md", tmp_path / "reports" / "outreach-2026-11-04.html"]
    assert paths[0].read_text(encoding="utf-8").startswith("# Recruiter emails for 2026-11-04")
    assert paths[1].read_text(encoding="utf-8").startswith("<!doctype html>")


def test_both_pages_link_to_searches_for_finding_someone_yourself():
    text = outreach.markdown([draft()], DAY)
    assert "Find someone yourself: [Web search](https://www.google.com/search?q=%22Acme%22%20recruiter" in text
    assert " | [LinkedIn people search](https://www.linkedin.com/search/results/people/?keywords=Acme%20recruiter)" in text
    page = outreach.html_page([draft()], DAY)
    assert ('<a href="https://www.linkedin.com/search/results/people/?keywords=Acme%20recruiter" target="_blank" '
            'rel="noopener noreferrer">LinkedIn people search</a>') in page


def test_a_known_person_is_greeted_by_first_name():
    careers = Contact("careers@acme.com", "https://acme.com/careers", "site")
    jane = Contact("jane.doe@acme.com", "Jane Doe, Talent Acquisition Partner", "guess", "Jane Doe")
    assert outreach.email_text(draft(contacts=[jane])).startswith("Hi Jane,\n\nI saw the")
    email = draft(contacts=[careers, jane])
    assert outreach.email_text(email).startswith("Hi Acme team,\n")
    assert outreach.email_text(email, jane).startswith("Hi Jane,\n")
    page = outreach.html_page([email], DAY)
    assert 'href="mailto:jane.doe@acme.com?subject=Backend%20Engineer%20role%20at%20Acme&amp;body=Hi%20Jane%2C' in page


def test_contacts_found_together_share_a_line():
    contacts = [Contact("careers@acme.com", "https://acme.com/careers", "site"),
                Contact("jobs@acme.com", "https://acme.com/careers", "site"),
                *guesses(Person("Jane Doe", "Recruiter", "https://www.linkedin.com/in/jane"), "acme.com")]
    text = outreach.markdown([draft(contacts=contacts)], DAY)
    assert "\n- careers@acme.com, jobs@acme.com (site): https://acme.com/careers\n" in text
    assert "\n- jane.doe@acme.com, jane@acme.com, janedoe@acme.com, jdoe@acme.com (guess): Jane Doe, Recruiter\n" in text
    page = outreach.html_page([draft(contacts=contacts)], DAY)
    assert page.count('<li><a href="mailto:') == 2
    assert page.count('href="mailto:') == len(contacts) + 1


def test_recruiters_found_by_search_link_to_their_profiles():
    email = draft(people=[Person("Jane Doe", "Talent Acquisition Partner", "https://www.linkedin.com/in/jane-doe")])
    text = outreach.markdown([email], DAY)
    assert "Recruiters found: [Jane Doe, Talent Acquisition Partner](https://www.linkedin.com/in/jane-doe)" in text
    page = outreach.html_page([email], DAY)
    assert ('<a href="https://www.linkedin.com/in/jane-doe" target="_blank" rel="noopener noreferrer">Jane Doe</a>, '
            "Talent Acquisition Partner") in page
    assert "Recruiters found" not in outreach.markdown([draft()], DAY)


def test_starter_config_has_the_outreach_defaults():
    assert yaml.safe_load(template())["outreach"] == outreach.OUTREACH_DEFAULTS


NOW = datetime(2026, 11, 6, 12, 30, 1, tzinfo=timezone.utc)


def test_linkedin_exports_one_unsent_email_per_published_recipient_with_resume(tmp_path):
    resume = tmp_path / "current resume.pdf"
    content = b"%PDF-1.7 resume example"
    resume.write_bytes(content)
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nemail: asha@example.com\n", encoding="utf-8")
    email = draft(pick("linkedin", posted_at=NOW, tags=["linkedin-window-hours:24"]), contacts=[
        Contact("Jane@acme.com", "https://acme.com/team/jane", "site", "Jane Doe"),
        Contact("careers@acme.com", "job post", "stated"),
    ])
    paths = outreach.save_linkedin_drafts([email], Config({}, tmp_path), NOW, resume_path=resume,
                                          metadata={"hours": 24, "window_note": "Dates are day precision.",
                                                    "coverage_note": "Bangalore and Pune searches."})
    folder = tmp_path / "reports" / "linkedin-outreach-20261106-123001"
    assert paths[:4] == [folder / "index.html", folder / "drafts.md", folder / "drafts.json", folder / "contacts.csv"]
    assert len(paths) == 6
    messages = [BytesParser(policy=policy.default).parsebytes(path.read_bytes()) for path in paths[4:]]
    assert [str(message["To"]) for message in messages] == ["jane@acme.com", "careers@acme.com"]
    for message in messages:
        assert message["From"] == "asha@example.com"
        assert message["Subject"] == email.subject
        assert message["X-Unsent"] == "1"
        assert message["Cc"] is None and message["Bcc"] is None
        body = message.get_body(preferencelist=("plain",)).get_content()
        assert "I've attached my resume. Please refer me for this role or any other opportunities" in body
        assert email.match.job.url in body
        assert "short call" not in body
        attached = list(message.iter_attachments())
        assert len(attached) == 1
        assert attached[0].get_filename() == "current resume.pdf"
        assert attached[0].get_content_type() == "application/pdf"
        assert attached[0].get_payload(decode=True) == content
    assert messages[0].get_body(preferencelist=("plain",)).get_content().splitlines()[0] == "Hi Jane,"
    manifest = json.loads(paths[2].read_text(encoding="utf-8"))
    assert manifest["drafts_only"] is True
    assert manifest["metadata"]["hours"] == 24
    assert manifest["resume"]["sha256"] == hashlib.sha256(content).hexdigest()
    assert manifest["counts"] == {"jobs": 1, "recipient_drafts": 2, "unique_recipients": 2, "jobs_without_contacts": 0}
    assert manifest["drafts"][0]["posted_at"] == NOW.isoformat()
    assert manifest["jobs"][0]["tags"] == ["linkedin-window-hours:24"]
    assert manifest["drafts"][0]["tags"] == ["linkedin-window-hours:24"]
    assert manifest["drafts"][0]["contact_source_url"] == "https://acme.com/team/jane"
    assert "I've attached my resume" in manifest["drafts"][0]["body"]
    assert "I've attached my resume" not in paths[1].read_text(encoding="utf-8")
    assert manifest["drafts"][1]["contact_source_url"] == email.match.job.url
    page = paths[0].read_text(encoding="utf-8")
    assert 'href="emails/001-Acme-jane-acme-com.eml"' in page
    assert "Resume attached: current resume.pdf" in page
    assert "Dates are day precision." in page
    assert "Bangalore and Pune searches." in page
    assert "2 unsent drafts" in page
    assert "[jane@acme.com](emails/001-Acme-jane-acme-com.eml)" in paths[1].read_text(encoding="utf-8")


@pytest.mark.parametrize("evidence", ["configured", "listing", "neither"])
def test_search_hits_alone_do_not_receive_resume_attachments(tmp_path, evidence):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.7 example")
    link = "https://www.linkedin.com/jobs/view/123"
    description = "Apply at https://acme.com/jobs" if evidence == "listing" else ""
    sites = {"Acme": "https://acme.com/"} if evidence == "configured" else {}
    config = Config({"linkedin_outreach": {"company_sites": sites}}, tmp_path)
    email = draft(pick("linkedin", url=link, description=description), contacts=[
        Contact("jobs@acme.com", "https://acme.com/jobs", "site"),
        Contact("careers@acme.example", "https://acme.example/team", "site"),
    ])
    paths = outreach.save_linkedin_drafts([email], config, NOW, resume_path=resume)
    manifest = json.loads(paths[2].read_text(encoding="utf-8"))
    for path, record, expected in zip(paths[4:], manifest["drafts"], (evidence != "neither", False), strict=True):
        message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
        assert bool(list(message.iter_attachments())) is expected
        assert record["resume_attached"] is expected
        assert bool(record["resume_path"]) is expected
        assert ("I've attached my resume" in record["body"]) is expected
        assert ("Confirm the company domain" in record["company_evidence"]) is not expected
    for path in paths[:2]:
        assert "No resume attached. Confirm the company domain" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("configured", [False, True])
def test_competing_domains_need_a_configured_site_for_attachments(tmp_path, configured):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.7 example")
    sites = {"Acme": "https://acme.com/"} if configured else {}
    config = Config({"linkedin_outreach": {"company_sites": sites}}, tmp_path)
    posting = pick("linkedin", url="https://linkedin.com/jobs/view/42",
                   description="Contact jobs@acme.net or hiring@acme.com")
    contacts = [Contact(address, "job post", "stated") for address in ("jobs@acme.net", "hiring@acme.com")]
    paths = outreach.save_linkedin_drafts([draft(posting, contacts=contacts)], config, NOW, resume)
    messages = [BytesParser(policy=policy.default).parsebytes(path.read_bytes()) for path in paths[4:]]
    assert [bool(list(message.iter_attachments())) for message in messages] == [False, configured]


def test_linkedin_exports_drop_guesses_invalid_addresses_and_duplicate_contacts(tmp_path):
    contacts = [Contact("jobs@acme.com", "job post", "stated"),
                Contact("JOBS@ACME.COM", "https://acme.com/careers", "site"),
                Contact("jane@acme.com", "Jane Doe", "guess", "Jane Doe"),
                Contact("jobs@acme.com\nBcc: wrong@example.com", "job post", "stated")]
    paths = outreach.save_linkedin_drafts([draft(contacts=contacts)], Config({}, tmp_path), NOW)
    assert len(paths) == 5
    manifest = json.loads(paths[2].read_text(encoding="utf-8"))
    assert [record["email"] for record in manifest["drafts"]] == ["jobs@acme.com"]
    assert "jane@acme.com" not in paths[0].read_text(encoding="utf-8")
    assert "wrong@example.com" not in paths[1].read_text(encoding="utf-8")
    with paths[3].open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 1
    assert rows[0]["email"] == "jobs@acme.com"
    assert rows[0]["resume_attached"] == "False"


def test_linkedin_export_runs_do_not_overwrite_previous_results(tmp_path):
    cfg = Config({}, tmp_path)
    first = outreach.save_linkedin_drafts([draft()], cfg, NOW)
    previous = first[0].read_bytes()
    second = outreach.save_linkedin_drafts([], cfg, NOW)
    assert second[0].parent.name == "linkedin-outreach-20261106-123001-1"
    assert first[0].read_bytes() == previous
    assert first[0].parent != second[0].parent
    assert outreach_batches.recent(cfg) == [second[0].parent.name, first[0].parent.name]


def test_only_original_exports_are_reviewable_by_the_profile_that_created_them(tmp_path):
    cfg = Config({"reports_dir": str(tmp_path / "shared")}, tmp_path / "profile")
    other = Config(cfg.data, tmp_path / "another")
    files = outreach.save_linkedin_drafts([draft(contacts=[Contact("jobs@acme.com", "job post", "stated")])],
                                          cfg, NOW)
    batch = files[0].parent.name
    assert outreach_batches.recent(other) == []
    with pytest.raises(ValueError):
        outreach_batches.load(other, batch)
    with pytest.raises(ValueError):
        outreach_batches.load(cfg, "../" + batch)
    records = outreach_batches.load(cfg, batch)
    assert outreach_batches.email_matches(cfg, batch, records[0])
    assert not outreach_batches.email_matches(cfg, batch, {**records[0], "eml": "../elsewhere.eml"})
    files[4].write_bytes(b"changed")
    assert not outreach_batches.email_matches(cfg, batch, records[0])
    files[2].write_bytes(b"{}")
    with pytest.raises(ValueError):
        outreach_batches.load(cfg, batch)


def test_linkedin_export_without_contacts_keeps_review_and_search_links(tmp_path):
    paths = outreach.save_linkedin_drafts([draft()], Config({}, tmp_path), NOW,
                                         metadata={"warnings": ["Search unavailable <retry>"]})
    assert len(paths) == 4
    manifest = json.loads(paths[2].read_text(encoding="utf-8"))
    assert manifest["counts"]["jobs_without_contacts"] == 1
    assert manifest["drafts"] == []
    page = paths[0].read_text(encoding="utf-8")
    assert "No published email addresses found." in page
    assert "Search unavailable &lt;retry&gt;" in page
    assert "LinkedIn people search" in page


def test_linkedin_export_sanitizes_header_lines_and_filenames(tmp_path):
    email = draft(pick(company="../Acme\\Bad:<script>"), contacts=[Contact("jane@acme.com", "job post", "stated")])
    email.subject = "Backend engineer\r\nBcc: wrong@example.com"
    paths = outreach.save_linkedin_drafts([email], Config({}, tmp_path), NOW)
    message = BytesParser(policy=policy.default).parsebytes(paths[4].read_bytes())
    assert message["Bcc"] is None
    assert str(message["Subject"]) == "Backend engineer Bcc: wrong@example.com"
    assert paths[4].parent == paths[0].parent / "emails"
    assert "<script>" not in paths[4].name
    assert ".." not in paths[4].name
    assert "../Acme\\Bad:<script>" not in paths[0].read_text(encoding="utf-8")
    assert "&lt;script&gt;" in paths[0].read_text(encoding="utf-8")


def test_linkedin_export_quotes_spreadsheet_formulas_from_listing_text(tmp_path):
    email = draft(pick(company="=2+2"), contacts=[Contact("jobs@acme.com", "job post", "stated")])
    paths = outreach.save_linkedin_drafts([email], Config({}, tmp_path), NOW)
    with paths[3].open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["company"] == "'=2+2"
    assert json.loads(paths[2].read_text(encoding="utf-8"))["jobs"][0]["company"] == "=2+2"


def test_linkedin_export_attaches_docx_and_reports_unsupported_resume_type(tmp_path):
    email = draft(contacts=[Contact("jobs@acme.com", "job post", "stated")])
    resume = tmp_path / "resume.docx"
    resume.write_bytes(b"docx example")
    paths = outreach.save_linkedin_drafts([email], Config({}, tmp_path), NOW, resume_path=resume)
    message = BytesParser(policy=policy.default).parsebytes(paths[4].read_bytes())
    assert list(message.iter_attachments())[0].get_content_type() == (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    resume = tmp_path / "resume.txt"
    resume.write_text("resume example", encoding="utf-8")
    paths = outreach.save_linkedin_drafts([email], Config({}, tmp_path), NOW, resume_path=resume)
    message = BytesParser(policy=policy.default).parsebytes(paths[4].read_bytes())
    assert list(message.iter_attachments()) == []
    assert "Only PDF and DOCX resumes" in paths[0].read_text(encoding="utf-8")


def test_linkedin_export_missing_resume_fails_before_creating_report(tmp_path):
    with pytest.raises(HirejutsuError, match="Cannot read the resume attachment"):
        outreach.save_linkedin_drafts([draft()], Config({}, tmp_path), NOW, resume_path=tmp_path / "missing.pdf")
    assert not (tmp_path / "reports").exists()
