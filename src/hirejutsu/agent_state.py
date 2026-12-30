"""Current queue and task state shared by the inbox and local worker."""

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import date, datetime
from functools import cached_property

from . import applications
from .app import App
from .applicant import applicant_path, load_applicant
from .config import CONFIG_NAME, Config
from .errors import HirejutsuError
from .models import Job
from .resume import resume_paths
from .tailor import bank_path
from .workday import hosted_job_link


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


def initial_stage(job: Job, destination: tuple[str, str] | None) -> tuple[str, str]:
    if destination:
        return destination[0], "unprepared"
    if hosted_job_link(job.url):
        return "workday", "assisted"
    return "", "unsupported"


@dataclass
class PlanCheck:
    """Compare prepared inputs against one local applicant snapshot."""

    app: App

    @cached_property
    def applicant(self) -> str | None:
        try:
            return applications.revision(asdict(load_applicant(self.app.config)))
        except (HirejutsuError, OSError, TypeError, ValueError):
            return None

    def changes(self, job: Job, plan: dict) -> dict:
        changed = {}
        if plan.get("url") and (plan.get("posting_revision") or plan["url"] != job.url):
            destination = applications.job_target(self.app, job)
            if not destination or destination[1] != plan["url"]:
                changed["destination"] = destination
        if plan.get("posting_revision"):
            posting = applications.revision([job.company, job.title, job.location, job.description])
            if posting != plan["posting_revision"]:
                changed["posting"] = posting
        if plan.get("applicant_revision") and self.applicant != plan["applicant_revision"]:
            changed["applicant"] = self.applicant
        return changed


def _queue(app: App, today: date | None, after: int):
    check = PlanCheck(app)
    for row in app.store.application_index(today, after):
        job = Job(row["source"], row["external_id"], row["title"], row["company"], row["url"],
                  id=row["id"], location=row["location"], description=row["description"] or "")
        portal, stage = row["portal"], row["stage"]
        reason = row["reason"] or ""
        changed = {}
        if not stage:
            portal, stage = initial_stage(job, applications.job_target(app, job))
        else:
            plan = {"url": row["destination"], "posting_revision": row["posting_revision"],
                    "applicant_revision": row["applicant_revision"]}
            changed = check.changes(job, plan)
            if changed:
                stage, reason = "changed", "plan_changed"
        item = {"id": job.id, "title": job.title, "company": job.company, "location": job.location,
                "remote": row["remote"], "portal": portal or "", "stage": stage, "reason": reason,
                "running": bool(row["running"]), "planned": row["stage"] is not None}
        if changed:
            item.update(changed=list(changed), revision=digest(changed))
        yield item


def queue_index(app: App, today: date | None, after: int = 0) -> list[dict]:
    """Show an abandoned runner as interrupted without modifying a plan."""
    rows = list(_queue(app, today, after))
    if any(row["running"] for row in rows):
        try:
            with applications.runner_lock(app.home):
                # The previous owner could have finished since the first read.
                rows = list(_queue(app, today, after))
                for row in rows:
                    if row["running"]:
                        row.update(running=False, interrupted=True)
                        if row["stage"] == "filling":
                            row.update(stage="needs_user", reason="interrupted")
        except applications.ApplicationBlocked:
            pass
    return rows


def _statuses(index: list[dict]) -> list[dict]:
    rows = []
    for item in index:
        if item["planned"]:
            row = {"job_id": item["id"], "status": item["stage"], "reason": item["reason"],
                   "running": item["running"]}
            for key in ("revision", "interrupted"):
                if key in item:
                    row[key] = item[key]
            rows.append(row)
    return sorted(rows, key=lambda row: row["job_id"])


def statuses(app: App, after: int = 0) -> list[dict]:
    """Report the saved runner flag even during a browser handoff."""
    return _statuses(list(_queue(app, None, after)))


def questions(app: App, after: int, rows: list[dict] | None = None):
    if rows is None:
        rows = statuses(app, after)
    changed = {row["job_id"] for row in rows if row["status"] == "changed"}
    for item in app.store.application_questions(after):
        if item["job_id"] not in changed:
            yield item


def stages(app: App, today: date) -> tuple[dict, list]:
    index = queue_index(app, today)
    rows = _statuses(index)
    groups = {}
    for item in index:
        if not item["planned"]:
            stage = "manual" if item["stage"] == "unsupported" else item["stage"]
            groups.setdefault(stage, []).append(item["id"])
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
    from . import agent_tasks

    groups, rows = stages(app, now.date())
    tasks = agent_tasks.task_groups(app, now)
    pending = {item["job_id"]: item["questions"] for item in questions(app, 0, rows)}
    return Snapshot(now.date().isoformat(), profile_stamp(app.config), groups, rows, tasks, pending)
