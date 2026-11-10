"""watch command: a quick check of the company career pages for new matches between daily runs."""

from datetime import datetime

from rich.text import Text

from .. import alerts
from ..notify import alert_line
from ..resume import load_profile
from .fetch import fetch_jobs


def register(sub) -> None:
    parser = sub.add_parser("watch", help="check company career pages for new matching jobs")
    parser.set_defaults(func=watch)


def watch(app, args) -> int:
    now = datetime.now().astimezone()
    profile = load_profile(app.config)
    results = fetch_jobs(app, only=alerts.load_settings(app.config)["sources"])
    # The jobs this fetch saw for the first time get a first_seen after now.
    matches = alerts.pick_alerts(app.store, app.config, profile, now, since=now)
    if not matches:
        new = sum(result.added for result in results)
        app.console.print(f"No new matches in {jobs_text(new)}." if new else "No new jobs.")
        return 0
    for match in matches:
        app.console.print(Text(f"{alert_line(match, now)}\n{match.job.url}"))
    last = len(app.store.picks(now.date()))
    first = last - len(matches) + 1
    numbers = f"#{first}" if first == last else f"#{first} to #{last}"
    app.console.print(f"Added to today's picks as {numbers}.")
    return 0


def jobs_text(count: int) -> str:
    return f"{count} new job" if count == 1 else f"{count} new jobs"
