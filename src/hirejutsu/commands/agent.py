"""Small local commands for agents."""

import json
import logging
import os
import sys
from argparse import ArgumentTypeError
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from itertools import islice

from .. import (
    agent_dispatch, agent_fixture, agent_jobs, agent_run, agent_schedule, agent_state,
    agent_tasks, agent_worker, doctor, writing,
)
from ..agent_common import AgentError, invoke, job_id, pagination, short
from .applications import STAGES, fill_job, parse_cursor
from .prep import preview

PREVIEW = 5
PAGE_SIZE = 20


def register(sub) -> None:
    parser = sub.add_parser("agent", help="compact JSON for local workflows")
    parser.add_argument("--since", metavar="REV", help="return {} when the inbox is unchanged")
    parser.set_defaults(func=dispatch, action=inbox)
    commands = parser.add_subparsers(dest="operation", metavar="action")
    agent_run.register(commands)
    agent_fixture.register(commands)
    agent_dispatch.register(commands)
    agent_jobs.register(commands)
    agent_tasks.register(commands)
    agent_worker.register(commands)
    agent_schedule.register(commands)
    writing.register(commands)

    fill = commands.add_parser("fill", help="open one prepared form for review")
    fill.add_argument("job_id", type=job_id, metavar="ID")

    queue = commands.add_parser("queue", help="page through job IDs in a stage")
    queue.add_argument("stage", choices=("unprepared", "manual", "assisted", *STAGES))
    pagination(queue, parse_cursor)
    queue.set_defaults(action=list_stage)

    pending = commands.add_parser("questions", help="group unanswered fields by label and type")
    pending.add_argument("id", type=job_id, nargs="?")
    pagination(pending, field_cursor)
    pending.add_argument("--context", action="store_true", help="include matching bullets for one job")
    pending.set_defaults(action=questions)

    prep = commands.add_parser("prep", help="read practice prompts for one job without writing reports")
    prep.add_argument("id", type=job_id)
    prep.add_argument("--context", action="store_true", help="include up to three short resume examples")
    prep.set_defaults(action=practice)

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
    # Board loggers still need to record failed searches.
    handlers = logging.root.handlers
    try:
        logging.root.handlers = [logging.NullHandler()]
        with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
            result = invoke(args.action, app, args)
            if args.operation in ("run", "prepare") and "error" not in result:
                result["inbox"] = invoke(inbox, app, args)
                if args.since and unchanged(result):
                    result = {}
    finally:
        logging.root.handlers = handlers
    if args.operation == "writing" and args.silent and result == {"jobs": []}:
        return 0
    if args.operation == "dispatch" and not result:
        return 0
    if args.operation != "worker" or (result and not args.silent):
        write(result)
    return int("error" in result or "fail" in result or "issues" in result or "error" in result.get("inbox", {}))


def unchanged(result: dict) -> bool:
    """Suppress only no-op runs. Fetch problems and partial writes still need attention."""
    return not (result["inbox"] or result.get("added") or result.get("planned") or result.get("interrupted")
                or result.get("issues") or any(result.get("fetch", {}).values()))


def inbox(app, args) -> dict:
    """Fingerprint the full queue, including work outside the preview."""
    state = agent_state.snapshot(app, datetime.now().astimezone())
    rev = agent_state.digest(vars(state))
    if args.since == rev:
        return {}
    data = {"rev": rev}
    groups = state.groups
    data.update({key: ids[:PREVIEW] for key, ids in groups.items()})
    more = {key: len(ids) - PREVIEW for key, ids in groups.items() if len(ids) > PREVIEW}
    if more:
        data["more"] = more
    for row in state.rows:
        if row["running"]:
            data["running"] = row["job_id"]
        if row.get("interrupted"):
            data["interrupted"] = row["job_id"]
    if state.pending:
        data["questions"] = sum(map(len, state.pending.values()))
    if state.drafts is None:
        data["writing_unavailable"] = True
    elif state.drafts:
        data["drafts_ready"] = sum(map(len, state.drafts.values()))
    if state.searches:
        data["search_alerts"] = len(state.searches)
    if state.tasks:
        data["tasks"] = {key: len(ids) for key, ids in state.tasks.items()}
    return data


def practice(app, args) -> dict:
    job = app.store.get_job(args.id)
    if not job:
        raise AgentError("unknown_job")
    result = preview(app, job)
    session = result.sessions[0]
    data = {"id": job.id, "basis": result.basis, "questions": session.questions}
    if session.starts_at:
        data.update(round=short(session.name, 64), starts_at=session.starts_at)
    if result.gaps:
        data["gaps"] = [short(name, 40) for name in result.gaps]
    if result.examples:
        if args.context:
            data["examples"] = [[short(name, 40), short(line, 100)] for name, line in result.examples]
        else:
            data["shown"] = [short(name, 40) for name, _ in result.examples]
    return data


def list_stage(app, args) -> dict:
    groups, _ = agent_state.stages(app, datetime.now().astimezone().date())
    ids = groups.get(args.stage, [])
    if args.after is not None:
        ids = sorted(number for number in ids if number > args.after)
        result = {"ids": ids[:PAGE_SIZE]}
        if len(ids) > PAGE_SIZE:
            result["next_after"] = ids[PAGE_SIZE - 1]
        return result
    end = args.page * PAGE_SIZE
    result = {"ids": ids[end - PAGE_SIZE:end]}
    if len(ids) > end:
        result["next"] = args.page + 1
    return result


def field_cursor(value: str) -> tuple[int, str, int]:
    if value == "0":
        return 0, "", 0
    try:
        number, repeat, field = value.split(".", 2)
        return job_id(number), bytes.fromhex(field).decode(), job_id(repeat)
    except ValueError:
        raise ArgumentTypeError("expected a question cursor") from None


def open_fields(forms, after):
    for item in forms:
        fields = item["questions"]
        if after:
            fields = sorted(fields, key=lambda field: field["id"])
        repeats = Counter()
        for field in fields:
            repeats[field["id"]] += 1
            key = item["job_id"], field["id"], repeats[field["id"]]
            if not after or key > after:
                yield key, field


def questions(app, args) -> dict:
    """Send repeated wording once and keep the job and field IDs together."""
    if args.context and not args.id:
        raise AgentError("context_requires_job")
    start = (args.page - 1) * PREVIEW
    if args.id and args.after and args.after[0] not in (0, args.id):
        raise AgentError("cursor_job_mismatch")
    context_job = None
    if args.id:
        form = app.store.open_form(args.id)
        if not form:
            return {"questions": []}
        job, record, stamps = form
        if agent_state.PlanCheck(app).changes(job, record["plan"], stamps):
            return {"questions": []}
        fields = record["result"].get("questions", [])
        if args.context:
            # IDs can repeat beyond the visible page.
            kinds = writing.question_types(record["result"])
            fields = [{**field, "category": kind} for field, kind in zip(fields, kinds)]
            if any(kind != "browser" for kind in kinds):
                context_job = job
        forms = [{"job_id": args.id, "questions": fields}]
    else:
        after = max(0, args.after[0] - 1) if args.after else 0
        forms = agent_state.questions(app, after)
    entries = list(islice(open_fields(forms, args.after), start, start + PREVIEW + 1))
    grouped = {}
    for (number, _, _), field in entries[:PREVIEW]:
        key = (field["label"], field["kind"], tuple(field.get("options", ())),
               field.get("max_length"), field.get("truncated", False), field.get("category") if args.context else None)
        group = grouped.setdefault(key, {"label": key[0], "kind": key[1], "fields": []})
        if args.context:
            group["category"] = field["category"]
            for name in ("options", "max_length", "truncated"):
                if name in field:
                    group[name] = field[name]
        group["fields"].append([number, field["id"]])
    result = {"questions": list(grouped.values())}
    if len(entries) > PREVIEW:
        if args.after:
            number, field_id, repeat = entries[PREVIEW - 1][0]
            result["next_after"] = f"{number}.{repeat}.{field_id.encode().hex()}"
        else:
            result["next"] = args.page + 1
    if context_job and args.page == 1 and (not args.after or not args.after[0]):
        result["context"] = agent_jobs.examples_for(context_job, agent_jobs.answer_bank(app))
    return result


def health(app, args) -> dict:
    result = {}
    for status, part, _ in doctor.run_checks(app):
        if status != doctor.OK:
            result.setdefault(status, []).append(part)
    return result
