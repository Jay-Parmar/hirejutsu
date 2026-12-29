"""Current queue and task state shared by the inbox and local worker."""

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime

from . import agent_tasks, applications
from .app import App
from .applicant import applicant_path
from .config import CONFIG_NAME, Config
from .resume import resume_paths
from .tailor import bank_path


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:16]


def profile_stamp(config: Config) -> str:
    """Notice local edits without loading documents on each poll."""
    stamps = []
    for path in [config.home / CONFIG_NAME, applicant_path(config), bank_path(config), *resume_paths(config)]:
        try:
            info = path.stat()
        except FileNotFoundError:
            stamps.append(None)
        else:
            stamps.append((info.st_size, info.st_mtime_ns, info.st_ino))
    return digest(stamps)


def recover_runner(app: App) -> int | None:
    active = "SELECT job_id FROM application_plans WHERE running = 1"
    if not app.store.conn.execute(active).fetchone():
        return None
    try:
        with applications.runner_lock(app.home):
            row = app.store.conn.execute(active).fetchone()
            if row and app.store.recover_applications():
                return row["job_id"]
    except applications.ApplicationBlocked:
        pass
    return None


def statuses(app: App) -> list[dict]:
    """Show an abandoned runner as interrupted without modifying a plan."""
    rows = list(app.store.application_statuses())
    if any(row["running"] for row in rows):
        try:
            with applications.runner_lock(app.home):
                # The previous owner could have finished since the first read.
                rows = list(app.store.application_statuses())
                for row in rows:
                    if row["running"]:
                        row.update(running=False, interrupted=True)
                        if row["status"] == "filling":
                            row.update(status="needs_user", reason="interrupted")
        except applications.ApplicationBlocked:
            pass
    return rows


def stages(app: App, today: date) -> tuple[dict, list]:
    rows = statuses(app)
    planned = {row["job_id"] for row in rows}
    groups = {}
    for match in app.store.picks(today):
        job = match.job
        if job.id in planned or job.closed_at or job.status not in ("new", "saved"):
            continue
        stage = "unprepared" if applications.job_target(app, job) else "manual"
        groups.setdefault(stage, []).append(job.id)
    for row in rows:
        groups.setdefault(row["status"], []).append(row["job_id"])
    return groups, rows


@dataclass
class Snapshot:
    day: str
    profile: str
    groups: dict
    rows: list
    tasks: dict
    pending: dict


def snapshot(app: App, now: datetime) -> Snapshot:
    groups, rows = stages(app, now.date())
    tasks = agent_tasks.task_groups(app, now)
    pending = {item["job_id"]: item["questions"] for item in app.store.application_questions(0)}
    return Snapshot(now.date().isoformat(), profile_stamp(app.config), groups, rows, tasks, pending)
