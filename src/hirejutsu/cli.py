"""Command line interface."""

import argparse
import logging
import sys

from rich.markup import escape

from . import __version__, runlog
from .app import App
from .commands import (
    agent, ai, applicant, applications, companies, daily, data, doctor, explain, fetch, fill, fit, followups, linkedin, notify, outreach,
    prep, referrals, report, resume, schedule, setup, tailor, track, ui, watch, workday,
)
from .config import HOME_ENV, resolve_home
from .errors import HirejutsuError

COMMANDS = [
    setup, ui, agent, resume, applicant, workday, fill, applications, tailor, fetch, companies, daily, explain, fit,
    report, track, followups, prep, outreach, referrals, notify, schedule, watch, ai, doctor, data, linkedin,
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hirejutsu",
        description="Daily job picks matched to your resume.",
    )
    parser.add_argument("--version", action="version", version=f"hirejutsu {__version__}")
    parser.add_argument("--home", help=f"data folder (default: ${HOME_ENV} or ~/.hirejutsu)")
    verbosity = parser.add_mutually_exclusive_group()
    verbosity.add_argument("-v", "--verbose", action="store_true", help="show debug logs")
    verbosity.add_argument("-q", "--quiet", action="store_true", help="suppress progress and human-readable reports")
    sub = parser.add_subparsers(dest="command", metavar="command")
    for module in COMMANDS:
        module.register(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 1
    home = resolve_home(args.home)
    if getattr(args, "log", False):
        # Before logging is set up and the config is read, so both end up in the log.
        runlog.start(home / "logs")
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    # urllib3 warns about each retry with the URL path, and for some notify channels the path holds a token.
    logging.getLogger("urllib3").setLevel(logging.DEBUG if args.verbose else logging.ERROR)
    app = App(home)
    # Keep prompts, browser instructions and scheduled log files visible.
    interactive = args.command in ("review", "workday", "fill", "ui")
    app.console.quiet = args.quiet and not interactive and not getattr(args, "log", False)
    try:
        code = args.func(app, args)
        if code and app.console.quiet and args.command not in ("agent", "applications"):
            print("command failed", file=sys.stderr)
        return code
    except HirejutsuError as exc:
        if app.console.quiet:
            print("command failed", file=sys.stderr)
            return 2
        app.console.print(f"[red]error:[/red] {escape(str(exc))}")
        return 2
    except KeyboardInterrupt:
        return 130
    finally:
        if "store" in vars(app):
            app.store.close()
