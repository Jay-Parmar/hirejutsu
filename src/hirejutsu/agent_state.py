"""Current queue and task state shared by the inbox and local worker."""

import hashlib
import json
import os
import re
import stat
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from functools import cached_property
from pathlib import Path

from . import applications
from .app import App
from .applicant import applicant_path, load_applicant
from .config import CONFIG_NAME
from .errors import HirejutsuError
from .models import Job
from .resume import resume_paths
from .tailor import FOLDER, bank_path
from .workday import hosted_job_link


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:16]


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
    _files: dict[Path, os.stat_result | None] = field(default_factory=dict, init=False)

    @cached_property
    def resumes(self) -> list[Path]:
        return [Path(os.path.normpath(path)) for path in resume_paths(self.app.config)]

    def _local_stat(self, path: Path) -> os.stat_result | None:
        """Check each file and its parents once, without traversing links."""
        if path in self._files:
            return self._files[path]
        if not path.is_absolute() or str(path).startswith(("\\\\", "//")) or ".." in path.parts:
            return None
        if path.parent != path and self._local_stat(path.parent) is None:
            return None
        try:
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                info = None
        except (OSError, ValueError):
            info = None
        self._files[path] = info
        return info

    def _stamp(self, path: Path) -> list[int] | None:
        info = self._local_stat(path)
        if info and stat.S_ISREG(info.st_mode):
            return applications.file_stamp(info)
        return None

    def profile_stamp(self) -> str:
        config = self.app.config
        paths = [config.home / CONFIG_NAME, applicant_path(config), bank_path(config), *self.resumes]
        return digest([self._stamp(path) for path in paths])

    def document_stamp(self, name: str) -> list[int] | None:
        """Limit saved paths to configured resumes and local tailored documents."""
        path = Path(name)
        if path in self.resumes:
            return self._stamp(path)
        if path.parent == self.app.home / FOLDER and re.fullmatch(
            r"[\w-]*(?:Resume|Cover_Note)_[\w-]*\d{4}-\d{2}-\d{2}(?:_\d+)?\.docx", path.name
        ):
            return self._stamp(path)
        return None

    @cached_property
    def applicant(self) -> str | None:
        try:
            return applications.revision(asdict(load_applicant(self.app.config)))
        except (HirejutsuError, OSError, TypeError, ValueError):
            return None

    def changes(self, job: Job, plan: dict, documents: dict | None = None) -> dict:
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
        if documents is None and job.id is not None:
            documents = self.app.store.document_stamps(job.id)
        if documents:
            current = [self.document_stamp(path) for path in documents]
            if None in current or current != list(documents.values()):
                changed["documents"] = current
        return changed


def _queue(check: PlanCheck, today: date | None, after: int):
    app = check.app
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
            changed = check.changes(job, plan, json.loads(row["document_stamps"] or "{}"))
            if changed:
                stage, reason = "changed", "plan_changed"
        item = {"id": job.id, "title": job.title, "company": job.company, "location": job.location,
                "remote": row["remote"], "portal": portal or "", "stage": stage, "reason": reason,
                "running": bool(row["running"]), "planned": row["stage"] is not None}
        if changed:
            item.update(changed=list(changed), revision=digest(changed))
        yield item


def queue_index(app: App, today: date | None, after: int = 0, *, check: PlanCheck | None = None) -> list[dict]:
    """Show an abandoned runner as interrupted without modifying a plan."""
    check = check or PlanCheck(app)
    rows = list(_queue(check, today, after))
    if any(row["running"] for row in rows):
        try:
            with applications.runner_lock(app.home):
                # The previous owner could have finished since the first read.
                rows = list(_queue(check, today, after))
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
    return _statuses(list(_queue(PlanCheck(app), None, after)))


def questions(app: App, after: int, rows: list[dict] | None = None):
    if rows is None:
        rows = statuses(app, after)
    changed = {row["job_id"] for row in rows if row["status"] == "changed"}
    for item in app.store.application_questions(after):
        if item["job_id"] not in changed:
            yield item


def stages(app: App, today: date, *, check: PlanCheck | None = None) -> tuple[dict, list]:
    index = queue_index(app, today, check=check)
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
    due_steps: dict
    drafts: dict | None
    searches: dict


def snapshot(app: App, now: datetime) -> Snapshot:
    from . import agent_tasks, saved_searches, writing

    check = PlanCheck(app)
    groups, rows = stages(app, now.date(), check=check)
    tasks, due_steps = agent_tasks.task_groups(app, now)
    pending = {item["job_id"]: item["questions"] for item in questions(app, 0, rows)}
    try:
        drafts = writing.ready_for_review(app) if pending else {}
    except (HirejutsuError, OSError):
        # A broken example bank should not hide unrelated jobs and reminders.
        drafts = None
    searches = {}
    for search in saved_searches.saved(app.store):
        matches = app.store.matching_ids(**search.filters(), now=now)
        if matches:
            searches[str(search.id)] = matches
    return Snapshot(now.date().isoformat(), check.profile_stamp(), groups, rows, tasks, pending, due_steps,
                    drafts, searches)
