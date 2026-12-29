"""run, today and top commands."""

from datetime import date, datetime

from rich.text import Text

from ..daily import candidates, first_number, pick_today, ranking_settings
from ..direct import add_companies
from ..pipeline import fetch_problem
from ..ranking import rank
from ..report import print_picks, report_settings, source_label, write_reports
from ..resume import load_profile
from .fetch import fetch_jobs, print_results
from .followups import today_part
from .notify import send_picks
from .report import show_saved


def register(sub) -> None:
    parser = sub.add_parser("run", help="fetch jobs and pick today's best matches")
    parser.add_argument("--no-fetch", action="store_true", help="rank the jobs already saved")
    parser.add_argument("--open", action="store_true", help="open the HTML report in your browser")
    parser.add_argument("--no-notify", action="store_true", help="do not send the picks to your notify channels")
    parser.add_argument("--log", action="store_true", help="write all output to logs/run-YYYY-MM-DD.log instead")
    parser.set_defaults(func=run)

    parser = sub.add_parser("today", help="show the jobs picked today")
    parser.add_argument("--day", type=date.fromisoformat, help="show another day (YYYY-MM-DD)")
    parser.set_defaults(func=today)

    parser = sub.add_parser("top", help="rank saved jobs without recording picks")
    parser.add_argument("-n", type=int, default=20, help="how many to show (default 20)")
    parser.set_defaults(func=top)


def run(app, args) -> int:
    now = datetime.now().astimezone()
    profile = load_profile(app.config)
    reports = report_settings(app.config)
    if not args.no_fetch:
        results = fetch_jobs(app)
        print_results(app.console, results)
        if problem := fetch_problem(results):
            reason = "No sources are enabled." if problem == "no_sources" else "No source could be fetched."
            app.console.print(f"{reason} Run 'hirejutsu run --no-fetch' to pick from saved jobs.")
            return 1
    added = pick_today(app.store, app.config, profile, now)
    matches = app.store.picks(now.date())
    if not matches:
        app.console.print("No matching jobs today. Add sources or skills and try again.")
        return 0
    kept = len(matches) - len(added)
    if kept:
        app.console.print(f"Kept {kept} {'pick' if kept == 1 else 'picks'} from earlier today, added {len(added)}.")
    print_picks(app.console, matches, title=f"Picks for {now.date()}")
    for company, job in add_companies(app.config, added):
        app.console.print(Text(f"Added {company.name} ({company.key}) from a pick on {source_label(job.source)}."))
    todo = today_part(app, now)
    files = write_reports(matches, app.config, now.date(), todo)
    show_saved(app, files, args.open or reports["open"])
    if added and not args.no_notify:
        send_picks(app, added, now.date(), files, first=first_number(matches, added), todo=todo)
    return 0


def today(app, args) -> int:
    day = args.day or datetime.now().astimezone().date()
    matches = app.store.picks(day)
    if not matches:
        app.console.print(f"No picks for {day}. Run 'hirejutsu run' first.")
        return 1
    print_picks(app.console, matches, title=f"Picks for {day}")
    return 0


def top(app, args) -> int:
    profile = load_profile(app.config)
    now = datetime.now().astimezone()
    matches = rank(candidates(app.store, now), profile, {**ranking_settings(app.config), "top": args.n}, now)
    print_picks(app.console, matches)
    return 0
