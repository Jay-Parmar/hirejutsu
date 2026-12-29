"""watch command: a quick check of the company career pages for new matches between daily runs."""

from datetime import datetime

from rich.text import Text

from .. import alerts
from ..daily import first_number
from ..notify import alert_line, alert_message, send_all
from ..report import report_settings, save_reports
from ..resume import load_profile
from .fetch import fetch_jobs, print_closed, print_results
from .notify import print_sent
from .report import show_saved, todays_part


def register(sub) -> None:
    parser = sub.add_parser("watch", help="check company career pages for new matching jobs")
    parser.add_argument("--log", action="store_true", help="write all output to logs/run-YYYY-MM-DD.log instead")
    parser.set_defaults(func=watch)


def watch(app, args) -> int:
    now = datetime.now().astimezone()
    profile = load_profile(app.config)
    formats = report_settings(app.config)["formats"]
    results = fetch_jobs(app, only=alerts.load_settings(app.config)["sources"])
    if not results:
        app.console.print("Nothing to watch: none of the sources in alerts.sources is on. See 'hirejutsu sources'.")
        return 1
    if all(result.error for result in results):
        print_results(app.console, results)
        return 1
    print_closed(app.console, results)
    # The jobs this fetch saw for the first time get a first_seen after now.
    matches = alerts.pick_alerts(app.store, app.config, profile, now, since=now)
    if not matches:
        new = sum(result.added for result in results)
        app.console.print(f"No new matches in {jobs_text(new)}." if new else "No new jobs.")
        return 0
    for match in matches:
        app.console.print(Text(f"{alert_line(match, now)}\n{match.job.url}"))
    day = app.store.picks(now.date())
    first = first_number(day, matches)
    numbers = f"#{first}" if len(matches) == 1 else f"#{first} to #{first + len(matches) - 1}"
    app.console.print(f"Added to today's picks as {numbers}.")
    show_saved(app, save_reports(day, app.config, now.date(), formats, todays_part(app, now.date())), False)
    print_sent(app.console, send_all(app.config, app.client, alert_message(matches, now)))
    return 0


def jobs_text(count: int) -> str:
    return f"{count} new job" if count == 1 else f"{count} new jobs"
