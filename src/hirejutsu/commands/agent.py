"""Small local commands for agents."""

import hashlib
import json
import logging
import os
import sqlite3
import sys
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from itertools import islice

from .. import agent_jobs, agent_run, agent_tasks, applications, doctor
from ..agent_common import AgentError, job_id, positive
from ..errors import ConfigError, HirejutsuError
from .applications import STAGES, fill_job

PREVIEW = 5
PAGE_SIZE = 20


def register(sub) -> None:
    parser = sub.add_parser("agent", help="compact JSON for local workflows")
    parser.add_argument("--since", metavar="REV", help="return {} when the inbox is unchanged")
    parser.set_defaults(func=dispatch, action=inbox)
    commands = parser.add_subparsers(dest="operation", metavar="action")
    agent_run.register(commands)
    agent_jobs.register(commands)
    agent_tasks.register(commands)

    fill = commands.add_parser("fill", help="open one prepared form for review")
    fill.add_argument("job_id", type=job_id, metavar="ID")

    queue = commands.add_parser("queue", help="page through job IDs in a stage")
    queue.add_argument("stage", choices=("unprepared", "manual", *STAGES))
    queue.add_argument("--page", type=positive, default=1)
    queue.set_defaults(action=list_stage)

    pending = commands.add_parser("questions", help="group unanswered fields by label and type")
    pending.add_argument("id", type=job_id, nargs="?")
    pending.add_argument("--page", type=positive, default=1)
    pending.add_argument("--context", action="store_true", help="include matching bullets for one job")
    pending.set_defaults(action=questions)

    check = commands.add_parser("doctor", help="list only failed checks and warnings")
    check.set_defaults(action=health)


def write(data: dict) -> None:
    line = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(line.encode("utf-8"))
        sys.stdout.buffer.flush()
    else:
        sys.stdout.write(line)
        sys.stdout.flush()


def dispatch(app, args) -> int:
    """Keep progress, library messages and private exception text out of the result."""
    if args.since is not None and args.operation not in (None, "run", "prepare"):
        write({"error": "since_requires_inbox"})
        return 1
    if args.operation == "fill":
        # Report the handoff immediately, while the browser is still open.
        return fill_job(app, args, brief=True)
    level = logging.root.manager.disable
    try:
        logging.disable(logging.CRITICAL)
        with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
            result = invoke(args.action, app, args)
            if args.operation in ("run", "prepare") and "error" not in result:
                result["inbox"] = invoke(inbox, app, args)
                if args.since and unchanged(result):
                    result = {}
    finally:
        logging.disable(level)
    write(result)
    return int("error" in result or "fail" in result or "issues" in result or "error" in result.get("inbox", {}))


def unchanged(result: dict) -> bool:
    """Suppress only no-op runs. Fetch problems and partial writes still need attention."""
    return not (result["inbox"] or result.get("added") or result.get("planned")
                or result.get("issues") or any(result.get("fetch", {}).values()))


def invoke(action, app, args) -> dict:
    try:
        return action(app, args)
    except AgentError as exc:
        return {"error": str(exc)}
    except (ConfigError, ValueError, TypeError):
        return {"error": "invalid_config"}
    except sqlite3.Error:
        return {"error": "storage_unavailable"}
    except OSError:
        return {"error": "files_unavailable"}
    except HirejutsuError:
        return {"error": "check_setup"}


def stages(app, today) -> tuple[dict, list]:
    rows = list(app.store.application_statuses())
    planned = {row["job_id"] for row in rows}
    groups = {}
    for match in app.store.picks(today):
        job = match.job
        if job.id in planned or job.closed_at or job.status not in ("new", "saved"):
            continue
        stage = "unprepared" if applications.target_for(job.url) else "manual"
        groups.setdefault(stage, []).append(job.id)
    for row in rows:
        groups.setdefault(row["status"], []).append(row["job_id"])
    return groups, rows


def inbox(app, args) -> dict:
    """Fingerprint the full queue, including work outside the preview."""
    now = datetime.now().astimezone()
    groups, rows = stages(app, now.date())
    tasks = agent_tasks.task_groups(app, now)
    pending = {item["job_id"]: item["questions"] for item in app.store.application_questions(0)}
    state = [now.date().isoformat(), groups, rows, tasks, pending]
    rev = hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()[:16]
    if args.since == rev:
        return {}
    data = {"rev": rev}
    data.update({key: ids[:PREVIEW] for key, ids in groups.items()})
    more = {key: len(ids) - PREVIEW for key, ids in groups.items() if len(ids) > PREVIEW}
    if more:
        data["more"] = more
    if running := next((row["job_id"] for row in rows if row["running"]), None):
        data["running"] = running
    if pending:
        data["questions"] = sum(map(len, pending.values()))
    if tasks:
        data["tasks"] = {key: len(ids) for key, ids in tasks.items()}
    return data


def list_stage(app, args) -> dict:
    groups, _ = stages(app, datetime.now().astimezone().date())
    ids = groups.get(args.stage, [])
    end = args.page * PAGE_SIZE
    result = {"ids": ids[end - PAGE_SIZE:end]}
    if len(ids) > end:
        result["next"] = args.page + 1
    return result


def open_fields(store, number: int | None):
    for item in store.application_questions(number - 1 if number else 0):
        if number and number != item["job_id"]:
            break
        for field in item["questions"]:
            yield item["job_id"], field


def questions(app, args) -> dict:
    """Send repeated wording once and keep the job and field IDs together."""
    if args.context and not args.id:
        raise AgentError("context_requires_job")
    start = (args.page - 1) * PREVIEW
    entries = list(islice(open_fields(app.store, args.id), start, start + PREVIEW + 1))
    grouped = {}
    for number, field in entries[:PREVIEW]:
        key = (field["label"], field["kind"])
        group = grouped.setdefault(key, {"label": key[0], "kind": key[1], "fields": []})
        group["fields"].append([number, field["id"]])
    result = {"questions": list(grouped.values())}
    if len(entries) > PREVIEW:
        result["next"] = args.page + 1
    if args.context and entries and args.page == 1:
        result["context"] = agent_jobs.answer_context(app, args.id)
    return result


def health(app, args) -> dict:
    result = {}
    for status, part, _ in doctor.run_checks(app):
        if status != doctor.OK:
            result.setdefault(status, []).append(part)
    return result
