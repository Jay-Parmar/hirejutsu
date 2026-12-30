"""Machine-readable preparation and review handoff for saved applications."""

import json
import sys
from argparse import ArgumentTypeError
from collections import Counter
from datetime import datetime
from itertools import islice
from pathlib import Path
from sqlite3 import Error as DatabaseError

from .. import agent_state, applications
from ..errors import HirejutsuError

ATTENTION_LIMIT = 10
MAX_JOB_ID = 2**63 - 1
STAGES = ("prepared", "filling", "needs_input", "needs_user", "blocked", "ready_for_review", "changed")


def parse_job_id(value: str, minimum: int = 1) -> int:
    try:
        number = int(value)
    except ValueError:
        raise ArgumentTypeError("expected an integer job ID") from None
    if not minimum <= number <= MAX_JOB_ID:
        raise ArgumentTypeError(f"expected a job ID between {minimum} and {MAX_JOB_ID}")
    return number


def parse_cursor(value: str) -> int:
    return parse_job_id(value, minimum=0)


def register(sub) -> None:
    parser = sub.add_parser("applications", help="prepare and fill Lever, Greenhouse and Ashby forms with JSON results")
    commands = parser.add_subparsers(dest="operation", required=True)
    prepare = commands.add_parser("prepare", help="prepare the documents for a saved job")
    selection = prepare.add_mutually_exclusive_group(required=True)
    selection.add_argument("job_id", type=parse_job_id, nargs="?", metavar="JOB_ID")
    selection.add_argument("--today", action="store_true", help="prepare today's open, unreviewed picks")
    prepare.set_defaults(func=prepare_job)
    fill = commands.add_parser("fill", help="fill a prepared application and open it for review")
    fill.add_argument("job_id", type=parse_job_id, metavar="JOB_ID")
    fill.set_defaults(func=fill_job)
    status = commands.add_parser("status", help="show the queue summary or one application's result")
    selection = status.add_mutually_exclusive_group()
    selection.add_argument("job_id", type=parse_job_id, nargs="?", metavar="JOB_ID")
    selection.add_argument("--stage", choices=STAGES, help="list active job IDs at this stage")
    status.add_argument("--after", type=parse_cursor, metavar="JOB_ID", help="continue a stage after this job ID")
    status.set_defaults(func=show_status)
    questions = commands.add_parser("questions", help="list unanswered fields for open applications")
    questions.add_argument("--after", type=parse_cursor, default=0, metavar="JOB_ID", help="continue after this job ID")
    questions.set_defaults(func=show_questions)


def output(data: dict) -> None:
    print(json.dumps(data, separators=(",", ":")), flush=True)


def view(record: dict) -> dict:
    plan = record["plan"]
    return {
        "job_id": record["job_id"],
        "portal": plan["portal"],
        "running": record["running"],
        "resume": Path(plan["resume"]["path"]).name,
        "cover_letter": Path(plan["cover_letter"]["path"]).name if plan["cover_letter"] else None,
        **record["result"],
    }


def blocked(job_id: int, reason: str) -> int:
    output(issue(job_id, reason))
    return 1


def issue(job_id: int | None, reason: str) -> dict:
    return {"job_id": job_id, "status": "blocked", "reason": reason}


def prepare_job(app, args) -> int:
    if not args.today:
        result = prepare_one(app, args.job_id)
        output(result)
        return int(result["status"] == "blocked")
    try:
        picks = app.store.picks(datetime.now().astimezone().date())
    except (HirejutsuError, DatabaseError, OSError):
        output(issue(None, "picks_unavailable"))
        return 1
    output(summary([
        prepare_one(app, match.job.id) for match in picks
        if match.job.status in ("new", "saved") and match.job.closed_at is None
    ]))
    return 0


def prepare_one(app, job_id: int) -> dict:
    try:
        return view(applications.prepare(app, job_id))
    except applications.ApplicationBlocked as exc:
        return issue(job_id, exc.reason)
    except HirejutsuError:
        return issue(job_id, "prepare_failed")
    except DatabaseError:
        return issue(job_id, "storage_unavailable")
    except OSError:
        return issue(job_id, "files_unavailable")


def fill_job(app, args, *, brief: bool = False) -> int:
    exit_code = None

    def handoff(result: dict) -> None:
        nonlocal exit_code
        if exit_code is not None:
            return
        exit_code = int(result["status"] == "blocked")
        if brief:
            count = len(result.get("questions", []))
            result = {key: result[key] for key in ("status", "reason") if key in result}
            if count:
                result["questions"] = count
        output({"job_id": args.job_id, **result})

    try:
        applications.execute(app, args.job_id, handoff)
    except applications.ApplicationBlocked as exc:
        reason = exc.reason
    except HirejutsuError:
        reason = "fill_failed"
    except DatabaseError:
        reason = "storage_unavailable"
    except OSError:
        reason = "files_unavailable"
    else:
        return exit_code if exit_code is not None else blocked(args.job_id, "result_unavailable")
    if exit_code is not None:
        print(f"applications: {reason}", file=sys.stderr)
        return 1
    return blocked(args.job_id, reason)


def queue_page(rows) -> tuple[list[dict], int | None]:
    items = list(islice(rows, ATTENTION_LIMIT + 1))
    page = items[:ATTENTION_LIMIT]
    return page, page[-1]["job_id"] if len(items) > ATTENTION_LIMIT else None


def show_status(app, args) -> int:
    try:
        if args.stage:
            rows = agent_state.statuses(app, args.after or 0)
            page, after = queue_page(row for row in rows if row["status"] == args.stage)
            output({"job_ids": [row["job_id"] for row in page], "next_after": after})
            return 0
        if args.after is not None:
            output(issue(None, "stage_required"))
            return 1
        if args.job_id is None:
            output(summary(agent_state.statuses(app)))
            return 0
        record = app.store.application(args.job_id)
        if record is None:
            return blocked(args.job_id, "not_prepared")
        job = app.store.get_job(args.job_id)
        if job and agent_state.PlanCheck(app).changes(job, record["plan"]):
            record["result"] = {"status": "changed", "reason": "plan_changed"}
        output(view(record))
        return 0
    except (HirejutsuError, DatabaseError, OSError):
        output(issue(args.job_id, "storage_unavailable"))
        return 1


def show_questions(app, args) -> int:
    try:
        page, after = queue_page(agent_state.questions(app, args.after))
    except (HirejutsuError, DatabaseError, OSError):
        output(issue(None, "storage_unavailable"))
        return 1
    output({"items": page, "next_after": after})
    return 0


def summary(items: list[dict]) -> dict:
    counts = Counter(item["status"] for item in items)
    running = next((item["job_id"] for item in items if item.get("running")), None)
    prepared = [item["job_id"] for item in items if item["status"] == "prepared"]
    attention = [
        {"job_id": item["job_id"], "status": item["status"], "reason": item.get("reason", "")}
        for item in items if item["status"] in {"needs_input", "needs_user", "blocked", "changed"}
    ]
    return {"counts": dict(sorted(counts.items())), "running": running,
            "prepared": prepared[:ATTENTION_LIMIT], "attention": attention[:ATTENTION_LIMIT]}
