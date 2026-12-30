"""followups command: the day's to-do list, with a draft for each follow-up due. It never sends them."""

from datetime import datetime

from rich.text import Text

from .. import followups, referrals
from ..applicant import load_applicant
from ..errors import HirejutsuError
from .report import show_saved
from .track import add_ids, named_jobs, print_section


def register(sub) -> None:
    parser = sub.add_parser("followups", aliases=["todo"],
                            help="show the day's to-do list and draft the follow-ups due")
    parser.add_argument("--open", action="store_true", help="open the HTML page in your browser")
    parser.set_defaults(func=show_todo)
    actions = parser.add_subparsers(dest="action", metavar="action")

    listing = actions.add_parser("list", help="show steps for one job, including those waiting for a reply")
    add_ids(listing, nargs=1)
    listing.set_defaults(func=list_steps)

    for name, summary in (("done", "record a follow-up you sent"), ("reply", "record a reply you received"),
                          ("snooze", "move one reminder to a later date")):
        action = actions.add_parser(name, help=summary)
        add_ids(action, nargs="+" if name == "done" else 1)
        action.add_argument("--step", required=name != "done", help="step ID from hj followups list ID")
        if name == "snooze":
            action.add_argument("--until", required=True, metavar="YYYY-MM-DD", help="local date to remind you")
        action.set_defaults(func=record_action)


def show_todo(app, args) -> int:
    now = datetime.now().astimezone()
    todo = build_todo(app, now)
    name = load_applicant(app.config).name
    followups.draft(todo, name, followups.found_addresses(app.config.reports_dir))
    if not name and any(item.text for due in todo.due for item in due.steps):
        app.console.print("Your name is missing from the sign off. Run 'hirejutsu applicant --edit' to add it.")
    print_todo(app.console, todo)
    show_saved(app, followups.save_pages(todo, app.config, now.date()), args.open)
    return 0


def build_todo(app, now: datetime, strict: bool = True) -> followups.Todo:
    """The to-do list for the day of now. With strict off, a mistake in people.yaml is only logged."""
    settings = app.config.section("followups", followups.FOLLOWUPS_DEFAULTS)
    network = referrals.load_network(app.config, strict)
    return followups.make_todo(app.store, app.store.picks(now.date()), network, settings, now)


def today_part(app, now: datetime) -> list[str]:
    """The short to-do lines that start the daily report and message."""
    return followups.today_lines(build_todo(app, now, strict=False))


def print_todo(console, todo: followups.Todo) -> None:
    """The to-do list in short: a heading for each part and a line for each thing in it."""
    if not todo:
        console.print("Nothing to do today.")
    print_section(console, "Apply", [f"#{number} {match.job.title} at {match.job.company}  {match.job.url}"
                                     for number, match in todo.picks])
    print_section(console, "Ask for a referral", [f"{person.name} for {match.job.title} at {match.job.company} "
                                                  f"(id {match.job.id})" for match, person in todo.asks])
    print_section(console, "Follow up", [
        f"{due.job.title} at {due.job.company} (id {due.job.id}): {followups.what_you_did(item)}.  --step {item.key}"
        for due in todo.due for item in due.followups
    ])
    print_section(console, "No reply", [f"{job.title} at {job.company} (id {job.id})" for job in todo.quiet])


def list_steps(app, args) -> int:
    jobs = named_jobs(app, args)
    if not jobs:
        return 1
    settings = app.config.section("followups", followups.FOLLOWUPS_DEFAULTS)
    items = followups.for_job(app.store, jobs[0].id, settings)
    if not items:
        app.console.print("No open follow-ups.")
    for item in items:
        due = followups.due_date(item, settings["after_days"])
        if item.quiet:
            state = "No reply recorded"
        elif item.done:
            state = "Waiting for reply"
        else:
            state = f"Snoozed to {due}" if item.until else f"Due {due}"
        app.console.print(Text(f"--step {item.key}  {followups.what_you_did(item)}. {state}"))
    return 0


def record_action(app, args) -> int:
    if args.step is not None and len(args.ids) != 1:
        raise HirejutsuError("Choose one job when using --step.")
    jobs = named_jobs(app, args)
    settings = app.config.section("followups", followups.FOLLOWUPS_DEFAULTS)
    now = datetime.now().astimezone()
    for job in jobs:
        note = followups.record_action(app.store, job.id, settings, args.action, args.step, now,
                                       getattr(args, "until", ""))
        if note == followups.FOLLOWED_UP:
            note = "Noted that you followed up"
        app.console.print(Text(f"{note} on job {job.id}: {job.title} at {job.company}"))
    return 0 if len(jobs) == len(args.ids) else 1
