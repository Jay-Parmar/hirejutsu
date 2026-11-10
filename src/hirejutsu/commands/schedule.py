"""schedule command: run hirejutsu every morning by itself, and the watch every few hours."""

import argparse
from datetime import datetime, time

from rich.text import Text

from .. import runlog, schedule
from ..errors import HirejutsuError


def clock(value: str) -> time:
    """Parse a 24 hour HH:MM time for --time, --from and --to."""
    try:
        return datetime.strptime(value, "%H:%M").time()
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{value}' is not a time, use HH:MM like 07:30") from None


def hours(value: str) -> int:
    """Parse a whole number of hours from 1 to 24 for --every."""
    if not value.isdigit() or not 1 <= int(value) <= 24:
        raise argparse.ArgumentTypeError(f"'{value}' is not a number of hours from 1 to 24")
    return int(value)


def register(sub) -> None:
    parser = sub.add_parser("schedule", help="run hirejutsu every morning by itself")
    actions = parser.add_subparsers(dest="action", metavar="action", required=True)
    for name, func, help_text in (
        ("install", install, "run every morning from now on"),
        ("show", show, "print what install would register, without registering it"),
    ):
        action = actions.add_parser(name, help=help_text)
        action.add_argument("--time", type=clock, default="09:00", metavar="HH:MM", help="when to run (default 09:00)")
        action.add_argument("--weekdays", action="store_true", help="run Monday to Friday only")
        action.add_argument("--wake", action="store_true", help="wake the PC from sleep to run (Windows only)")
        action.set_defaults(func=func)
    action = actions.add_parser("watch", help="check for new matching jobs every few hours from now on")
    action.add_argument("--every", type=hours, default=3, metavar="HOURS", help="hours between checks (default 3)")
    action.add_argument("--from", dest="start", type=clock, default="08:00", metavar="HH:MM",
                        help="first check of the day (default 08:00)")
    action.add_argument("--to", dest="end", type=clock, default="21:00", metavar="HH:MM",
                        help="no checks after this time (default 21:00)")
    action.add_argument("--show", action="store_true", help="print what would be registered, without registering it")
    action.set_defaults(func=watch)
    actions.add_parser("status", help="show the next and last run").set_defaults(func=status)
    action = actions.add_parser("remove", help="stop running by itself, the watch too")
    action.add_argument("--watch", action="store_true", help="remove only the watch")
    action.set_defaults(func=remove)


def install(app, args) -> int:
    schedule.install(app.home, args.time, args.weekdays, args.wake)
    days = "weekday" if args.weekdays else "day"
    app.console.print(f"hirejutsu will run every {days} at {args.time:%H:%M}. See 'hirejutsu schedule status'.")
    return 0


def show(app, args) -> int:
    app.console.print(schedule.preview(app.home, args.time, args.weekdays, args.wake), markup=False, highlight=False)
    return 0


def watch(app, args) -> int:
    if args.end < args.start:
        raise HirejutsuError("--to has to be later than --from")
    if args.show:
        preview = schedule.watch_preview(app.home, args.start, args.end, args.every)
        app.console.print(preview, markup=False, highlight=False)
        return 0
    schedule.install_watch(app.home, args.start, args.end, args.every)
    every = "hour" if args.every == 1 else f"{args.every} hours"
    app.console.print(f"hirejutsu will check for new jobs every {every} from {args.start:%H:%M} to {args.end:%H:%M}. "
                      "See 'hirejutsu schedule status'.")
    return 0


def status(app, args) -> int:
    rows = schedule.status()
    watch_rows = schedule.watch_status()
    if rows is None and watch_rows is None:
        app.console.print("hirejutsu is not scheduled. Set it up with 'hirejutsu schedule install'.")
        return 1
    if rows is None:
        app.console.print("The daily run is not scheduled. Set it up with 'hirejutsu schedule install'.")
    for label, value in rows or []:
        app.console.print(Text(f"{label:<12}{value}"))
    if watch_rows is not None:
        app.console.print(Text("\nWatch"))
        for label, value in watch_rows:
            app.console.print(Text(f"{label:<12}{value}"))
    log = runlog.latest(app.config.logs_dir)
    if log:
        app.console.print(Text(f"\nLast lines of {log}:"))
        for line in runlog.tail(log):
            app.console.print(Text(line))
    return 0


def remove(app, args) -> int:
    if args.watch:
        removed = schedule.remove_watch()
        app.console.print("Removed the watch." if removed else "The watch is not scheduled, nothing to remove.")
        return 0
    removed = [schedule.remove(), schedule.remove_watch()]
    if any(removed):
        app.console.print("Removed. hirejutsu will no longer run by itself.")
    else:
        app.console.print("hirejutsu is not scheduled, nothing to remove.")
    return 0
