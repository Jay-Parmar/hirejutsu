"""People: who you know at the day's picks, with a message asking each to refer you."""

from dataclasses import asdict
from datetime import date, datetime

from ... import alumni, referrals
from ...app import App
from ...applicant import Applicant, load_applicant
from ...commands.referrals import people_at
from ...config import Config
from ...errors import HirejutsuError
from ...followups import count
from ...models import Match
from ...outreach import search_key
from ...report import source_label, web_link
from ...resume import load_profile
from .. import searches
from ..routes import ApiError, Request, route
from ..tasks import Task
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
    searched, found = load_alumni(app.config, now.date())
    leads = [lead(app, number, match, network, found, years, applicant.name)
             for number, match in enumerate(picks, start=1)]
    return {
        "date": f"{now:%A}, {now.day} {now:%B}",
        "count": referrals.people_to_ask(sum(len(item["asks"]) for item in leads)),
        "connections": connections(app.config, settings),
        "search": alumni_search(settings, applicant),
        "searched": searched,
        "unsigned": not applicant.name and any(item["asks"] for item in leads),
        "picks": leads,
    }


def lead(app, number: int, match: Match, network: referrals.Network, found: dict, years: float | None,
         name: str) -> dict:
    """A pick with a message to each person you know or the search found there, and the names of those you asked."""
    job = match.job
    done = referrals.asked(app.store, job.id)
    people = people_at(job.company, network, found)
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


@route("POST", "/api/referrals/search")
def search_alumni(request: Request) -> dict:
    """Start the search for people at the day's picks who went to your school or worked where you did."""
    return {"task": request.server.tasks.start("Search for alumni", search).view()}


def search(app: App, task: Task) -> dict:
    """The alumni search of hirejutsu referrals, with what it found kept for the day."""
    now = datetime.now().astimezone()
    settings = referrals.load_settings(app.config)
    applicant = load_applicant(app.config)
    ready = alumni_search(settings, applicant)
    if not ready["ready"]:
        raise HirejutsuError(ready["note"] or "The alumni search is off. Turn it on in Settings.")
    companies = [match.job.company for match in app.store.picks(now.date())]
    if not companies:
        return {"summary": "No picks to search."}
    task.say(f"Looking for alumni at up to {count(settings['max_searches'], 'company', 'companies')}")
    found = alumni.search(app.client, search_key(settings), companies, alumni.backgrounds(applicant),
                          settings["max_searches"])
    searches.save(app.config, "alumni", now, {key: [asdict(person) for person in people]
                                             for key, people in found.items()})
    people = sum(len(each) for each in found.values())
    return {"summary": f"Found {count(people, 'person', 'people')} at the "
                       f"{count(len(found), 'company', 'companies')} searched."}


def load_alumni(config: Config, day: date) -> tuple[str, dict[str, list[referrals.Referrer]]]:
    """When the alumni search last ran on the day, and the people it found at each company, by company_key."""
    searched, found = searches.load(config, "alumni", day)
    try:
        return searched, {key: [referrals.Referrer(**person) for person in people] for key, people in found.items()}
    except (TypeError, AttributeError):
        return "", {}
