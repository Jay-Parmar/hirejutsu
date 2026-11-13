"""People: who to write to at the day's picks, with an email drafted to each."""

import re
from datetime import datetime

from ... import outreach
from ...applicant import EMAIL, Applicant, load_applicant
from ...contacts import post_contacts, search_links
from ...models import Match, Profile
from ...report import source_label, web_link
from ...resume import load_profile
from ...store import Store
from ..routes import ApiError, Request, route
from .jobs import find


@route("GET", "/api/outreach")
def recruiter_emails(request: Request) -> dict:
    """The day's picks worth an email, with who to write to and the email, as outreach drafts them."""
    app = request.app
    now = datetime.now().astimezone()
    settings = outreach.load_settings(app.config)
    picks = list(enumerate(app.store.picks(now.date()), start=1))
    kept = [(number, match) for number, match in picks if match.job.source in settings["sources"]]
    sent = {number: emailed_to(app.store, match.job.id) for number, match in kept}
    fresh = [(number, match) for number, match in kept if not sent[number]]
    applicant = load_applicant(app.config)
    profile = load_profile(app.config) if fresh else None
    return {
        "date": f"{now:%A}, {now.day} {now:%B}",
        "left_out": left_out(len(picks) - len(kept), len(picks)),
        "drafts": [draft(number, match, profile, applicant, settings) for number, match in fresh],
        "emailed": [{**facts(number, match), "to": sent[number]} for number, match in kept if sent[number]],
        "unsigned": not applicant.name and bool(fresh),
    }


def draft(number: int, match: Match, profile: Profile, applicant: Applicant, settings: dict) -> dict:
    """A pick with who to write to there, surest first, and the email to send."""
    job = match.job
    written = outreach.draft(match, post_contacts(job), [], profile, applicant, settings)
    groups = outreach.contact_groups(written.contacts)
    return {
        **facts(number, match),
        "contacts": [{"addresses": [contact.address for contact in group], "sure": group[0].confidence,
                      "found": group[0].found} for group in groups],
        "people": [{"name": person.name, "role": person.role, "link": web_link(person.link)}
                   for person in written.people],
        "searches": [{"label": label, "url": url} for label, url in search_links(job.company)],
        "to": written.to,
        "subject": written.subject,
        "text": outreach.email_text(written),
    }


def facts(number: int, match: Match) -> dict:
    job = match.job
    return {"number": number, "id": job.id, "title": job.title, "company": job.company, "url": web_link(job.url),
            "source": source_label(job.source)}


def emailed_to(store: Store, job_id: int) -> str:
    """The addresses you last noted writing to about the job, or "" when you wrote to nobody."""
    sent = [note[len(outreach.EMAILED):] for _, _, note in store.history(job_id) if note.startswith(outreach.EMAILED)]
    return sent[-1] if sent else ""


@route("POST", "/api/outreach/<int:id>/sent")
def note_sent(request: Request) -> dict:
    """Note that you emailed about a job, as outreach sent does. addresses are the ones you wrote to."""
    job = find(request)
    addresses = re.findall(r"[^\s,;]+", request.text("addresses"))
    if not addresses:
        raise ApiError("Say who you wrote to")
    wrong = [address for address in addresses if not EMAIL.fullmatch(address)]
    if wrong:
        raise ApiError(f"{wrong[0]} is not an email address")
    request.app.store.add_note(job.id, outreach.sent_note(addresses))
    return {"id": job.id, "to": ", ".join(addresses)}


def left_out(boards: int, picks: int) -> str:
    """What outreach says about the picks from job boards, which get no email."""
    if not boards:
        return ""
    return (f"Left out {boards} of {picks} picks because they come from job boards. Add their sources to "
            "outreach.sources to write about them too.")
