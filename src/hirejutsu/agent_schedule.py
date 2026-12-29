"""An optional worker schedule for one profile."""

import os
import shlex
import sys
from pathlib import Path

from . import schedule
from .agent_common import AgentError
from .agent_state import digest
from .app import App
from .commands.schedule import clock, hours
from .errors import HirejutsuError


def register(sub) -> None:
    parser = sub.add_parser("schedule", help="manage this profile's local worker")
    parser.set_defaults(action=manage)
    actions = parser.add_subparsers(dest="change", required=True)
    for name, help_text in (("show", "preview without installing"), ("install", "create or replace the schedule")):
        action = actions.add_parser(name, help=help_text)
        action.add_argument("--from", dest="start", type=clock, default="08:00", metavar="HH:MM")
        action.add_argument("--to", dest="end", type=clock, default="20:00", metavar="HH:MM")
        action.add_argument("--every", type=hours, default=3, metavar="HOURS")
        action.add_argument("--fetch", action="store_true", help="fetch enabled sources on each run")
    actions.add_parser("status", help="check if the worker is scheduled")
    actions.add_parser("remove", help="remove only this profile's worker")


def task_name(home: Path) -> str:
    return "hirejutsu-agent-" + digest(os.path.normcase(str(home.resolve())))


def manage(app: App, args) -> dict:
    name = task_name(app.home)
    marker = f"# {name}"
    try:
        if args.change == "status":
            details = schedule._task_status(name) if schedule.WINDOWS else schedule._cron_status(marker)
            return {"installed": details is not None}
        if args.change == "remove":
            removed = schedule._remove_task(name) if schedule.WINDOWS else schedule._remove_cron(marker)
            return {"removed": removed}
        if args.end < args.start:
            raise AgentError("invalid_schedule_window")
        if any(c in str(app.home) or c in sys.executable for c in "\r\n%"):
            raise AgentError("invalid_schedule_path")
        times = schedule.watch_times(args.start, args.end, args.every)
        command = ["agent", "worker", "--silent"]
        if args.fetch:
            command.append("--fetch")
        result = {"times": [at.strftime("%H:%M") for at in times], "command": " ".join(command)}
        if args.change == "install":
            if schedule.WINDOWS:
                xml = schedule.watch_xml(app.home, args.start, args.end, args.every,
                                         action=" ".join(command), description="Prepare job applications locally.")
                schedule._install_task(name, app.home, xml)
            else:
                full = shlex.join([sys.executable, "-m", "hirejutsu", "--home", str(app.home), *command])
                at_hours = ",".join(str(at.hour) for at in times)
                schedule._install_cron(f"{args.start.minute} {at_hours} * * * {full} {marker}", marker)
            result["installed"] = True
        return result
    except (OSError, HirejutsuError) as exc:
        raise AgentError("schedule_unavailable") from exc
