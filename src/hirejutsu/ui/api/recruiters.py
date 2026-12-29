"""People: who to write to at the day's picks, with an email drafted to each."""

import re
from dataclasses import asdict
from datetime import date, datetime

from ... import ai, outreach
from ...app import App
from ...applicant import EMAIL, Applicant, load_applicant
from ...config import Config
from ...contacts import Contact, Finder, Person, post_contacts, search_links
from ...followups import count
from ...models import Match, Profile
from ...report import source_label, web_link
from ...resume import load_profile
from ...store import Store
from .. import searches
from ..routes import ApiError, Request, route
from ..tasks import Task
from .jobs import find


@route("GET", "/api/outreach")
def recruiter_emails(request: Request) -> dict:
    """The day's picks worth an email, with who to write to and the email, as outreach drafts them."""
    app = request.app
    now = datetime.now().astimezone()
    settings = outreach.load_settings(app.config)
    picks = app.store.picks(now.date())
    kept = [(number, match) for number, match in enumerate(picks, start=1) if match.job.source in settings["sources"]]
    sent = {number: emailed_to(app.store, match.job.id) for number, match in kept}
    fresh = [(number, match) for number, match in kept if outreach.can_contact(match.job) and not sent[number]]
    applicant = load_applicant(app.config)
    profile = load_profile(app.config) if fresh else None
    looked, found = load_found(app.config, now.date())
    return {
        "date": f"{now:%A}, {now.day} {now:%B}",
        "count": emails_to_write(len(fresh)),
        "finding": finding(settings),
        "problem": search_problem(settings),
        "looked": looked,
        "left_out": outreach.left_out(picks, settings),
        "drafts": [draft(app, number, match, found.get(match.job.id), profile, applicant, settings)
                   for number, match in fresh],
        "emailed": [{**facts(number, match), "to": sent[number]} for number, match in kept if sent[number]],
        "unsigned": not applicant.name and bool(fresh),
    }


def draft(app: App, number: int, match: Match, found: dict | None, profile: Profile, applicant: Applicant,
          settings: dict) -> dict:
    """A pick with who to write to there, surest first, and the email to send."""
    job = match.job
    # Until the app looks for more, found is None and only the addresses in the job post are known.
    contacts, people = (found["contacts"], found["people"]) if found else (post_contacts(job), [])
    written = outreach.draft(match, contacts, people, profile, applicant, settings)
    if settings["ai"]:
        model = ai.load_settings(app.config)
        key = ai.email_key(job, profile, written.body, model)
        if model["cache_replies"]:
            written.body = app.store.ai_reply(job.id, "email", key) or written.body
        elif found and found["input_hash"] == key and found["body"]:
            written.body = found["body"]
    groups = outreach.contact_groups(written.contacts)
    return {
        **facts(number, match),
        "looked": found is not None,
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
            "source": source_label(job.source), "closed": job.closed_at is not None}


def emailed_to(store: Store, job_id: int) -> str:
    """The addresses you last noted writing to about the job, or "" when you wrote to nobody."""
    sent = [note[len(outreach.EMAILED):] for _, _, note in store.history(job_id) if note.startswith(outreach.EMAILED)]
    return sent[-1] if sent else ""


def emails_to_write(number: int) -> str:
    return f"{count(number, 'email')} to write" if number else "No emails to write"


def finding(settings: dict) -> str:
    """What looking for who to write to does with the outreach settings."""
    what = "Reads the site of each company for hiring addresses like careers@"
    if outreach.search_key(settings):
        what += " and searches for its recruiters with Tavily"
    return what + (", and the AI rewrites each email." if settings["ai"] else ".")


def search_problem(settings: dict) -> str:
    if settings["search"] and not outreach.search_key(settings):
        return (f"outreach.search is {settings['search']}, but {settings['search_key_env']} is not set, so there is "
                "no search for recruiters.")
    return ""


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


@route("POST", "/api/outreach/find")
def find_recruiters(request: Request) -> dict:
    """Start looking for who to write to at the day's picks, as hirejutsu outreach does."""
    return {"task": request.server.tasks.start("Find recruiters", look).view()}


def look(app: App, task: Task) -> dict:
    """hirejutsu outreach, with a line for each company: its site read, its recruiters searched, the drafts saved."""
    now = datetime.now().astimezone()
    settings = outreach.load_settings(app.config)
    picks = app.store.picks(now.date())
    matches = [match for match in outreach.picks_to_write(picks, settings)
               if not outreach.emailed(app.store, match.job.id)]
    if not matches:
        return {"summary": "No picks to write about."}
    profile = load_profile(app.config)
    applicant = load_applicant(app.config)
    finder = Finder(app.client, outreach.search_key(settings))
    drafts = []
    for number, match in enumerate(matches, start=1):
        task.say(f"Looking at {match.job.company}, {number} of {len(matches)}")
        contacts = finder.contacts(match.job)
        drafts.append(outreach.draft(match, contacts, finder.recruiters(match.job.company), profile, applicant,
                                     settings))
    rewritten = rewrite(app, task, drafts, profile) if settings["ai"] else {}
    task.say("Saving the drafts")
    files = outreach.save_drafts(drafts, app.config, now.date(), picks)
    save_found(app.config, now, drafts, rewritten)
    found = sum(1 for draft in drafts if draft.contacts)
    return {"summary": f"Found who to write to for {found} of {count(len(drafts), 'pick')}.",
            "files": [str(path) for path in files]}


def rewrite(app: App, task: Task, drafts: list[outreach.Draft], profile: Profile) -> dict[int, str]:
    """Keep the day's draft in the report only when the reply cache is off."""
    settings = ai.load_settings(app.config)
    client = ai.make_client(settings)
    task.say("Asking the AI to rewrite the drafts")
    written = {}
    for draft in drafts:
        job, original = draft.match.job, draft.body
        try:
            draft.body = ai.rewrite_email(job, profile, original, settings, client, store=app.store)
        except Exception as exc:  # The drafts from the template are good enough to send.
            task.say(f"The AI could not rewrite the drafts, so they stay as written: {exc}")
            break
        if not settings["cache_replies"] and draft.body != original:
            written[job.id] = ai.email_key(job, profile, original, settings)
    return written


def save_found(config: Config, at: datetime, drafts: list[outreach.Draft], rewritten: dict[int, str]) -> None:
    """Keep who was found to write to about each pick, and the emails the AI wrote, by job id."""
    searches.save(config, "outreach", at, {
        str(draft.match.job.id): {
            "contacts": [asdict(contact) for contact in draft.contacts],
            "people": [asdict(person) for person in draft.people],
            "body": draft.body if draft.match.job.id in rewritten else "",
            "input_hash": rewritten.get(draft.match.job.id),
        }
        for draft in drafts
    })


def load_found(config: Config, day: date) -> tuple[str, dict[int, dict]]:
    """When the app last looked for who to write to on the day, and what it found for each job id."""
    looked, found = searches.load(config, "outreach", day)
    try:
        return looked, {
            int(job_id): {"contacts": [Contact(**contact) for contact in item["contacts"]],
                          "people": [Person(**person) for person in item["people"]],
                          "body": item["body"], "input_hash": item.get("input_hash")}
            for job_id, item in found.items()
        }
    except (ValueError, KeyError, TypeError, AttributeError):
        return "", {}
