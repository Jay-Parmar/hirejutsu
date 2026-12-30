"""Local ranking, preparation and a bounded log of changes."""

import json
import sqlite3
import time
from argparse import ArgumentTypeError
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import agent_run, agent_state
from .agent_common import AgentError, invoke
from .app import App
from .commands.applications import parse_cursor

LOG = "agent-events.db"
KEEP = 512
PAGE = 5
IDS = 20


def wait_seconds(value: str) -> int:
    seconds = int(value)
    if not 0 <= seconds <= 300:
        raise ArgumentTypeError("wait must be between 0 and 300 seconds")
    return seconds


def register(sub) -> None:
    parser = sub.add_parser("worker", help="rank and prepare locally, print changes only")
    parser.add_argument("--fetch", action="store_true", help="fetch enabled sources first")
    parser.add_argument("--silent", action="store_true", help="save changes without printing them")
    parser.set_defaults(action=worker, prepare=True)

    parser = sub.add_parser("events", help="read changes saved by the worker")
    parser.add_argument("--after", type=parse_cursor, default=0, help="previous event ID")
    parser.add_argument("--wait", type=wait_seconds, default=0, help="wait up to 300 seconds for changes")
    parser.set_defaults(action=events)


def checkpoint(app: App) -> dict:
    """Save only IDs, stage names and fingerprints of answers still needed."""
    state = agent_state.snapshot(app, datetime.now().astimezone())
    rows = {row["job_id"]: row for row in state.rows}
    jobs = {}
    for stage, ids in state.groups.items():
        for number in ids:
            row = rows.get(number, {})
            jobs[str(number)] = [stage, agent_state.digest([row, state.pending.get(number)])]
    return {"day": state.day, "profile": state.profile, "jobs": jobs, "tasks": state.tasks,
            "due_steps": state.due_steps, "drafts": state.drafts, "search_ids": state.searches}


def departures(app: App, numbers: list[int]) -> dict[int, str]:
    reasons = {}
    for start in range(0, len(numbers), 200):
        ids = numbers[start:start + 200]
        marks = ",".join("?" for _ in ids)
        rows = app.store.conn.execute(f"SELECT id, status, closed_at FROM jobs WHERE id IN ({marks})", ids)
        for row in rows:
            status = row["status"]
            if status in ("new", "saved"):
                status = "closed" if row["closed_at"] else "removed"
            reasons[row["id"]] = status
    return reasons


def differences(app: App, before: dict, after: dict):
    jobs = before.get("jobs", {})
    for key, value in after["jobs"].items():
        if jobs.get(key) != value:
            yield value[0], int(key)
    gone = sorted(int(key) for key in jobs.keys() - after["jobs"].keys())
    reasons = departures(app, gone)
    for number in gone:
        yield reasons.get(number, "removed"), number
    for key, drafts in after.get("drafts", {}).items():
        if set(drafts).difference(before.get("drafts", {}).get(key, ())):
            yield "drafts_ready", int(key)
    for key, ids in after.get("search_ids", {}).items():
        previous = before.get("search_ids", {}).get(key, [])
        if ids != previous and set(ids).difference(previous):
            yield "search_alerts", int(key)
    old = before.get("tasks", {})
    for kind in sorted(old.keys() | after["tasks"].keys()):
        previous = set(old.get(kind, ()))
        current = set(after["tasks"].get(kind, ()))
        for number in sorted(current - previous):
            yield kind, number
        if kind == "due":
            for number in sorted(current & previous):
                if before.get("due_steps", {}).get(str(number)) != after.get("due_steps", {}).get(str(number)):
                    yield kind, number
        for number in sorted(previous - current):
            yield "clear_" + kind, number


def changes(app: App, args, before: dict) -> tuple[dict, list[dict]]:
    outcome = invoke(agent_run.run, app, args)
    state = invoke(checkpoint, app)
    event = {}
    if "error" in state:
        outcome.setdefault("error", state["error"])
        state = dict(before)
    if before.get("day") and state["day"] != before["day"]:
        event["day"] = state["day"]
    if before.get("profile") and state["profile"] != before["profile"]:
        event["profile_changed"] = True
    if outcome.get("interrupted"):
        event["interrupted"] = outcome["interrupted"]
    if "drafts" in state:
        if state["drafts"] is None:
            state["drafts"] = before.get("drafts", {})
            state["writing_unavailable"] = True
        if bool(state.get("writing_unavailable")) != bool(before.get("writing_unavailable")):
            event["writing_unavailable"] = bool(state.get("writing_unavailable"))

    problems = {key: outcome[key] for key in ("error", "issues", "issue_ids") if key in outcome}
    fetched = outcome.get("fetch", {})
    if fetched.get("failed") or fetched.get("warnings"):
        problems["fetch"] = {key: value for key, value in fetched.items() if key != "new"}
    fetch_problem = "fetch" in problems or problems.get("error") in ("fetch_failed", "no_sources")
    previous = before.get("problems", {})
    if problems:
        problems["retry"] = "fetch" if fetch_problem else "local"
        event.update(problems)
    elif not args.fetch and previous.get("retry") == "fetch":
        # Ranking saved jobs cannot establish that the source recovered.
        problems = previous
    elif previous:
        event["resolved"] = True
    state["problems"] = problems

    pages = [event]
    if "jobs" in state:
        for index, (kind, number) in enumerate(differences(app, before, state)):
            if index and index % IDS == 0:
                pages.append({})
            pages[-1].setdefault(kind, []).append(number)
    return state, pages


def worker(app: App, args) -> dict:
    """Serialize ticks on the event log without locking the jobs database."""
    app.home.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(app.home / LOG, timeout=1)) as db, db:
        try:
            db.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc):
                raise AgentError("worker_busy") from exc
            raise
        db.execute("CREATE TABLE IF NOT EXISTS snapshot (id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS changes (id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL)")
        saved = db.execute("SELECT data FROM snapshot WHERE id = 1").fetchone()
        before = json.loads(saved[0]) if saved else {}
        state, pages = changes(app, args, before)
        if state != before:
            db.execute("INSERT OR REPLACE INTO snapshot VALUES (1, ?)", (json.dumps(state),))
        if not pages[0]:
            return {}
        if state == before and "interrupted" not in pages[0]:
            # Retain a failing exit status without flooding the log on retries.
            return state["problems"]
        for event in pages:
            event["id"] = db.execute("INSERT INTO changes(data) VALUES (?)", (json.dumps(event),)).lastrowid
        db.execute("DELETE FROM changes WHERE id <= ?", (pages[-1]["id"] - KEEP,))
        if len(pages) > 1:
            pages[0]["through"] = pages[-1]["id"]
        return pages[0]


def read_events(path: Path, after: int) -> dict:
    if not path.is_file():
        return {"reset": True, "next_after": 0} if after else {}
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'changes'").fetchone():
            return {}
        first, last = db.execute("SELECT MIN(id), MAX(id) FROM changes").fetchone()
        if after > (last or 0) or (first and after < first - 1):
            return {"reset": True, "next_after": last or 0}
        rows = db.execute("SELECT id, data FROM changes WHERE id > ? ORDER BY id LIMIT ?", (after, PAGE)).fetchall()
        if not rows:
            return {}
        result = {"events": [{"id": number, **json.loads(payload)} for number, payload in rows],
                  "next_after": rows[-1][0]}
        if rows[-1][0] < last:
            result["more"] = True
        return result


def events(app: App, args) -> dict:
    deadline = time.monotonic() + args.wait
    while True:
        found = read_events(app.home / LOG, args.after)
        left = deadline - time.monotonic()
        if found or left <= 0:
            return found
        time.sleep(min(left, 1))
