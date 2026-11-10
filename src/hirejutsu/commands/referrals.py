"""referrals command: who you know at the day's picks, with a referral ask for each. It never sends them."""

from datetime import date, datetime

from rich.style import Style
from rich.table import Table
from rich.text import Text

from .. import referrals
from ..applicant import load_applicant
from ..models import Match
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
    matches = matches[:args.n] if args.n else matches
    network = referrals.load_network(app.config)
    if not network:
        path = app.config.path(referrals.load_settings(app.config)["connections"])
        app.console.print(Text(f"No contacts yet. Save your LinkedIn Connections.csv as {path}, "
                               "see Referrals in the README."))
    leads = find_leads(app, matches, network)
    print_leads(app.console, leads, day)
    show_saved(app, referrals.save_pages(leads, app.config, day), args.open)
    return 0


def find_leads(app, matches: list[Match], network: referrals.Network) -> list[referrals.Lead]:
    """Each pick with a message for everyone you know at its company that you did not ask yet."""
    profile = load_profile(app.config)
    name = load_applicant(app.config).name
    leads = []
    for match in matches:
        done = referrals.asked(app.store, match.job.id)
        lead = referrals.Lead(match, [])
        for person in network.at(match.job.company):
            if person.name.lower() in done:
                lead.asked.append(person.name)
            else:
                lead.asks.append(referrals.Ask(person, referrals.message(match, person, profile.years, name)))
        leads.append(lead)
    if not name and any(lead.asks for lead in leads):
        app.console.print("Your name is missing from the sign off. Run 'hirejutsu applicant --edit' to add it.")
    left_out = sum(len(lead.asked) for lead in leads)
    if left_out:
        app.console.print(f"Left out {left_out} {'person' if left_out == 1 else 'people'} you already asked.")
    return leads


def print_leads(console, leads: list[referrals.Lead], day: date) -> None:
    table = Table("#", "ID", "Job", "Company", "Who you know", title=f"Referrals for {day}")
    for number, lead in enumerate(leads, start=1):
        job = lead.match.job
        known = ", ".join(ask.person.name for ask in lead.asks) or ("asked already" if lead.asked else "nobody")
        table.add_row(str(number), str(job.id), Text(job.title, style=Style(link=job.url)), Text(job.company),
                      Text(known))
    console.print(table)


def record_asked(app, args) -> int:
    name = " ".join(" ".join(args.name).split())
    jobs = named_jobs(app, args)
    for job in jobs:
        app.store.add_note(job.id, referrals.asked_note(name))
        app.console.print(Text(f"Noted that you asked {name} for a referral for job {job.id}: "
                               f"{job.title} at {job.company}"))
    return 0 if jobs else 1
