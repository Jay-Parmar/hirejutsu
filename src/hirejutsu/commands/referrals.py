"""referrals command: who you know at the day's picks, with a referral ask for each. It never sends them."""

from datetime import date, datetime

from rich.style import Style
from rich.table import Table
from rich.text import Text

from .. import alumni, referrals
from ..applicant import Applicant, load_applicant
from ..models import Match
from ..outreach import can_contact, search_key
from ..resume import load_profile
from .report import show_saved
from .track import add_ids, named_jobs


def register(sub) -> None:
    parser = sub.add_parser("referrals", help="see who you know at the day's picks and draft referral asks")
    parser.add_argument("--day", type=date.fromisoformat, help="another day (YYYY-MM-DD), default today")
    parser.add_argument("-n", type=int, metavar="LIMIT", help="show at most this many picks")
    parser.add_argument("--open", action="store_true", help="open the HTML page in your browser")
    parser.set_defaults(func=draft_asks)
    actions = parser.add_subparsers(dest="action", metavar="action")

    action = actions.add_parser("asked", help="note that you asked someone for a referral for a job")
    add_ids(action, nargs=1)
    action.add_argument("name", nargs="+", metavar="NAME", help="who you asked, quotes are optional")
    action.set_defaults(func=record_asked)


def draft_asks(app, args) -> int:
    day = args.day or datetime.now().astimezone().date()
    matches = app.store.picks(day)
    if not matches:
        app.console.print(f"No picks for {day}. Run 'hirejutsu run' first.")
        return 1
    settings = referrals.load_settings(app.config)
    leads = referrals.picks_for_asks(app.store, matches, args.n)
    active = [lead.match for lead in leads if can_contact(lead.match.job)]
    if not active:
        app.console.print("No open picks to ask about.")
        if not leads:
            return 0
    else:
        network = referrals.load_network(app.config)
        if not network:
            app.console.print(Text(f"No contacts yet. Save your LinkedIn Connections.csv as "
                                   f"{app.config.path(settings['connections'])}, see Referrals in the README."))
        applicant = load_applicant(app.config)
        found = search_alumni(app, active, settings, applicant)
        referrals.draft_asks(app.store, leads, network, found, load_profile(app.config).years, applicant.name)
        if not applicant.name and any(lead.asks for lead in leads):
            app.console.print("Your name is missing from the sign off. Run 'hirejutsu applicant --edit' to add it.")
    left_out = sum(len(lead.asked) for lead in leads)
    if left_out:
        app.console.print(f"Left out {left_out} {'person' if left_out == 1 else 'people'} you already asked.")
    print_leads(app.console, leads, day)
    show_saved(app, referrals.save_pages(leads, app.config, day), args.open)
    return 0


def search_alumni(app, matches: list[Match], settings: dict, applicant: Applicant) -> dict:
    """People from your schools and past jobs at the companies of the picks, when the search is on."""
    if not settings["search"]:
        return {}
    key = search_key(settings)
    if not key:
        app.console.print(f"referrals.search is {settings['search']}, but {settings['search_key_env']} is not set, "
                          "so there is no search for alumni.")
        return {}
    shared = alumni.backgrounds(applicant)
    if not shared:
        app.console.print("Add your schools and past jobs to applicant.yaml for the alumni search.")
        return {}
    companies = [match.job.company for match in matches]
    with app.console.status(f"Looking for alumni at up to {settings['max_searches']} companies..."):
        return alumni.search(app.client, key, companies, shared, settings["max_searches"])


def print_leads(console, leads: list[referrals.Lead], day: date) -> None:
    table = Table("#", "ID", "Job", "Company", "Who to ask", title=f"Referrals for {day}")
    for number, lead in enumerate(leads, start=1):
        job = lead.match.job
        people = ", ".join(ask.person.name for ask in lead.asks) or ("asked already" if lead.asked else "nobody")
        if job.closed_at is not None:
            people = "closed"
        table.add_row(str(lead.number or number), str(job.id), Text(job.title, style=Style(link=job.url)),
                      Text(job.company), Text(people))
    console.print(table)


def record_asked(app, args) -> int:
    name = " ".join(" ".join(args.name).split())
    jobs = named_jobs(app, args)
    for job in jobs:
        app.store.add_note(job.id, referrals.asked_note(name))
        app.console.print(Text(f"Noted that you asked {name} for a referral for job {job.id}: "
                               f"{job.title} at {job.company}"))
    return 0 if jobs else 1
