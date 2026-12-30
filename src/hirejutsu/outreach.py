"""Drafting emails to recruiters about the day's picks. Nothing here sends anything."""

import csv
import hashlib
import json
import os
import re
from dataclasses import dataclass, replace
from datetime import date, datetime
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from html import escape
from importlib import resources
from pathlib import Path
from string import Template
from urllib.parse import quote, urlencode

from . import outreach_batches
from .applicant import EMAIL, Applicant, load_applicant
from .companies import ATSES
from .config import Config
from .contacts import Contact, Person, company_domain, on_domain, search_links, site_domain
from .errors import HirejutsuError
from .models import Job, Match, Profile
from .report import source_label, web_link
from .store import Store

OUTREACH_DEFAULTS = {
    # Company career pages, and Hacker News, where companies post their own jobs. Job boards are
    # left out because a board's listing rarely says who at the company to write to.
    "sources": [*ATSES, "hackernews"],
    "pitch": "",
    "search": "",
    "search_key_env": "TAVILY_API_KEY",
    "ai": False,
}
SEARCH_APIS = ("tavily",)
# The skills reason of a pick, like "Skills: Python, Django (5 of 20)".
SKILLS_REASON = re.compile(r"Skills: (.+) \(\d+ of \d+\)")
ROLE_WORDS = {"role", "roles", "position", "positions"}
# How the note that you emailed someone about a job starts.
EMAILED = "Emailed "
REFERRAL = "Please refer me for this role or any other opportunities you think would be a good fit for me."
ATTACHED_REFERRAL = "I've attached my resume. " + REFERRAL


@dataclass
class Draft:
    """An email about one pick, the contacts it could go to, surest first, and recruiters found by search."""

    match: Match
    contacts: list[Contact]
    people: list[Person]
    subject: str
    body: str
    signature: str
    number: int | None = None

    @property
    def best(self) -> Contact | None:
        return self.contacts[0] if self.contacts else None

    @property
    def to(self) -> str:
        """The surest address, or "" when none was found."""
        return self.best.address if self.best else ""


def load_settings(config: Config) -> dict:
    settings = config.section("outreach", OUTREACH_DEFAULTS)
    if settings["search"] and settings["search"] not in SEARCH_APIS:
        raise HirejutsuError(f"Unknown outreach.search '{settings['search']}'. Use tavily, or leave it empty.")
    return settings


def search_key(settings: dict) -> str:
    """The search API key from the environment variable in search_key_env. Empty when search is off."""
    return os.environ.get(settings["search_key_env"] or "", "") if settings["search"] else ""


MOVED_ON = ("interview", "offer", "rejected", "skipped")


def can_contact(job: Job) -> bool:
    """Should a new recruiter email or referral ask be drafted?"""
    return job.closed_at is None and job.status not in MOVED_ON


def picks_to_write(matches: list[Match], settings: dict) -> list[Match]:
    """Open picks from the sources in outreach.sources."""
    return [match for match in matches if can_contact(match.job) and match.job.source in settings["sources"]]


def left_out(matches: list[Match], settings: dict) -> str:
    """Why some of the day's picks have no draft."""
    closed = sum(match.job.closed_at is not None for match in matches)
    inactive = sum(match.job.closed_at is None and not can_contact(match.job) for match in matches)
    boards = len(matches) - closed - inactive - len(picks_to_write(matches, settings))
    reasons = []
    if boards:
        reasons.append(f"Left out {boards} of {len(matches)} picks because they come from job boards. "
                       "Add their sources to outreach.sources to write about them too.")
    if closed:
        reasons.append(f"Skipped {closed} closed {'pick' if closed == 1 else 'picks'}.")
    if inactive:
        reasons.append(f"Left out {inactive} {'pick' if inactive == 1 else 'picks'} you moved on from.")
    return " ".join(reasons)


def draft(match: Match, contacts: list[Contact], people: list[Person], profile: Profile, applicant: Applicant,
          settings: dict) -> Draft:
    job = match.job
    if job.source == "linkedin":
        skills = shared_skills(match)
        years = years_text(profile.years)
        intro = f"I saw the {role(job)} at {job.company} on LinkedIn."
        if years:
            intro += f" I have {years} of experience."
        if skills:
            intro += f" I work with {and_list(skills)}."
        pitch = str(settings["pitch"] or "").strip()
        body = "\n\n".join(part for part in (intro, pitch, job.url, REFERRAL) if part)
        return Draft(match, contacts, people, f"{job.title} at {job.company}", body, signature(applicant))
    lines = [
        f"I saw the {role(job)} at {job.company} ({job.url}) and wanted to write to you directly.",
        fit_line(match, profile.years),
        # A pitch left empty in the config reads as None.
        str(settings["pitch"] or "").strip(),
        "Could you pass my profile to the hiring manager, or would you have time for a short call?",
        "Thank you for your time.",
    ]
    body = "\n".join(line for line in lines if line)
    return Draft(match, contacts, people, f"{role(job)} at {job.company}", body, signature(applicant))


def role(job: Job) -> str:
    """The job title as a role, like "Backend Engineer role", leaving titles like "Open roles" as they are."""
    words = job.title.split()
    return job.title if words and words[-1].lower() in ROLE_WORDS else f"{job.title} role"


def fit_line(match: Match, years: float | None) -> str:
    """Your years and up to three skills the job and your resume share, as far as they are known."""
    skills = shared_skills(match)
    experience = years_text(years)
    if experience:
        if skills:
            return f"I have {experience} of experience, much of it with {and_list(skills)}, which the role asks for."
        return f"I have {experience} of experience and would like to bring it to {match.job.company}."
    return f"I work with {and_list(skills)}, which the role asks for." if skills else ""


def years_text(years: float | None) -> str:
    """Whole years, like "6 years", or "9+ years" for the 9.7 a resume can give. Empty below one year."""
    if not years or years < 1:
        return ""
    whole = int(years)
    plus = "+" if years > whole else ""
    return f"{whole}{plus} year" if whole == 1 and not plus else f"{whole}{plus} years"


def shared_skills(match: Match) -> list[str]:
    for reason in match.reasons:
        found = SKILLS_REASON.fullmatch(reason)
        if found:
            return found.group(1).split(", ")[:3]
    return []


def and_list(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def signature(applicant: Applicant) -> str:
    phone = " ".join(part for part in (applicant.phone_code, applicant.phone) if part) if applicant.phone else ""
    lines = ["Best regards,", applicant.name, phone, *applicant.links.values()]
    return "\n".join(line for line in lines if line)


def email_text(draft: Draft, contact: Contact | None = None) -> str:
    """The whole email to the surest contact, or the one given, greeting a known person by first name."""
    contact = contact or draft.best
    first = contact.name.split()[0] if contact and contact.name else ""
    greeting = f"Hi {first}," if first else f"Hi {draft.match.job.company} team,"
    return f"{greeting}\n\n{draft.body}\n\n{draft.signature}"


def mailto(address: str, subject: str, text: str) -> str:
    """A link that opens a new email in your mail app with the address, subject and text filled in."""
    # Mail apps read line breaks in a mailto body as CRLF.
    query = urlencode({"subject": subject, "body": text.replace("\n", "\r\n")}, quote_via=quote)
    return f"mailto:{quote(address, safe='@')}?{query}"


def sent_note(addresses: list[str]) -> str:
    return EMAILED + ", ".join(addresses)


def emailed(store: Store, job_id: int) -> bool:
    """True once a note says you emailed someone about the job."""
    return any(note.startswith(EMAILED) for _, _, note in store.history(job_id))


def sent_command(draft: Draft) -> str:
    return f"hirejutsu outreach sent {draft.match.job.id} {draft.to or '<address>'}"


def contact_groups(contacts: list[Contact]) -> list[list[Contact]]:
    """Contacts found in the same place and just as sure, together, like the guesses for one person."""
    groups: dict[tuple[str, str], list[Contact]] = {}
    for contact in contacts:
        groups.setdefault((contact.confidence, contact.found), []).append(contact)
    return list(groups.values())


def contact_line(group: list[Contact]) -> str:
    return f"{', '.join(contact.address for contact in group)} ({group[0].confidence}): {group[0].found}"


def markdown(drafts: list[Draft], day: date) -> str:
    lines = [f"# Recruiter emails for {day.isoformat()}", ""]
    for number, draft in enumerate(drafts, start=1):
        job = draft.match.job
        lines += [f"## {draft.number or number}. {job.title} at {job.company}",
                  f"{job.url} | via {source_label(job.source)} | id {job.id}", "", "Who to write to:"]
        lines += [f"- {contact_line(group)}" for group in contact_groups(draft.contacts)] or ["- Nobody found."]
        if draft.people:
            found = " | ".join(f"[{person.name}, {person.role}]({person.link})" for person in draft.people)
            lines += ["", f"Recruiters found: {found}"]
        searches = " | ".join(f"[{label}]({url})" for label, url in search_links(job.company))
        lines += ["", f"Find someone yourself: {searches}"]
        lines += ["", "```", f"Subject: {draft.subject}", "", email_text(draft), "```", ""]
        lines += [f"[Write email]({mailto(draft.to, draft.subject, email_text(draft))})", "",
                  f"After sending it: `{sent_command(draft)}`", ""]
    return "\n".join(lines)


def save_drafts(drafts: list[Draft], config: Config, day: date, picks: list[Match] | None = None) -> list[Path]:
    """Write the drafts to outreach-YYYY-MM-DD.md and .html in the reports folder. Returns the files."""
    if picks:
        numbers = {match.job.id: number for number, match in enumerate(picks, start=1)}
        drafts = [replace(draft, number=numbers[draft.match.job.id]) for draft in drafts]
    folder = config.reports_dir
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for suffix, render in (("md", markdown), ("html", html_page)):
        path = folder / f"outreach-{day.isoformat()}.{suffix}"
        path.write_text(render(drafts, day), encoding="utf-8")
        paths.append(path)
    return paths


def _company_evidence(config: Config, job: Job) -> tuple[str, str]:
    sites = config.section("linkedin_outreach").get("company_sites", {})
    for company, site in sites.items():
        if str(company).casefold() == job.company.casefold():
            return site_domain(site, job.company), "Configured company site"
    return company_domain(job), "Domain in the job listing"


def save_linkedin_drafts(drafts: list[Draft], config: Config, now: datetime,
                         resume_path: Path | None = None, metadata: dict | None = None) -> list[Path]:
    """Save a review page and an unsent email for every published recipient, preserving earlier runs."""
    details, attachment = _resume_export(resume_path)
    applicant = load_applicant(config)
    folder = _new_outreach_folder(config.reports_dir, now)
    prepared = []
    records = []
    jobs = []
    emails = []
    seen = set()
    for item in drafts:
        contacts = []
        for contact in item.contacts:
            address = contact.address.strip().lower()
            key = (item.match.job.key, address)
            if contact.confidence not in ("stated", "site") or not EMAIL.fullmatch(address) or key in seen:
                continue
            seen.add(key)
            contacts.append(replace(contact, address=address, name=_header_text(contact.name)))
        item = replace(item, contacts=contacts, subject=_header_text(item.subject))
        prepared.append(item)
        job = item.match.job
        domain, evidence = _company_evidence(config, job)
        fields = {
            "job_id": job.id, "job_key": job.key, "company": job.company, "title": job.title,
            "url": job.url, "source": job.source,
            "posting_revision": outreach_batches.posting_revision(job),
            "posted_at": job.posted_at.isoformat() if job.posted_at else None,
            "location": job.location, "remote": job.remote, "score": item.match.score,
            "reasons": item.match.reasons, "tags": list(job.tags),
        }
        recipients = []
        for contact in contacts:
            filename = f"{len(records) + 1:03d}-{_file_word(job.company)}-{_file_word(contact.address)}.eml"
            relative = f"emails/{filename}"
            verified = bool(domain and on_domain(contact.address, domain))
            include = verified and attachment is not None
            email = item
            if include and item.body.endswith(REFERRAL):
                email = replace(item, body=item.body[:-len(REFERRAL)] + ATTACHED_REFERRAL)
            message = _unsent_email(email, contact, applicant, now, details, attachment if include else None)
            email_path = folder / relative
            email_path.parent.mkdir(exist_ok=True)
            contents = message.as_bytes(policy=policy.SMTP)
            email_path.write_bytes(contents)
            emails.append(email_path)
            record = {
                **fields, "email": contact.address, "name": contact.name, "confidence": contact.confidence,
                "contact_source": contact.found,
                "contact_source_url": contact.found if contact.found.startswith(("http://", "https://")) else job.url,
                "subject": item.subject, "body": email_text(email, contact), "eml": relative,
                "eml_sha256": hashlib.sha256(contents).hexdigest(), "eml_bytes": len(contents),
                "company_evidence": evidence if verified else "Confirm the company domain before attaching a resume",
                "resume_path": details["path"] if include else "", "resume_sha256": details["sha256"] if include else "",
                "resume_attached": include,
            }
            records.append(record)
            recipients.append({key: record[key] for key in (
                "email", "name", "confidence", "contact_source", "contact_source_url", "eml",
                "company_evidence", "resume_attached",
            )})
        jobs.append({**fields, "subject": item.subject, "body": email_text(item), "recipients": recipients})

    details["attached"] = any(record["resume_attached"] for record in records)
    manifest = {
        "generated_at": now.isoformat(), "workflow": "linkedin-outreach", "drafts_only": True,
        "metadata": metadata or {}, "resume": details,
        "counts": {"jobs": len(jobs), "recipient_drafts": len(records),
                   "unique_recipients": len({record["email"] for record in records}),
                   "jobs_without_contacts": sum(not job["recipients"] for job in jobs)},
        "jobs": jobs, "drafts": records,
    }
    html_path, markdown_path = folder / "index.html", folder / "drafts.md"
    json_path, csv_path = folder / "drafts.json", folder / "contacts.csv"
    export_links = _export_links(records, details, metadata or {})
    page = html_page(prepared, now.date()).replace('<ol class="jobs">', export_links + '\n<ol class="jobs">', 1)
    html_path.write_text(page, encoding="utf-8")
    text = markdown(prepared, now.date())
    text += "\n## Individual unsent emails\n\n"
    text += "\n".join(f'- [{record["email"]}]({record["eml"]}) · {record["company"]} · {_attachment_label(record)}'
                      for record in records)
    text += "\n\nOpen an email draft, review its recipient, text and attachment, then send it yourself.\n"
    markdown_path.write_text(text, encoding="utf-8")
    data = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    json_path.write_bytes(data)
    columns = ["company", "title", "job_id", "url", "source", "posted_at", "score", "email", "name",
               "confidence", "contact_source_url", "subject", "body", "eml", "resume_path", "resume_sha256",
               "resume_attached", "company_evidence"]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows({key: _csv_value(record[key]) for key in columns} for record in records)
    outreach_batches.register(config, folder.name, data)
    return [html_path, markdown_path, json_path, csv_path, *emails]


def _new_outreach_folder(reports: Path, now: datetime) -> Path:
    reports.mkdir(parents=True, exist_ok=True)
    name = f"linkedin-outreach-{now:%Y%m%d-%H%M%S}"
    number = 0
    while True:
        folder = reports / (name if not number else f"{name}-{number}")
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            number += 1


def _resume_export(path: Path | None) -> tuple[dict, bytes | None]:
    if path is None:
        return {"attached": False}, None
    path = Path(path).resolve()
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise HirejutsuError(f"Cannot read the resume attachment {path}: {exc}") from exc
    supported = path.suffix.lower() in (".pdf", ".docx")
    details = {"path": str(path), "name": path.name, "sha256": hashlib.sha256(content).hexdigest(),
               "bytes": len(content), "attached": supported}
    if not supported:
        details["warning"] = "Only PDF and DOCX resumes are attached to email drafts."
    return details, content if supported else None


def _header_text(value: str) -> str:
    return " ".join(value.split())


def _file_word(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-")[:55] or "draft"


def _csv_value(value):
    # Spreadsheet applications otherwise execute values supplied by a job listing as formulas.
    return "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value


def _unsent_email(item: Draft, contact: Contact, applicant: Applicant, now: datetime,
                  resume: dict, attachment: bytes | None) -> EmailMessage:
    message = EmailMessage()
    message["To"] = contact.address
    if EMAIL.fullmatch(applicant.email):
        message["From"] = applicant.email
    message["Subject"] = _header_text(item.subject)
    message["Date"] = format_datetime(now.astimezone())
    message["Message-ID"] = make_msgid(domain="hirejutsu.local")
    message["X-Unsent"] = "1"
    message.set_content(email_text(item, contact))
    if attachment is not None:
        subtype = ("pdf" if resume["name"].lower().endswith(".pdf")
                   else "vnd.openxmlformats-officedocument.wordprocessingml.document")
        message.add_attachment(attachment, maintype="application", subtype=subtype, filename=resume["name"])
    return message


def _attachment_label(record: dict) -> str:
    state = "Resume attached" if record["resume_attached"] else "No resume attached"
    return f"{state}. {record['company_evidence']}."


def _export_links(records: list[dict], resume: dict, metadata: dict) -> str:
    links = "".join(
        f'<li><a href="{escape(record["eml"])}">{escape(record["email"])}</a> · '
        f'{escape(record["company"])}, {escape(record["title"])} · {escape(_attachment_label(record))}</li>'
        for record in records
    )
    warnings = metadata.get("warnings") or []
    if isinstance(warnings, str):
        warnings = [warnings]
    if resume.get("warning"):
        warnings = [*warnings, resume["warning"]]
    warning_html = "".join(f"<p>{escape(str(warning))}</p>" for warning in warnings)
    notes = "".join(f"<p>{escape(str(metadata[key]))}</p>" for key in ("window_note", "coverage_note") if metadata.get(key))
    attachment = (f'Resume attached: {escape(resume["name"])} (only in the marked .eml files). '
                  "Attach it yourself when using a compose link."
                  if resume.get("attached") else "No resume attached.")
    return (f'<section class="find"><h2>Individual email drafts</h2>'
            f'<p>{len(records)} unsent drafts. {attachment} Review each draft, then send it yourself.</p>'
            '<p><a href="contacts.csv">Contact spreadsheet</a> · <a href="drafts.json">Run details</a></p>'
            f'{notes}{warning_html}<ul>{links or "<li>No published email addresses found.</li>"}</ul></section>')


def html_page(drafts: list[Draft], day: date) -> str:
    """The drafts as one HTML file that loads nothing from the internet."""
    page = Template(resources.files("hirejutsu").joinpath("data", "outreach.html").read_text(encoding="utf-8"))
    count = len(drafts)
    return page.substitute(
        title=f"Recruiter emails for {day.isoformat()}",
        heading=f"Recruiter emails for {day:%A}, {day.day} {day:%B %Y}",
        count=f"{count} job to write about" if count == 1 else f"{count} jobs to write about",
        jobs="\n".join(_job_html(number, draft) for number, draft in enumerate(drafts, start=1)),
    )


def _job_html(number: int, draft: Draft) -> str:
    job = draft.match.job
    link = escape(web_link(job.url))
    text = email_text(draft)
    contacts = "".join(_contacts_html(group, draft) for group in contact_groups(draft.contacts))
    command = escape(sent_command(draft))
    searches = " ".join(f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{label}</a>'
                        for label, url in search_links(job.company))
    return f"""<li class="job">
<div class="rank">{draft.number or number}</div>
<div>
<h2><a href="{link}" target="_blank" rel="noopener noreferrer">{escape(job.title)}</a></h2>
<p class="company">{escape(job.company)}</p>
<p class="facts"><span>via {escape(source_label(job.source))}</span><span>id {job.id}</span></p>
<h3>Who to write to</h3>
<ul class="contacts">{contacts or "<li>Nobody found.</li>"}</ul>
{_people_html(draft.people)}<p class="find">Find someone yourself: {searches}</p>
<h3>Draft</h3>
<pre class="draft">Subject: {escape(draft.subject)}

{escape(text)}</pre>
<p class="actions"><a class="open" href="{escape(mailto(draft.to, draft.subject, text))}">Write email</a>
<span class="command"><code>{command}</code><button type="button" data-command="{command}">Copy</button></span></p>
</div>
</li>"""


def _people_html(people: list[Person]) -> str:
    """The recruiters found by search, each linked to their profile. Empty when there are none."""
    if not people:
        return ""
    found = "; ".join(
        f'<a href="{escape(web_link(person.link))}" target="_blank" rel="noopener noreferrer">{escape(person.name)}</a>,'
        f" {escape(person.role)}"
        for person in people
    )
    return f'<p class="find">Recruiters found: {found}</p>\n'


def _contacts_html(group: list[Contact], draft: Draft) -> str:
    """One line of contacts, each address a link that opens the draft written to it."""
    links = ", ".join(
        f'<a href="{escape(mailto(contact.address, draft.subject, email_text(draft, contact)))}">'
        f"{escape(contact.address)}</a>"
        for contact in group
    )
    return (f'<li>{links} <span class="sure">{escape(group[0].confidence)}</span>'
            f' <span class="found">{escape(group[0].found)}</span></li>')
