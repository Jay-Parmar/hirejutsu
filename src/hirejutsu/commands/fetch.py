"""fetch and sources commands."""

from datetime import date, datetime

from rich.table import Table
from rich.text import Text

from ..fetch_notes import fetch_note
from ..pipeline import FetchResult, fetch_all
from ..sources import available, load_sources
from ..sources.boards import Board
from ..store import ACTIVE

FETCH_DEFAULTS = {"workers": 8}


def register(sub) -> None:
    parser = sub.add_parser("fetch", help="download jobs from your sources")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "-s", "--source", action="append", dest="sources", metavar="NAME",
        help="fetch only this source, can be repeated",
    )
    selection.add_argument("--retry-failed", action="store_true", help="retry enabled sources whose last fetch failed")
    parser.set_defaults(func=fetch)

    parser = sub.add_parser("sources", help="list job sources and their last fetch")
    parser.set_defaults(func=list_sources)


def fetch_jobs(app, names: list[str] | None = None, only: list[str] | None = None,
               *, defer: set[str] | None = None) -> list[FetchResult]:
    """Fetch the named sources, or else the enabled ones. With only, just those of them named in it."""
    found = load_sources(app.config, app.client, names)
    if only is not None:
        found = [source for source in found if source.name in only]
    waiting = []
    if defer:
        waiting = [FetchResult(source.name, error="Waiting to retry.") for source in found if source.name in defer]
        found = [source for source in found if source.name not in defer]
        if not found:
            return waiting
    settings = app.config.section("fetch", FETCH_DEFAULTS)
    with app.console.status(f"Fetching from {len(found)} sources..."):
        return fetch_all(found, app.store, workers=settings["workers"]) + waiting


def print_results(console, results: list[FetchResult]) -> None:
    table = Table("Source", "Found", "New", "Seconds", "Note")
    for result in sorted(results, key=lambda r: r.source):
        table.add_row(result.source, str(result.found), str(result.added), f"{result.seconds:.1f}",
                      Text(result.error or result.warning))
    console.print(table)
    print_closed(console, results)


def print_closed(console, results: list[FetchResult]) -> None:
    """Name the jobs you are going for whose posting was taken down in this fetch."""
    today = datetime.now().astimezone().date()
    for result in sorted(results, key=lambda r: r.source):
        for job in result.closed:
            if job.status in ACTIVE:
                since = f" {days_ago(job.status_at, today)}" if job.status_at else ""
                console.print(Text(f"Taken down: {job.title} at {job.company} ({job.status}{since})"))


def days_ago(when: datetime, today: date) -> str:
    days = (today - when.astimezone().date()).days
    if days <= 0:
        return "today"
    return "yesterday" if days == 1 else f"{days} days ago"


def fetch(app, args) -> int:
    only = app.store.failed_sources() if args.retry_failed else None
    results = fetch_jobs(app, args.sources, only=only)
    if not results:
        if args.retry_failed:
            app.console.print("No failed sources to retry.")
            return 0
        app.console.print("No sources are enabled. See 'hirejutsu sources'.")
        return 1
    print_results(app.console, results)
    return 1 if all(result.error for result in results) else 0


def list_sources(app, args) -> int:
    last = {row["source"]: row for row in app.store.last_fetches()}
    table = Table("Source", "Enabled", "Last fetch", "Outcome", "Found", "New", "Note")
    for name, cls in available().items():
        enabled = cls(app.config, app.client).settings["enabled"]
        row = last.get(name)
        if row:
            note = fetch_note(row["error"], board=cls.label if issubclass(cls, Board) else "")
            table.add_row(name, "yes" if enabled else "no", row["started_at"][:16].replace("T", " "),
                          row["outcome"], str(row["found"]), str(row["added"]), Text(note))
        else:
            table.add_row(name, "yes" if enabled else "no", "never", "", "", "", "")
    app.console.print(table)
    return 0
