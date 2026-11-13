"""People: who you know at the day's picks, with a message asking each to refer you."""

from datetime import datetime

from ... import alumni, referrals
from ...applicant import Applicant, load_applicant
from ...commands.referrals import people_at
from ...config import Config
from ...models import Match
from ...outreach import search_key
from ...report import source_label, web_link
from ...resume import load_profile
from ..routes import ApiError, Request, route
from .jobs import find


@route("GET", "/api/referrals")
def referral_asks(request: Request) -> dict:
    """Each of the day's picks with the people you know there, and a message to each, as referrals drafts them."""
    app = request.app
    now = datetime.now().astimezone()
    settings = referrals.load_settings(app.config)
    network = referrals.load_network(app.config)
    applicant = load_applicant(app.config)
    picks = app.store.picks(now.date())
    years = load_profile(app.config).years if picks else None
    leads = [lead(app, number, match, network, years, applicant.name) for number, match in enumerate(picks, start=1)]
    return {
        "date": f"{now:%A}, {now.day} {now:%B}",
        "count": referrals.people_to_ask(sum(len(item["asks"]) for item in leads)),
        "connections": connections(app.config, settings),
        "search": alumni_search(settings, applicant),
        "unsigned": not applicant.name and any(item["asks"] for item in leads),
        "picks": leads,
    }


def lead(app, number: int, match: Match, network: referrals.Network, years: float | None, name: str) -> dict:
    """A pick with a message for everyone you know there that you did not ask yet, and those you asked."""
    job = match.job
    done = referrals.asked(app.store, job.id)
    people = people_at(job.company, network, {})
    return {
        "number": number,
        "id": job.id,
        "title": job.title,
        "company": job.company,
        "url": web_link(job.url),
        "source": source_label(job.source),
        "asks": [ask(match, person, years, name) for person in people if person.name.lower() not in done],
        "asked": [person.name for person in people if person.name.lower() in done],
    }


def ask(match: Match, person: referrals.Referrer, years: float | None, name: str) -> dict:
    """Someone to ask for a referral, how you know them and the message to send."""
    return {
        "name": person.name,
        "position": person.position,
        "how": person.how,
        "link": "" if web_link(person.link) == "#" else person.link,
        "email": person.email,
        "subject": referrals.subject(match.job),
        "text": referrals.message(match, person, years, name),
    }


@route("POST", "/api/referrals/<int:id>/asked")
def note_asked(request: Request) -> dict:
    """Note that you asked someone for a referral for a job, as referrals asked does."""
    job = find(request)
    name = " ".join(request.text("name").split())
    if not name:
        raise ApiError("Say who you asked")
    request.app.store.add_note(job.id, referrals.asked_note(name))
    return {"id": job.id, "name": name}


def connections(config: Config, settings: dict) -> dict:
    """How many LinkedIn connections you have, or where to get them when there are none."""
    path = config.path(settings["connections"])
    found = referrals.read_connections(path)
    how = "" if found else (
        "On LinkedIn open Settings > Data privacy > Get a copy of your data and ask for Connections. When the email "
        f"comes, download the archive and copy {path.name} from it to {path}."
    )
    return {"count": len(found), "how": how}


def alumni_search(settings: dict, applicant: Applicant) -> dict:
    """Whether the search for people from your schools and past jobs can run, and if not, why."""
    if not settings["search"]:
        return {"ready": False, "note": ""}
    if not search_key(settings):
        return {"ready": False, "note": f"referrals.search is {settings['search']}, but {settings['search_key_env']} "
                                        "is not set, so there is no search for alumni."}
    if not alumni.backgrounds(applicant):
        return {"ready": False, "note": "Add your schools and past jobs in Your details for the alumni search."}
    return {"ready": True, "note": f"Looks for people who went to your school or worked where you did, at up to "
                                   f"{settings['max_searches']} of the companies. Each takes a Tavily search."}
