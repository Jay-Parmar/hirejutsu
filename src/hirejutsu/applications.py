"""Prepare a saved job and run its application playbook without a model call."""

import hashlib
import json
import os
import time
from contextlib import ExitStack, contextmanager
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable

from . import ashby_application, board_application, greenhouse_application, lever_application, usage
from .app import App
from .applicant import Applicant, load_applicant
from .destinations import board_target, manual_destination, target_for
from .errors import HirejutsuError
from .fill import OutdatedDocuments, saved_link, tailored_for
from .fit import REQUIRED_WORDS, fits, resume_texts
from .forms import UPLOADS
from .form_fixture import load_pin
from .models import Job
from .resume import load_profile
from .store import DuplicateApplication
from .verified_application import Review
from .workday import load_settings

PORTALS = {
    "lever": lever_application, "greenhouse": greenhouse_application, "ashby": ashby_application,
    **dict.fromkeys(board_application.NAMES, board_application),
}


class ApplicationBlocked(Exception):
    """A condition an operator can resolve, identified by a stable reason."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def prepare(app: App, job_id: int) -> dict:
    """Save a deterministic plan for the current posting, applicant, and files."""
    job = eligible_job(app, job_id)
    stamps = {}
    plan, _ = make_plan(app, job, stamps)
    try:
        return app.store.prepare_application(job_id, plan, snapshot=posting_snapshot(job), document_stamps=stamps)
    except DuplicateApplication as exc:
        raise ApplicationBlocked("duplicate_application") from exc


def posting_snapshot(job: Job) -> dict:
    """Keep a short excerpt around the requirements for desktop review."""
    text = job.description
    heading = REQUIRED_WORDS.search(text)
    start = max(0, heading.start() - 240) if heading and len(text) > 4096 else 0
    snapshot = {key: getattr(job, key)[:180] for key in ("title", "company", "location")}
    snapshot["description"] = " ".join(text[start:start + 4096].split())
    return snapshot


def eligible_job(app: App, job_id: int) -> Job:
    job = app.store.get_job(job_id)
    if job is None:
        raise ApplicationBlocked("unknown_job")
    if job.closed_at is not None:
        raise ApplicationBlocked("posting_closed")
    if job.status not in ("new", "saved"):
        raise ApplicationBlocked("job_already_reviewed")
    destination = job_target(app, job)
    if destination and app.store.application_conflict(job_id, destination[1]):
        raise ApplicationBlocked("duplicate_application")
    return job


def form_target(app: App, link: str) -> tuple[str, str] | None:
    return target_for(link) or board_target(link, app.config.get("playbooks"))


def job_target(app: App, job: Job) -> tuple[str, str] | None:
    """Match the saved posting before choosing its application page."""
    try:
        link = saved_link(app.config, job)
        target = form_target(app, link)
        if target and target[0] == job.source and job.source in ("smartrecruiters", "workable"):
            # These feeds publish the posting ID in both the listing and the URL.
            _, posting = manual_destination(link)
            if posting.rstrip("/").rsplit("/", 1)[-1] != job.external_id:
                return None
        return target
    except (ValueError, HirejutsuError):
        return None


def browser_settings(app: App) -> dict:
    return {**load_settings(app.config), "playbooks": app.config.get("playbooks")}


def check_identity(portal: str, details: Applicant) -> None:
    split = portal in ("greenhouse", "smartrecruiters", "workable")
    if not details.name or not details.email or (split and not (details.first_name and details.last_name)):
        raise ApplicationBlocked("applicant_needs_name_and_email")


def make_plan(app: App, job: Job, stamps: dict | None = None) -> tuple[dict, Applicant]:
    destination = job_target(app, job)
    if destination is None:
        raise ApplicationBlocked("unsupported_portal")
    portal, url = destination
    details = load_applicant(app.config)
    check_identity(portal, details)
    try:
        applicant_revision = revision(asdict(details))
    except TypeError as exc:
        raise ApplicationBlocked("invalid_applicant_profile") from exc
    try:
        resume, letter = tailored_for(app.config, job, details)
    except OutdatedDocuments as exc:
        raise ApplicationBlocked("tailored_files_outdated") from exc
    if resume is None:
        profile = load_profile(app.config)
        versions = {
            path: content for path, content in resume_texts(app.config, profile, strict=False).items()
            if path.suffix.lower() in UPLOADS and path.is_file()
        }
        if not versions:
            raise ApplicationBlocked("no_uploadable_resume")
        resume = fits(job, versions, profile.skills)[0].path
    plan = {
        "version": 1,
        "job_key": job.key,
        "portal": portal,
        "url": url,
        "posting_revision": revision([job.company, job.title, job.location, job.description]),
        "applicant_revision": applicant_revision,
        "resume": attachment(resume, stamps),
        "cover_letter": attachment(letter, stamps) if letter else None,
    }
    return plan, details


def revision(data) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()


def file_stamp(info: os.stat_result) -> list[int]:
    return [info.st_size, info.st_mtime_ns, info.st_ino]


def attachment(path: Path, stamps: dict | None = None) -> dict:
    path = path.resolve()
    with path.open("rb") as source:
        before = file_stamp(os.fstat(source.fileno()))
        checksum = hashlib.sha256(source.read()).hexdigest()
        if before != file_stamp(os.fstat(source.fileno())):
            raise ApplicationBlocked("plan_changed")
    if stamps is not None:
        stamps[str(path)] = before
    return {"path": str(path), "sha256": checksum}


def stage_file(folder: Path, file: dict) -> Path:
    """Stage the exact bytes in the plan so later edits cannot change the upload."""
    source = Path(file["path"])
    contents = source.read_bytes()
    if hashlib.sha256(contents).hexdigest() != file["sha256"]:
        raise ApplicationBlocked("plan_changed")
    folder.mkdir()
    saved = folder / source.name
    saved.write_bytes(contents)
    return saved


@contextmanager
def runner_lock(home: Path):
    """The OS releases this lock even if the runner exits during review."""
    home.mkdir(parents=True, exist_ok=True)
    with (home / "application-runner.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ApplicationBlocked("runner_busy") from exc
        yield


def execute(app: App, job_id: int, handoff: Callable[[dict], None], *, dump_folder: Path | None = None) -> None:
    """Fill a prepared posting and publish its result while the window is open."""
    with runner_lock(app.home):
        app.store.recover_applications()
        eligible_job(app, job_id)
        record = app.store.application(job_id)
        if record is None:
            raise ApplicationBlocked("not_prepared")
        plan = record["plan"]
        if not app.store.claim_application(job_id, plan):
            raise ApplicationBlocked("plan_changed_or_unavailable")

        started = time.monotonic()
        first = True

        def publish(result: dict) -> None:
            nonlocal first
            app.store.finish_application(job_id, result)
            if first:
                usage.handoff(app.store, plan["portal"], result, time.monotonic() - started)
                first = False
            handoff(result)

        try:
            with ExitStack() as staged:
                try:
                    current, details = make_plan(app, eligible_job(app, job_id))
                    if plan != current:
                        raise ApplicationBlocked("plan_changed")
                    settings = browser_settings(app)
                    load_pin(settings, app.home, job_id)
                    if dump_folder:
                        settings["dump_folder"] = dump_folder
                    folder = Path(staged.enter_context(TemporaryDirectory(
                        prefix="hirejutsu-application-", ignore_cleanup_errors=True,
                    )))
                    resume = stage_file(folder / "resume", plan["resume"])
                    cover = plan["cover_letter"]
                    letter = stage_file(folder / "cover-letter", cover) if cover else None
                except ApplicationBlocked as exc:
                    publish({"status": "blocked", "reason": exc.reason})
                    return
                except HirejutsuError:
                    publish({"status": "blocked", "reason": "prepare_failed"})
                    return
                except OSError:
                    publish({"status": "blocked", "reason": "attachment_unavailable"})
                    return
                from .writing import apply_one

                session = Review(publish, lambda page: apply_one(app, job_id, page))
                PORTALS[plan["portal"]].run(settings, plan["url"], details, resume, letter, session)
        finally:
            app.store.release_application(job_id)
