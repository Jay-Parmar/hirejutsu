"""SQLite storage for jobs, daily picks and fetch history."""

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from itertools import groupby
from pathlib import Path, PureWindowsPath
from typing import Iterable, NamedTuple
from urllib.parse import urlsplit

from .destinations import manual_destination, posting_for, source_posting, target_for, target_url
from .errors import HirejutsuError
from .linkedin_details import with_details
from .models import Job, Match
from .salary import salary_bounds

APPLIED = ("applied", "interview", "offer", "rejected")
STATUSES = ("new", "saved", "applied", "interview", "offer", "rejected", "skipped")
# Jobs you are still going for. Their history notes it when their posting is taken down or comes back.
ACTIVE = ("saved", "applied", "interview")
AGE_WINDOWS = {"posted24": timedelta(days=1), "seen24": timedelta(days=1), "posted7": timedelta(days=7)}

JOB_FIELDS = (
    "source", "external_id", "title", "company", "url", "location", "remote", "description",
    "posted_at", "salary_min", "salary_max", "salary_currency", "salary_period",
    "employment_type", "department", "tags",
)

MIGRATIONS = [
    """
    CREATE TABLE jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT NOT NULL UNIQUE,
        source TEXT NOT NULL,
        external_id TEXT NOT NULL,
        title TEXT NOT NULL,
        company TEXT NOT NULL,
        url TEXT NOT NULL,
        location TEXT NOT NULL DEFAULT '',
        remote INTEGER,
        description TEXT NOT NULL DEFAULT '',
        posted_at TEXT,
        salary_min REAL,
        salary_max REAL,
        salary_currency TEXT NOT NULL DEFAULT '',
        salary_period TEXT NOT NULL DEFAULT '',
        employment_type TEXT NOT NULL DEFAULT '',
        department TEXT NOT NULL DEFAULT '',
        tags TEXT NOT NULL DEFAULT '[]',
        fingerprint TEXT NOT NULL,
        first_seen TEXT NOT NULL,
        last_seen TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'new',
        status_at TEXT,
        note TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX jobs_fingerprint ON jobs (fingerprint);
    CREATE INDEX jobs_last_seen ON jobs (last_seen);
    CREATE TABLE picks (
        day TEXT NOT NULL,
        job_id INTEGER NOT NULL REFERENCES jobs (id) ON DELETE CASCADE,
        rank INTEGER NOT NULL,
        score REAL NOT NULL,
        reasons TEXT NOT NULL DEFAULT '[]',
        PRIMARY KEY (day, job_id)
    );
    CREATE TABLE fetches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source TEXT NOT NULL,
        started_at TEXT NOT NULL,
        seconds REAL NOT NULL,
        found INTEGER NOT NULL,
        added INTEGER NOT NULL,
        error TEXT NOT NULL DEFAULT ''
    );
    """,
    """
    -- One row per status change or note. status is NULL for a note on its own.
    CREATE TABLE events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER NOT NULL REFERENCES jobs (id) ON DELETE CASCADE,
        status TEXT,
        at TEXT NOT NULL,
        note TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX events_job_id ON events (job_id);
    INSERT INTO events (job_id, status, at, note)
        SELECT id, status, status_at, note FROM jobs WHERE status_at IS NOT NULL;
    """,
    """
    CREATE TABLE ai_scores (
        job_id INTEGER NOT NULL REFERENCES jobs (id) ON DELETE CASCADE,
        model TEXT NOT NULL,
        resume_hash TEXT NOT NULL,
        score REAL NOT NULL,
        reason TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (job_id, model, resume_hash)
    );
    """,
    """
    -- When a career page that lists every job stopped listing it. NULL while it is listed.
    ALTER TABLE jobs ADD COLUMN closed_at TEXT;
    """,
    """
    -- Jobs that hirejutsu watch alerted on, so none is alerted twice.
    CREATE TABLE alerts (
        job_id INTEGER PRIMARY KEY REFERENCES jobs (id) ON DELETE CASCADE,
        at TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS application_plans (
        job_id INTEGER PRIMARY KEY REFERENCES jobs (id) ON DELETE CASCADE,
        plan TEXT NOT NULL,
        result TEXT NOT NULL,
        running INTEGER NOT NULL DEFAULT 0 CHECK (running IN (0, 1))
    );
    CREATE UNIQUE INDEX IF NOT EXISTS one_application_runner ON application_plans (running) WHERE running = 1;
    """,
    """
    CREATE TABLE ai_replies (
        job_id INTEGER NOT NULL REFERENCES jobs (id) ON DELETE CASCADE,
        task TEXT NOT NULL,
        input_hash TEXT NOT NULL,
        reply TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (job_id, task)
    );
    CREATE INDEX ai_replies_created_at ON ai_replies (created_at);
    """,
    """
    CREATE TABLE model_usage (
        day TEXT NOT NULL, task TEXT NOT NULL,
        calls INTEGER NOT NULL, failed INTEGER NOT NULL, reused INTEGER NOT NULL,
        input_chars INTEGER NOT NULL, metered INTEGER NOT NULL,
        input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL,
        PRIMARY KEY (day, task)
    );
    """,
    """
    CREATE TABLE form_usage (
        day TEXT NOT NULL, portal TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL,
        attempts INTEGER NOT NULL, seconds REAL NOT NULL,
        PRIMARY KEY (day, portal, status, reason)
    );
    """,
    """
    CREATE INDEX fetches_source_started ON fetches (source, started_at);
    """,
    """
    CREATE TABLE job_details (
        job_id INTEGER PRIMARY KEY REFERENCES jobs (id) ON DELETE CASCADE,
        listing_revision TEXT NOT NULL,
        checked_at TEXT NOT NULL
    );
    """,
    """
    ALTER TABLE fetches ADD COLUMN outcome TEXT NOT NULL DEFAULT 'ok';
    -- Older logs shared one column for failures and partial results.
    UPDATE fetches SET outcome = CASE WHEN found > 0 THEN 'partial' ELSE 'unknown' END WHERE error <> '';
    CREATE INDEX complete_fetches ON fetches (source, id) WHERE outcome = 'ok';
    CREATE INDEX usable_fetches ON fetches (started_at) WHERE outcome IN ('ok', 'partial');
    """,
    """
    CREATE TABLE application_receipts (
        event_id INTEGER PRIMARY KEY REFERENCES events (id) ON DELETE CASCADE,
        job_key TEXT NOT NULL,
        channel TEXT NOT NULL,
        url TEXT NOT NULL,
        attachments TEXT NOT NULL,
        confirmed INTEGER NOT NULL CHECK (confirmed IN (0, 1))
    );
    """,
    """
    ALTER TABLE application_plans ADD COLUMN session INTEGER NOT NULL DEFAULT 0;
    CREATE TABLE writing_drafts (
        job_id INTEGER NOT NULL REFERENCES application_plans (job_id) ON DELETE CASCADE,
        field TEXT NOT NULL,
        revision TEXT NOT NULL,
        body TEXT NOT NULL,
        evidence TEXT NOT NULL,
        approved INTEGER NOT NULL CHECK (approved IN (0, 1)),
        PRIMARY KEY (job_id, field)
    );
    CREATE TRIGGER clear_approvals AFTER UPDATE OF running ON application_plans
    BEGIN
        UPDATE writing_drafts SET approved = 0 WHERE job_id = NEW.job_id AND approved = 1;
    END;
    CREATE TRIGGER reset_writing AFTER UPDATE OF plan ON application_plans
    BEGIN
        DELETE FROM writing_drafts WHERE job_id = NEW.job_id;
    END;
    CREATE TRIGGER finish_writing AFTER UPDATE OF status ON jobs
    WHEN NEW.status NOT IN ('new', 'saved')
    BEGIN
        DELETE FROM writing_drafts WHERE job_id = NEW.id;
    END;
    """,
    """
    CREATE TABLE prepared_postings (
        job_id INTEGER PRIMARY KEY REFERENCES application_plans (job_id) ON DELETE CASCADE,
        revision TEXT NOT NULL,
        snapshot TEXT NOT NULL
    );
    """,
    """
    -- Date ranges and newest-first pages can skip old postings and their descriptions.
    CREATE INDEX jobs_first_seen ON jobs (first_seen);
    CREATE INDEX jobs_posted_at ON jobs (posted_at);
    """,
    """
    CREATE TABLE status_undo (
        job_id INTEGER PRIMARY KEY REFERENCES jobs (id) ON DELETE CASCADE,
        event_id INTEGER NOT NULL REFERENCES events (id) ON DELETE CASCADE,
        status TEXT NOT NULL,
        status_at TEXT,
        note TEXT NOT NULL
    );
    CREATE TRIGGER expire_undo AFTER INSERT ON events
    BEGIN
        DELETE FROM status_undo WHERE job_id = NEW.job_id;
    END;
    """,
    """
    ALTER TABLE application_plans ADD COLUMN document_stamps TEXT;
    """,
    """
    ALTER TABLE writing_drafts ADD COLUMN answer_revision TEXT;
    """,
    """
    CREATE TABLE writing_claims (
        job_id INTEGER NOT NULL REFERENCES application_plans (job_id) ON DELETE CASCADE,
        field TEXT NOT NULL,
        revision TEXT NOT NULL,
        claim_digest TEXT NOT NULL,
        expires INTEGER NOT NULL,
        PRIMARY KEY (job_id, field)
    );
    CREATE TRIGGER reset_claims AFTER UPDATE OF session, plan ON application_plans
    BEGIN
        DELETE FROM writing_claims WHERE job_id = NEW.job_id;
    END;
    """,
    """
    CREATE TABLE writing_contexts (
        job_id INTEGER PRIMARY KEY REFERENCES application_plans (job_id) ON DELETE CASCADE,
        revision TEXT NOT NULL,
        context TEXT NOT NULL CHECK (json_valid(context))
    );
    CREATE TRIGGER finish_writing_context AFTER UPDATE OF status ON jobs
    WHEN NEW.status NOT IN ('new', 'saved')
    BEGIN
        DELETE FROM writing_claims WHERE job_id = NEW.id;
        DELETE FROM writing_contexts WHERE job_id = NEW.id;
    END;
    """,
    """
    CREATE TABLE writing_memory (
        prompt_key TEXT PRIMARY KEY,
        answer_revision TEXT NOT NULL,
        answer TEXT NOT NULL,
        units INTEGER NOT NULL CHECK (units BETWEEN 1 AND 4000)
    );
    """,
    """
    CREATE TABLE saved_searches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE,
        query TEXT NOT NULL,
        status TEXT NOT NULL,
        age TEXT NOT NULL,
        remote_only INTEGER NOT NULL,
        open_only INTEGER NOT NULL,
        seen INTEGER NOT NULL
    );
    """,
    """
    CREATE TABLE followup_actions (
        event_id INTEGER PRIMARY KEY REFERENCES events (id) ON DELETE CASCADE,
        origin_id INTEGER NOT NULL REFERENCES events (id) ON DELETE CASCADE,
        recipient INTEGER NOT NULL CHECK (recipient >= 0),
        action TEXT NOT NULL CHECK (action IN ('done', 'reply', 'snooze')),
        until TEXT,
        CHECK ((action = 'snooze') = (until IS NOT NULL))
    );
    CREATE INDEX followup_origin ON followup_actions (origin_id);
    """,
    """
    CREATE TABLE interview_rounds (
        event_id INTEGER PRIMARY KEY REFERENCES events (id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        starts_at TEXT NOT NULL,
        note TEXT NOT NULL,
        cancelled_by INTEGER REFERENCES events (id) ON DELETE SET NULL
    );
    CREATE INDEX interviews_due ON interview_rounds (starts_at) WHERE cancelled_by IS NULL;
    """,
    """
    CREATE TRIGGER reset_writing_context AFTER UPDATE OF plan ON application_plans
    BEGIN
        DELETE FROM writing_contexts WHERE job_id = NEW.job_id;
    END;
    """,
]


_FILLING = json.dumps({"status": "filling"})
_INTERRUPTED = json.dumps({"status": "needs_user", "reason": "interrupted"})


def _to_text(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _to_datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _migration_statements(script: str) -> Iterable[str]:
    """Split trusted migration SQL at complete statements so it runs inside our transaction."""
    start = 0
    for end, character in enumerate(script, start=1):
        if character == ";" and sqlite3.complete_statement(script[start:end]):
            yield script[start:end]
            start = end
    if script[start:].strip():
        yield script[start:]


def _place(location: str | None) -> str:
    """A location in lower case letters and digits only, so spacing and punctuation do not matter."""
    return re.sub(r"[^a-z0-9]+", "", (location or "").lower())


# When an earlier copy of a reposted job was first seen: same source, company, title and place, taken down
# before this one appeared and first seen at most 90 days before it. Only career pages that list every job
# close their jobs, as elsewhere a job can drop out of a fetch while it is still open.
FIRST_COPY = """
    SELECT MIN(earlier.first_seen) FROM jobs AS earlier
    WHERE earlier.fingerprint = jobs.fingerprint AND earlier.source = jobs.source
      AND earlier.closed_at IS NOT NULL AND earlier.last_seen < jobs.first_seen
      AND place(earlier.location) = place(jobs.location)
      AND julianday(earlier.first_seen) >= julianday(jobs.first_seen) - 90
"""
SELECT_JOBS = f"SELECT *, ({FIRST_COPY}) AS first_copy FROM jobs"


class DuplicateApplication(HirejutsuError):
    """Another saved record owns this application."""


class FollowupEvent(NamedTuple):
    """A history entry with its stable ID and any recipient action."""

    status: str | None
    at: datetime
    note: str
    id: int
    origin_id: int | None = None
    recipient: int | None = None
    action: str | None = None
    until: date | None = None


def _same_role(saved: Job, posting: Job) -> bool:
    return (saved.title.casefold().split() == posting.title.casefold().split()
            and saved.company.casefold().split() == posting.company.casefold().split())


def current_attempt(history: list) -> list:
    """Keep the current application and the notes leading up to it."""
    start, applied = 0, False
    for index, (status, *_) in enumerate(history):
        if status == "skipped" or (applied and status in ("new", "saved")):
            start, applied = index, False
        elif status in APPLIED:
            if applied and status == "applied":
                start = index
            applied = True
    return history[start:]


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.create_function("place", 1, _place, deterministic=True)
        try:
            self._migrate()
        except BaseException:
            self.conn.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        self.conn.close()

    def _migrate(self) -> None:
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if version >= len(MIGRATIONS):
            return
        with self.conn:
            # Recheck under the write lock. Another app may have upgraded the same home while we waited.
            self.conn.execute("BEGIN IMMEDIATE")
            version = self.conn.execute("PRAGMA user_version").fetchone()[0]
            for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
                for statement in _migration_statements(script):
                    self.conn.execute(statement)
                self.conn.execute(f"PRAGMA user_version = {number}")

    @contextmanager
    def _write(self):
        """Join an open transaction or reserve the next write before reading."""
        if self.conn.in_transaction:
            yield
            return
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            yield

    @contextmanager
    def refresh(self, source: str, started_at: datetime):
        """Save one source snapshot only if no newer refresh has finished."""
        with self._write():
            newer = self.conn.execute(
                "SELECT 1 FROM fetches WHERE source = ? AND started_at > ? LIMIT 1", (source, _to_text(started_at))
            ).fetchone()
            yield newer is None

    def _posting_conflicts(self, jobs: list[Job], *, fetched: bool = False) -> set[str]:
        """Check fill targets on import and all provider IDs on automatic refresh."""
        identity = source_posting if fetched else target_url
        targets, conflicts = {}, set()
        for job in jobs:
            url = identity(job.url, job.source)
            if url and targets.setdefault(job.key, url) != url:
                conflicts.add(job.key)
        keys = list(targets)
        for start in range(0, len(keys), 500):
            batch = keys[start:start + 500]
            slots = ", ".join("?" for _ in batch)
            for row in self.conn.execute(f"SELECT key, source, url FROM jobs WHERE key IN ({slots})", batch):
                saved = identity(row["url"], row["source"])
                if saved and targets[row["key"]] != saved:
                    conflicts.add(row["key"])
        return conflicts

    def upsert_jobs(self, jobs: Iterable[Job], seen_at: datetime) -> int:
        """Insert new jobs and refresh known ones. Returns how many were new."""
        jobs = list(jobs)
        with self._write():
            if self._posting_conflicts(jobs):
                raise HirejutsuError("Cannot save conflicting posting IDs.")
            return self._save_jobs(self._refresh_summaries(jobs, seen_at), seen_at)

    def save_fetched(self, jobs: list[Job], seen_at: datetime) -> tuple[list[Job], int, set[str]]:
        """Keep the last copy of each job unless its ID points to two different postings."""
        with self._write():
            skipped = self._posting_conflicts(jobs, fetched=True)
            unique = {job.key: job for job in self._refresh_summaries(jobs, seen_at) if job.key not in skipped}
            return list(unique.values()), self._save_jobs(unique.values(), seen_at), skipped

    def _refresh_summaries(self, jobs: list[Job], seen_at: datetime) -> Iterable[Job]:
        """An earlier search in this batch may have fetched the full posting."""
        recent = {}
        if any(job.source == "linkedin" and not job.description.strip() for job in jobs):
            recent = self.recent_details("linkedin", seen_at - timedelta(hours=24))
        batch = {}
        for job in jobs:
            if job.source == "linkedin":
                previous = batch.get(job.key) or recent.get(job.key, (None, None))[0]
                job = with_details(job, previous)
                batch[job.key] = job
            yield job

    def _save_jobs(self, jobs: Iterable[Job], seen_at: datetime) -> int:
        seen = _to_text(seen_at)
        added = 0
        for job in jobs:
            values = self._job_values(job)
            cursor = self.conn.execute(
                f"UPDATE jobs SET {', '.join(f'{name} = ?' for name in values)}, last_seen = ? WHERE key = ?",
                [*values.values(), seen, job.key],
            )
            if not cursor.rowcount:
                self.conn.execute(
                    f"INSERT INTO jobs (key, {', '.join(values)}, first_seen, last_seen) "
                    f"VALUES (?, {', '.join('?' for _ in values)}, ?, ?)",
                    [job.key, *values.values(), seen, seen],
                )
                added += 1
            if job.detail_revision and job.description:
                self.conn.execute(
                    "INSERT OR REPLACE INTO job_details (job_id, listing_revision, checked_at) "
                    "SELECT id, ?, ? FROM jobs WHERE key = ?", (job.detail_revision, seen, job.key),
                )
        return added

    def recent_details(self, source: str, since: datetime) -> dict[str, tuple[Job, str]]:
        """Before detail tracking, first seen is the only safe lower bound on freshness."""
        rows = self.conn.execute(
            """
            SELECT jobs.*, listing_revision FROM jobs LEFT JOIN job_details ON job_id = jobs.id
            WHERE source = ? AND description <> '' AND closed_at IS NULL AND COALESCE(checked_at, first_seen) > ?
            """,
            (source, _to_text(since)),
        )
        return {row["key"]: (self._row_to_job(row), row["listing_revision"]) for row in rows}

    def record_listings(
        self, source: str, listings: dict[str, set[str]], seen_at: datetime, *, skipped: set[str] | None = None
    ) -> list[Job]:
        """Refresh the jobs a source still lists and close the ones taken down. Returns the jobs closed now."""
        with self._write():
            return self._update_listings(source, listings, seen_at, skipped or set())

    def _update_listings(
        self, source: str, listings: dict[str, set[str]], seen_at: datetime, skipped: set[str]
    ) -> list[Job]:
        # listings has the keys of every job on the boards that loaded, by company name. Jobs of other
        # companies are left alone, as their board may have failed.
        seen = _to_text(seen_at)
        listed = set().union(*listings.values()) - skipped
        rows = self.conn.execute(
            "SELECT id, key, company, status, closed_at FROM jobs WHERE source = ?", (source,)
        ).fetchall()
        gone = [
            row for row in rows
            if row["key"] not in skipped and not row["closed_at"]
            and row["company"] in listings and row["key"] not in listings[row["company"]]
        ]
        back = [row for row in rows if row["closed_at"] and row["key"] in listed]
        notes = [(row, "Posting closed") for row in gone] + [(row, "Posting reopened") for row in back]
        self.conn.executemany(
            "UPDATE jobs SET last_seen = ?, closed_at = NULL WHERE key = ?", [(seen, key) for key in listed]
        )
        self.conn.executemany("UPDATE jobs SET closed_at = ? WHERE id = ?", [(seen, row["id"]) for row in gone])
        self.conn.executemany(
            "INSERT INTO events (job_id, at, note) VALUES (?, ?, ?)",
            [(row["id"], seen, note) for row, note in notes if row["status"] in ACTIVE],
        )
        return [self.get_job(row["id"]) for row in gone]

    @staticmethod
    def _job_values(job: Job) -> dict:
        values = {name: getattr(job, name) for name in JOB_FIELDS}
        values["salary_min"], values["salary_max"] = salary_bounds(job.salary_min, job.salary_max)
        values["posted_at"] = _to_text(job.posted_at)
        values["remote"] = None if job.remote is None else int(job.remote)
        values["tags"] = json.dumps(job.tags)
        values["fingerprint"] = job.fingerprint
        return values

    @staticmethod
    def _row_to_job(row: sqlite3.Row) -> Job:
        values = {name: row[name] for name in JOB_FIELDS}
        values["posted_at"] = _to_datetime(row["posted_at"])
        values["remote"] = None if row["remote"] is None else bool(row["remote"])
        values["tags"] = json.loads(row["tags"])
        first_seen = _to_datetime(row["first_seen"])
        # Only jobs loaded with SELECT_JOBS know about earlier copies.
        first_copy = _to_datetime(row["first_copy"]) if "first_copy" in row.keys() else None
        return Job(
            **values,
            id=row["id"],
            status=row["status"],
            status_at=_to_datetime(row["status_at"]),
            note=row["note"],
            first_seen=first_seen,
            last_seen=_to_datetime(row["last_seen"]),
            closed_at=_to_datetime(row["closed_at"]),
            listed_since=first_copy or first_seen,
        )

    def get_job(self, job_id: int) -> Job | None:
        row = self.conn.execute(f"{SELECT_JOBS} WHERE id = ?", (job_id,)).fetchone()
        return self._row_to_job(row) if row else None

    def find_jobs(self, statuses: Iterable[str] | None = None, seen_since: datetime | None = None) -> list[Job]:
        query = f"{SELECT_JOBS} WHERE 1 = 1"
        params: list = []
        if statuses is not None:
            statuses = list(statuses)
            query += f" AND status IN ({', '.join('?' for _ in statuses)})"
            params += statuses
        if seen_since is not None:
            query += " AND last_seen >= ?"
            params.append(_to_text(seen_since))
        rows = self.conn.execute(query + " ORDER BY id", params).fetchall()
        return [self._row_to_job(row) for row in rows]

    def _job_filter(
        self, query: str, status: str, *,
        age: str = "", now: datetime | None = None,
        remote_only: bool = False, open_only: bool = False,
        since_id: int = 0, through_id: int | None = None,
    ) -> tuple[str, list, str]:
        where = " FROM jobs WHERE 1 = 1"
        params = []
        timestamp = "posted_at" if age.startswith("posted") else "first_seen"
        if since_id:
            where += " AND id > ?"
            params.append(since_id)
        if through_id is not None:
            where += " AND id <= ?"
            params.append(through_id)
        if age:
            now = now or datetime.now(timezone.utc)
            # Timestamps and bounds are stored in UTC. BETWEEN also excludes missing dates.
            where += f" AND {timestamp} BETWEEN ? AND ?"
            params.extend((_to_text(now - AGE_WINDOWS[age]), _to_text(now)))
        if remote_only:
            where += " AND remote = 1"
        if open_only:
            where += " AND closed_at IS NULL"
        if status:
            where += " AND status = ?"
            params.append(status)
        query = query.strip()
        if re.fullmatch(r"#[0-9]+", query):
            where += " AND id = ?"
            params.append(query[1:])
        elif query:
            words = query.lower().split()

            def matches(title, company, location, remote):
                # SQLite lower() only handles ASCII.
                place = location or ("Remote" if remote else "")
                text = f"{title} {company} {place}".lower()
                return all(word in text for word in words)

            self.conn.create_function("matches_job", 4, matches, deterministic=True)
            where += " AND matches_job(title, company, location, remote)"

        return where, params, timestamp

    def match_summary(self, **filters) -> tuple[int, int]:
        """Count matches and capture the newest discovery in the same query."""
        where, params, _ = self._job_filter(**filters)
        count, latest = self.conn.execute("SELECT COUNT(*), COALESCE(MAX(id), 0)" + where, params).fetchone()
        return count, latest

    def matching_ids(self, **filters) -> list[int]:
        """Read saved search membership without loading the postings."""
        where, params, _ = self._job_filter(**filters)
        return [row[0] for row in self.conn.execute("SELECT id" + where + " ORDER BY id", params)]

    def search_jobs(self, query: str, status: str, **options) -> tuple[list[Job], int | None]:
        """Find jobs, optionally skipping the count for agent lookups."""
        jobs, total, _ = self.search_window(query, status, **options)
        return jobs, total

    def search_window(
        self, query: str, status: str, *, limit: int, offset: int,
        after: tuple[datetime | None, int] | None = None,
        before: tuple[datetime, int] | None = None, count: bool = True, **filters,
    ) -> tuple[list[Job], int | None, int]:
        """Return a window, its total and the number of matches ahead of it."""
        where, params, timestamp = self._job_filter(query, status, **filters)
        cursor = before or after
        boundary, values = "", []
        start, total = offset, None
        if cursor and cursor[0] is not None:
            op = ">" if before else "<"
            boundary = f"({timestamp}, id) {op} (?, ?)"
            values = [_to_text(cursor[0]), cursor[1]]
            offset = 0
        if count and boundary:
            total, available = self.conn.execute(
                f"SELECT COUNT(*), COUNT(CASE WHEN {boundary} THEN 1 END)" + where, [*values, *params]
            ).fetchone()
            start = max(0, available - limit) if before else total - available
        elif count:
            total = self.conn.execute("SELECT COUNT(*)" + where, params).fetchone()[0]
            if offset >= total:
                return [], total, offset
        if boundary:
            where += " AND " + boundary
            params.extend(values)
        direction = "ASC" if before else "DESC"
        rows = self.conn.execute(
            "SELECT id, source, external_id, title, company, url, location, remote, status, status_at, "
            "note, first_seen, posted_at, closed_at" + where
            + f" ORDER BY {timestamp} {direction}, id {direction} LIMIT ? OFFSET ?",
            [*params, limit, offset],
        )
        jobs = []
        for row in rows:
            values = dict(row)
            for name in ("status_at", "first_seen", "posted_at", "closed_at"):
                values[name] = _to_datetime(row[name])
            values["remote"] = None if row["remote"] is None else bool(row["remote"])
            jobs.append(Job(**values))
        if before:
            jobs.reverse()
        return jobs, total, start

    def workday_links(self) -> Iterable[tuple[int, str]]:
        """Look up possible Workday aliases without loading every saved description into memory."""
        for row in self.conn.execute("""
            SELECT id, url FROM jobs WHERE url LIKE '%.myworkday%.com/%'
            UNION ALL
            SELECT e.job_id, r.url FROM application_receipts r JOIN events e ON e.id = r.event_id
            WHERE r.url LIKE '%.myworkday%.com/%'
        """):
            yield row[0], row[1]

    def application_matches(self, url: str) -> list[Job]:
        """Match known hosted aliases, otherwise require the exact URL, including any job ID in the query."""
        query = """
            SELECT id, url FROM (
                SELECT id, url FROM jobs
                UNION ALL
                SELECT e.job_id, r.url FROM application_receipts r JOIN events e ON r.event_id = e.id
            )
        """
        if target := target_for(url) or manual_destination(url):
            # A posting path is common to every hosted alias. Verify the full destination, including region,
            # only for those candidates. instr treats URL characters like % and _ literally.
            path = re.sub(r"/(?:apply|application)$", "", urlsplit(target[1]).path.rstrip("/"))
            rows = self.conn.execute(query + " WHERE instr(url, ?) > 0", (path,))
            ids = {job_id for job_id, link in rows if posting_for(link) == target}
        elif (posting := posting_for(url)) and posting[0] == "workday":
            ids = {job_id for job_id, link in self.workday_links() if posting_for(link) == posting}
        elif posting and posting[0] == "linkedin":
            rows = self.conn.execute(query + " WHERE url LIKE '%linkedin.com/jobs/%'")
            ids = {job_id for job_id, link in rows if posting_for(link) == posting}
        else:
            rows = self.conn.execute(query + " WHERE url = ?", (url,))
            ids = {job_id for job_id, _ in rows}
        return [self.get_job(job_id) for job_id in sorted(ids)]

    def prior_application(self, url: str) -> int | None:
        """Find the saved job with application history for this posting."""
        return next((job.id for job in self.application_matches(url) if self._has_application(job)), None)

    def _has_application(self, job: Job) -> bool:
        return job.status in APPLIED or any(status in APPLIED for status, _, _ in self.history(job.id))

    def record_application(self, posting: Job, note: str | None = None, *, applied_at: datetime | None = None,
                           channel: str = "manual", expected_id: int | None = None) -> tuple[Job, bool]:
        """Record a first application by URL once, even if two commands run at the same time."""
        with self._write():
            matches = self.application_matches(posting.url)
            if expected_id is not None:
                selected = next((job for job in matches if job.id == expected_id), None)
                if not selected or selected.closed_at or selected.url != posting.url or not _same_role(selected, posting):
                    raise HirejutsuError("This job changed. Reopen it before logging your application.")
            if matches and not any(_same_role(saved, posting) for saved in matches):
                raise HirejutsuError(f"The title or company differs. Check job {matches[0].id} before marking it by ID.")
            for job in matches:
                # A receipt still identifies the posting after a source changes its URL or a user resets it.
                if self._has_application(job):
                    return job, False
            if expected_id is not None:
                matches = [selected]
            if len(matches) > 1:
                ids = ", ".join(str(job.id) for job in matches)
                raise DuplicateApplication(f"Several jobs match the link ({ids}). Mark the right job applied by ID.")
            now = datetime.now(timezone.utc)
            if matches:
                job = matches[0]
                if job.status not in ("new", "saved"):
                    raise HirejutsuError(f"Job {job.id} is {job.status}. Mark it applied by ID to change it.")
                plan = self.application(job.id)
                if plan and plan["running"]:
                    raise HirejutsuError(f"Application {job.id} is still running.")
                job_id = job.id
            else:
                if not self.upsert_jobs([posting], now):
                    raise HirejutsuError("This job ID already belongs to a different posting.")
                job_id = self.conn.execute("SELECT id FROM jobs WHERE key = ?", (posting.key,)).fetchone()[0]
            if self.application_conflict(job_id, posting.url):
                raise DuplicateApplication("This posting is already tracked under another job.")
            self.set_status(job_id, "applied", note, at=applied_at or now, channel=channel)
            return self.get_job(job_id), True

    def record_assisted_application(self, expected: Job) -> bool:
        """Mark a reviewed posting once if it is still open and unchanged."""
        with self._write():
            job = self.get_job(expected.id)
            if job != expected or job.closed_at or job.status not in ("new", "saved") or self._has_application(job):
                return False
            self.set_status(job.id, "applied")
            return True

    def set_status(self, job_id: int, status: str, note: str | None = None, at: datetime | None = None,
                   *, confirm_plan: dict | None = None, channel: str | None = None,
                   undoable: bool = False) -> int:
        if status not in STATUSES:
            raise HirejutsuError(f"Unknown status '{status}'. Use one of: {', '.join(STATUSES)}")
        if confirm_plan is not None and status != "applied":
            raise HirejutsuError("Confirm documents only when recording a submission.")
        if undoable and (confirm_plan is not None or status not in ("saved", "skipped", "applied")):
            raise HirejutsuError("Only a Today action can be undone.")
        condition = " AND status IN ('new', 'saved')" if confirm_plan is not None else ""
        with self._write():
            prior = self.conn.execute(
                "SELECT status, status_at, note FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
            # A dated entry can describe a later attempt. An immediate repeat is usually a second click.
            if prior and status == prior["status"] == "applied" and confirm_plan is None and at is None:
                raise DuplicateApplication(f"Job {job_id} is already applied. Reset it before recording a new attempt.")
            if prior and prior["status"] not in ("new", "saved") and status in ("new", "saved"):
                self._reset_review(job_id)
            at = _to_text(at or datetime.now(timezone.utc))
            cursor = self.conn.execute(
                "UPDATE jobs SET status = ?, status_at = ?, note = COALESCE(?, note) WHERE id = ?" + condition,
                (status, at, note, job_id),
            )
            if not cursor.rowcount:
                if confirm_plan is not None:
                    raise HirejutsuError("Only an open application can be confirmed.")
                raise HirejutsuError(f"No job with id {job_id}")
            event = self.conn.execute(
                "INSERT INTO events (job_id, status, at, note) VALUES (?, ?, ?, ?)",
                (job_id, status, at, note or ""),
            )
            if status == "applied":
                self._save_receipt(job_id, event.lastrowid, confirm_plan, channel)
            if undoable:
                self.conn.execute(
                    "INSERT INTO status_undo (job_id, event_id, status, status_at, note) VALUES (?, ?, ?, ?, ?)",
                    (job_id, event.lastrowid, *prior),
                )
            return event.lastrowid

    def _reset_review(self, job_id: int) -> None:
        """Keep the plan and past receipts but require a fresh review for another attempt."""
        record = self.application(job_id)
        if record and record["running"]:
            raise HirejutsuError(f"Application {job_id} is still running.")
        if record and record["result"]["status"] in ("ready_for_review", "needs_input"):
            self.conn.execute(
                "UPDATE application_plans SET result = ? WHERE job_id = ?",
                (json.dumps({"status": "prepared"}), job_id),
            )

    def undo_status(self, job_id: int, event_id: int) -> str | None:
        """Undo the latest Today action and its receipt, if no newer event replaced it."""
        with self._write():
            prior = self.conn.execute(
                "SELECT status, status_at, note FROM status_undo WHERE job_id = ? AND event_id = ?",
                (job_id, event_id),
            ).fetchone()
            if not prior:
                return None
            self.conn.execute("UPDATE jobs SET status = ?, status_at = ?, note = ? WHERE id = ?", (*prior, job_id))
            self.conn.execute("DELETE FROM events WHERE id = ? AND job_id = ?", (event_id, job_id))
            return prior["status"]

    def _save_receipt(self, job_id: int, event_id: int, confirm_plan: dict | None, channel: str | None) -> None:
        """Snapshot the posting and file references in the same transaction as the status."""
        job = self.conn.execute("SELECT key, source, url FROM jobs WHERE id = ?", (job_id,)).fetchone()
        record = self.application(job_id)
        plan = record["plan"] if record and record["plan"].get("job_key") == job["key"] else {}
        attachments = {}
        for kind in ("resume", "cover_letter"):
            file = plan.get(kind)
            if isinstance(file, dict) and file.get("path") and re.fullmatch("[0-9a-f]{64}", file.get("sha256") or ""):
                attachments[kind] = {"name": PureWindowsPath(file["path"]).name, "sha256": file["sha256"]}
        confirmed = confirm_plan is not None
        if confirmed:
            missing = "resume" not in attachments or (plan.get("cover_letter") and "cover_letter" not in attachments)
            if not record or not plan or plan != confirm_plan or missing:
                raise HirejutsuError("The plan changed. Check the application again.")
            if record["running"] or record["result"]["status"] not in ("ready_for_review", "needs_input"):
                raise HirejutsuError("Finish reviewing the form and close its window before confirming the files.")
        url = plan.get("url", job["url"]) if confirmed else job["url"]
        if posting_for(url):
            for other in self.application_matches(url):
                if other.id != job_id and self._has_application(other):
                    raise DuplicateApplication(f"This application is already recorded under job {other.id}.")
        self.conn.execute(
            """
            INSERT INTO application_receipts (event_id, job_key, channel, url, attachments, confirmed)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (event_id, job["key"], plan.get("portal", job["source"]) if confirmed else channel or job["source"],
             url, json.dumps(attachments), confirmed),
        )

    def receipts(self, job_id: int) -> list[dict]:
        """Each application in order, including earlier attempts without a file record."""
        rows = self.conn.execute(
            """
            SELECT e.at, r.job_key, r.channel, r.url, r.attachments, r.confirmed
            FROM events e LEFT JOIN application_receipts r ON r.event_id = e.id
            WHERE e.job_id = ? AND e.status = 'applied' ORDER BY e.at, e.id
            """, (job_id,)
        )
        return [
            {"job_id": job_id, "attempt": number, "at": _to_datetime(row["at"]), "job_key": row["job_key"],
             "channel": row["channel"], "url": row["url"], "confirmed": bool(row["confirmed"]),
             "attachments": json.loads(row["attachments"] or "{}")}
            for number, row in enumerate(rows, 1)
        ]

    def add_note(self, job_id: int, note: str, at: datetime | None = None) -> int:
        """Note something about a job without changing its status."""
        at = _to_text(at or datetime.now(timezone.utc))
        with self._write():
            cursor = self.conn.execute("UPDATE jobs SET note = ? WHERE id = ?", (note, job_id))
            if not cursor.rowcount:
                raise HirejutsuError(f"No job with id {job_id}")
            return self.conn.execute(
                "INSERT INTO events (job_id, at, note) VALUES (?, ?, ?)", (job_id, at, note)
            ).lastrowid

    def followup_events(self, job_id: int | None = None) -> dict[int, list[FollowupEvent]]:
        """Read follow-up history for one job or for the daily list."""
        sql = """
            SELECT e.job_id, e.status, e.at, e.note, e.id, a.origin_id, a.recipient, a.action, a.until
            FROM events e LEFT JOIN followup_actions a ON a.event_id = e.id
        """
        if job_id is not None:
            sql += " WHERE e.job_id = ?"
        found = {}
        for row in self.conn.execute(sql + " ORDER BY e.id", () if job_id is None else (job_id,)):
            found.setdefault(row["job_id"], []).append(FollowupEvent(
                row["status"], _to_datetime(row["at"]), row["note"], row["id"], row["origin_id"],
                row["recipient"], row["action"], date.fromisoformat(row["until"]) if row["until"] else None,
            ))
        return found

    def add_followup_note(self, job_id: int, note: str, at: datetime, origin_id: int, recipient: int,
                          action: str, until: date | None) -> None:
        """Save the visible note and its target together."""
        with self._write():
            event_id = self.add_note(job_id, note, at)
            self.conn.execute(
                "INSERT INTO followup_actions (event_id, origin_id, recipient, action, until) VALUES (?, ?, ?, ?, ?)",
                (event_id, origin_id, recipient, action, until.isoformat() if until else None),
            )

    def history(self, job_id: int) -> list[tuple[str | None, datetime, str]]:
        """Changes in entry order. A backfilled application can predate the save that led to it."""
        rows = self.conn.execute(
            "SELECT status, at, note FROM events WHERE job_id = ? ORDER BY id", (job_id,)
        ).fetchall()
        return [(row["status"], _to_datetime(row["at"]), row["note"]) for row in rows]

    def histories(self) -> dict[int, list[tuple[str | None, datetime, str]]]:
        """The history of every job that has one, by job id."""
        found: dict[int, list] = {}
        for row in self.conn.execute("SELECT job_id, status, at, note FROM events ORDER BY id"):
            found.setdefault(row["job_id"], []).append((row["status"], _to_datetime(row["at"]), row["note"]))
        return found

    def status_counts(self) -> dict[str, int]:
        return dict(self.conn.execute("SELECT status, COUNT(*) FROM jobs GROUP BY status").fetchall())

    def application_sources(self) -> dict[int, tuple]:
        """Attribution and the latest receipt for each tracked application."""
        rows = self.conn.execute(
            """
            SELECT jobs.id, alerts.at, picks.day, picks.score, r.channel,
                   CASE WHEN r.confirmed THEN r.attachments END AS files
            FROM jobs
            LEFT JOIN alerts ON alerts.job_id = jobs.id
            LEFT JOIN picks ON picks.job_id = jobs.id
            LEFT JOIN application_receipts r ON r.event_id = (
                SELECT id FROM events WHERE job_id = jobs.id AND status = 'applied' ORDER BY id DESC LIMIT 1
            )
            WHERE jobs.status IN ('applied', 'interview', 'offer', 'rejected')
            ORDER BY picks.day
            """
        )
        return {row["id"]: (_to_datetime(row["at"]), row["day"], row["score"], row["channel"],
                            json.loads(row["files"]).get("resume") if row["files"] else None) for row in rows}

    def applications(self) -> list[tuple[str, datetime, bool]]:
        """Company, application date and interview or offer for each current attempt."""
        rows = self.conn.execute(
            """
            SELECT jobs.id, jobs.company, events.status, events.at
            FROM jobs JOIN events ON events.job_id = jobs.id
            WHERE jobs.status IN ('applied', 'interview', 'offer', 'rejected') AND events.status IS NOT NULL
            ORDER BY jobs.id, events.id
            """
        )
        found = []
        for (_, company), events in groupby(rows, key=lambda row: (row["id"], row["company"])):
            attempt = current_attempt([(event["status"], event["at"], "") for event in events])
            applied = next((at for status, at, _ in attempt if status in APPLIED), None)
            if applied:
                answered = any(status in ("interview", "offer") for status, _, _ in attempt)
                found.append((company, _to_datetime(applied), answered))
        return found

    @staticmethod
    def _row_to_application(row: sqlite3.Row) -> dict:
        return {
            "job_id": row["job_id"], "plan": json.loads(row["plan"]), "result": json.loads(row["result"]),
            "running": bool(row["running"]),
        }

    def application(self, job_id: int) -> dict | None:
        """The job's current application plan and most recent result."""
        row = self.conn.execute("SELECT * FROM application_plans WHERE job_id = ?", (job_id,)).fetchone()
        return self._row_to_application(row) if row else None

    def application_index(self, day: date | None, after: int = 0) -> Iterable[sqlite3.Row]:
        """Active plans and optionally one day's picks, without documents or questions."""
        return self.conn.execute(
            """
            WITH queued AS (
                SELECT job_id FROM picks WHERE day = :day
                UNION SELECT job_id FROM application_plans
            )
            SELECT j.id, j.source, j.external_id, j.title, j.company, j.location, j.remote, j.url,
                   a.running, a.document_stamps, json_extract(a.plan, '$.portal') AS portal,
                   json_extract(a.plan, '$.url') AS destination,
                   json_extract(a.plan, '$.posting_revision') AS posting_revision,
                   CASE WHEN json_extract(a.plan, '$.posting_revision') IS NOT NULL
                        THEN j.description END AS description,
                   json_extract(a.plan, '$.applicant_revision') AS applicant_revision,
                   json_extract(a.result, '$.status') AS stage, json_extract(a.result, '$.reason') AS reason
            FROM queued q JOIN jobs j ON j.id = q.job_id
            LEFT JOIN picks p ON p.job_id = j.id AND p.day = :day
            LEFT JOIN application_plans a ON a.job_id = j.id
            WHERE j.id > :after AND (a.running = 1 OR (j.closed_at IS NULL AND j.status IN ('new', 'saved')))
            ORDER BY p.rank IS NULL, p.rank, j.id
            """,
            {"day": day.isoformat() if day else None, "after": after},
        )

    def application_cards(self, day: date, ids: list[int]) -> list[tuple[Job, dict | None, float | None]]:
        """Load posting and review details only for the visible page."""
        if not ids:
            return []
        rows = self.conn.execute(
            f"""
            SELECT j.*, NULL AS first_copy, a.job_id, a.plan, a.result, a.running, p.score, s.snapshot
            FROM jobs j LEFT JOIN application_plans a ON a.job_id = j.id
            LEFT JOIN picks p ON p.job_id = j.id AND p.day = ?
            LEFT JOIN prepared_postings s ON s.job_id = j.id AND s.revision = json_extract(a.plan, '$.posting_revision')
            WHERE j.id IN ({','.join('?' for _ in ids)})
              AND (a.running = 1 OR (j.closed_at IS NULL AND j.status IN ('new', 'saved')))
            ORDER BY p.rank IS NULL, p.rank, j.id
            """,
            (day.isoformat(), *ids),
        )
        cards = []
        for row in rows:
            record = self._row_to_application(row) if row["plan"] else None
            if record and row["snapshot"]:
                record["snapshot"] = json.loads(row["snapshot"])
            cards.append((self._row_to_job(row), record, row["score"]))
        return cards

    def application_plans(self, *, active_only: bool = False) -> list[dict]:
        """Plans in job ID order. Active plans are running or still eligible to fill."""
        if active_only:
            rows = self._active_applications(0, include_plan=True)
        else:
            rows = self.conn.execute("SELECT * FROM application_plans ORDER BY job_id")
        return [self._row_to_application(row) for row in rows]

    def _active_applications(self, after: int, *, include_plan: bool) -> sqlite3.Cursor:
        columns = "application_plans.*" if include_plan else "job_id, running, result"
        return self.conn.execute(
            f"""
            SELECT {columns} FROM application_plans JOIN jobs ON jobs.id = job_id
            WHERE job_id > ? AND (running = 1 OR (closed_at IS NULL AND status IN ('new', 'saved')))
            ORDER BY job_id
            """,
            (after,),
        )

    def application_statuses(self, after: int = 0) -> Iterable[dict]:
        """Active queue entries without the application plans."""
        for row in self._active_applications(after, include_plan=False):
            result = json.loads(row["result"])
            yield {"job_id": row["job_id"], "running": bool(row["running"]),
                   "status": result["status"], "reason": result.get("reason", "")}

    def open_form(self, number: int) -> tuple[Job, dict, dict] | None:
        """Read one job and its unanswered form together."""
        row = self.conn.execute(
            """
            SELECT j.*, a.job_id, a.plan, a.result, a.running, a.document_stamps
            FROM application_plans a JOIN jobs j ON j.id = a.job_id
            WHERE a.job_id = ? AND j.closed_at IS NULL AND j.status IN ('new', 'saved')
              AND json_extract(a.result, '$.status') = 'needs_input'
            """,
            (number,),
        ).fetchone()
        if row:
            return self._row_to_job(row), self._row_to_application(row), json.loads(row["document_stamps"] or "{}")
        return None

    def writing_records(self, after: int, numbers: set[int] | None) -> Iterable[tuple[Job, dict, int, dict]]:
        """Stream open forms and saved draft keys without reading the answer text."""
        params = [after]
        selection = ""
        if numbers is not None:
            if not numbers:
                return
            selection = f"AND a.job_id IN ({','.join('?' for _ in numbers)})"
            params.extend(numbers)
        rows = self.conn.execute(
            f"""
            SELECT j.*, a.job_id, a.plan, a.result, a.running, a.session, a.document_stamps,
                   c.revision AS context_revision, c.context AS writing_context,
                   CASE WHEN row_number() OVER (ORDER BY a.job_id) = 1 THEN
                       (SELECT json_group_object(prompt_key, json_array(answer_revision, units))
                        FROM writing_memory)
                   END AS memory_index,
                   (SELECT json_group_object(revision, json_array(approved, answer_revision))
                    FROM writing_drafts WHERE job_id = j.id) AS drafts,
                   (SELECT json_group_object(revision, json_array(claim_digest, expires))
                    FROM writing_claims WHERE job_id = j.id) AS claims
            FROM application_plans a JOIN jobs j ON j.id = a.job_id
            LEFT JOIN writing_contexts c ON c.job_id = a.job_id
            WHERE a.job_id > ? {selection} AND j.closed_at IS NULL AND j.status IN ('new', 'saved')
              AND json_extract(a.result, '$.status') = 'needs_input'
              AND json_extract(a.result, '$.reason') = 'required_fields'
            ORDER BY a.job_id
            """,
            params,
        )
        memory = {}
        for row in rows:
            if row["memory_index"]:
                memory = json.loads(row["memory_index"])
            record = self._row_to_application(row)
            record["document_stamps"] = json.loads(row["document_stamps"] or "{}")
            record["claims"] = json.loads(row["claims"])
            record["memory"] = memory
            record["encoded_plan"] = row["plan"]
            record["context_revision"] = row["context_revision"]
            record["context"] = row["writing_context"]
            yield self._row_to_job(row), record, row["session"], json.loads(row["drafts"])

    def cache_writing_contexts(self, updates: list[tuple[int, str, str, str, int, str | None]]) -> None:
        """Discard stale cache misses if another process replaced the plan or examples."""
        if updates:
            self.conn.executemany("""
                INSERT OR REPLACE INTO writing_contexts (job_id, revision, context)
                SELECT a.job_id, ?2, ?3 FROM application_plans a JOIN jobs j ON j.id = a.job_id
                LEFT JOIN writing_contexts c ON c.job_id = a.job_id
                WHERE a.job_id = ?1 AND j.closed_at IS NULL AND j.status IN ('new', 'saved')
                  AND a.plan = ?4 AND a.session = ?5 AND c.revision IS ?6
                  AND json_extract(a.result, '$.reason') = 'required_fields'
            """, updates)

    def application_questions(self, after: int) -> Iterable[dict]:
        """Unanswered fields for open jobs in job ID order."""
        rows = self.conn.execute(
            """
            SELECT job_id, title, company, result FROM application_plans JOIN jobs ON jobs.id = job_id
            WHERE job_id > ? AND closed_at IS NULL AND status IN ('new', 'saved')
            ORDER BY job_id
            """,
            (after,),
        )
        for row in rows:
            result = json.loads(row["result"])
            if result.get("status") != "needs_input" or not result.get("questions"):
                continue
            questions = []
            for field in result["questions"]:
                item = {key: field.get(key, "") for key in ("id", "kind", "label")}
                for key in ("options", "max_length", "truncated"):
                    if key in field:
                        item[key] = field[key]
                questions.append(item)
            yield {"job_id": row["job_id"], "title": row["title"], "company": row["company"], "questions": questions}

    def reviewed_postings(self, before: date) -> set[str]:
        """Source keys and verified destinations already seen on another day or tracked."""
        rows = self.conn.execute(
            """
            SELECT key, url FROM jobs
            WHERE status <> 'new' OR id IN (SELECT job_id FROM picks WHERE day < ?)
               OR id IN (SELECT job_id FROM application_plans)
            UNION ALL SELECT job_key, url FROM application_receipts
            """,
            (before.isoformat(),),
        )
        return self._posting_keys(rows)

    def outreach_exclusions(self, emailed_prefix: str | None = None) -> set[str]:
        """Exclude skipped jobs and past applications. Include contacts when preparing fresh drafts."""
        rows = self.conn.execute(
            """
            SELECT key, url FROM jobs WHERE status = 'skipped' OR id IN (
                SELECT job_id FROM events WHERE status IN (?, ?, ?, ?) OR instr(note, ?) = 1
            )
            UNION ALL SELECT job_key, url FROM application_receipts
            """,
            (*APPLIED, emailed_prefix),
        )
        return self._posting_keys(rows)

    @staticmethod
    def _posting_keys(rows: Iterable[sqlite3.Row]) -> set[str]:
        seen = set()
        for row in rows:
            seen.add(row["key"])
            if posting := posting_for(row["url"]):
                seen.add(posting[1])
        return seen

    def application_conflict(self, job_id: int, url: str) -> bool:
        """Another row has an active plan or a decision for this posting."""
        target = posting_for(url)
        if not target:
            return False
        rows = self.conn.execute(
            """
            SELECT jobs.url, plans.plan FROM jobs
            LEFT JOIN application_plans AS plans ON jobs.id = plans.job_id
            WHERE jobs.id <> ? AND (
                status NOT IN ('new', 'saved') OR plans.running = 1
                OR (plans.job_id IS NOT NULL AND closed_at IS NULL)
            )
            UNION ALL
            SELECT r.url, NULL FROM application_receipts r JOIN events e ON r.event_id = e.id
            WHERE e.job_id <> ?
            """,
            (job_id, job_id),
        )
        return any(posting_for(row["url"]) == target or
                   (row["plan"] and posting_for(json.loads(row["plan"]).get("url", "")) == target) for row in rows)

    def document_stamps(self, job_id: int) -> dict:
        row = self.conn.execute("SELECT document_stamps FROM application_plans WHERE job_id = ?", (job_id,)).fetchone()
        return json.loads(row[0]) if row and row[0] else {}

    def prepare_application(self, job_id: int, plan: dict, *, snapshot: dict | None = None,
                            document_stamps: dict | None = None) -> dict:
        """Save the plan. Preserve the last result when preparing the same plan again."""
        encoded = json.dumps(plan, sort_keys=True)
        with self.conn:
            # Two agents can plan different source rows at the same time.
            if not self.conn.in_transaction:
                self.conn.execute("BEGIN IMMEDIATE")
            if self.application_conflict(job_id, plan.get("url", "")):
                raise DuplicateApplication("This posting is already tracked under another job.")
            self.conn.execute(
                """
                INSERT INTO application_plans (job_id, plan, result)
                SELECT id, ?, ? FROM jobs WHERE id = ?
                ON CONFLICT (job_id) DO UPDATE SET plan = excluded.plan, result = excluded.result, document_stamps = NULL
                WHERE application_plans.running = 0 AND application_plans.plan <> excluded.plan
                """,
                (encoded, json.dumps({"status": "prepared"}), job_id),
            )
            record = self.application(job_id)
            if record is None:
                raise HirejutsuError(f"No job with id {job_id}")
            if record["running"] and json.dumps(record["plan"], sort_keys=True) != encoded:
                raise HirejutsuError(f"Application {job_id} is still running")
            if document_stamps is not None:
                self.conn.execute(
                    "UPDATE application_plans SET document_stamps = ?1 WHERE job_id = ?2 AND document_stamps IS NOT ?1",
                    (json.dumps(document_stamps, sort_keys=True), job_id),
                )
            if snapshot is not None:
                self.conn.execute(
                    """
                    INSERT INTO prepared_postings (job_id, revision, snapshot) VALUES (?, ?, ?)
                    ON CONFLICT (job_id) DO UPDATE SET revision = excluded.revision, snapshot = excluded.snapshot
                    WHERE prepared_postings.revision <> excluded.revision
                    """,
                    (job_id, plan["posting_revision"], json.dumps(snapshot, ensure_ascii=False)),
                )
            return record

    def claim_application(self, job_id: int, plan: dict) -> bool:
        """Claim the unchanged plan for an open job, if no application is already running."""
        with self.conn:
            cursor = self.conn.execute(
                """
                UPDATE application_plans SET running = 1, result = ?, session = session + 1
                WHERE job_id = ? AND plan = ?
                  AND NOT EXISTS (SELECT 1 FROM application_plans WHERE running = 1)
                  AND EXISTS (SELECT 1 FROM jobs WHERE id = ? AND closed_at IS NULL AND status IN ('new', 'saved'))
                """,
                (_FILLING, job_id, json.dumps(plan, sort_keys=True), job_id),
            )
            return bool(cursor.rowcount)

    def finish_application(self, job_id: int, result: dict) -> None:
        """Publish a fill result while its browser window is still owned by the runner."""
        if result.get("status") not in ("ready_for_review", "needs_input", "needs_user", "blocked"):
            raise HirejutsuError("Invalid application result")
        with self.conn:
            cursor = self.conn.execute(
                "UPDATE application_plans SET result = ? WHERE job_id = ? AND running = 1",
                (json.dumps(result), job_id),
            )
            if not cursor.rowcount:
                raise HirejutsuError(f"Application {job_id} is not running")
            # Keep the answer locked against edits until its handoff is visible.
            pending = result.get("questions", []) if result.get("reason") == "required_fields" else []
            self.conn.execute("""
                UPDATE writing_drafts SET approved = 0
                WHERE job_id = ? AND approved = 1 AND field NOT IN (SELECT value FROM json_each(?))
            """, (job_id, json.dumps([item["id"] for item in pending if "id" in item])))

    def release_application(self, job_id: int) -> None:
        """Release the browser slot once the runner closes, preserving any result it reported."""
        self._release_applications(job_id)

    def recover_applications(self) -> int:
        """Clear interrupted work after taking the exclusive runner lock for the data folder."""
        return self._release_applications(None)

    def _release_applications(self, job_id: int | None) -> int:
        with self.conn:
            cursor = self.conn.execute(
                "UPDATE application_plans SET running = 0, result = CASE WHEN result = ? THEN ? ELSE result END "
                "WHERE running = 1 AND (? IS NULL OR job_id = ?)",
                (_FILLING, _INTERRUPTED, job_id, job_id),
            )
            return cursor.rowcount

    def pick_scores(self) -> dict[int, float]:
        """The score each picked job had when it was picked, by job id. A job is only ever picked once."""
        return dict(self.conn.execute("SELECT job_id, score FROM picks").fetchall())

    def record_picks(self, day: date, matches: list[Match], *, alert_at: datetime | None = None) -> list[Match]:
        """Append just the picks that another run hasn't saved while we ranked."""
        if not matches:
            return []
        with self._write():
            existing = self.picks(day)
            seen = {match.job.id for match in existing}
            postings = {match.job.posting_key for match in existing}
            if alert_at:
                seen.update(self.alerted_job_ids())
            added = []
            for match in matches:
                key = match.job.posting_key
                if match.job.id in seen or key in postings:
                    continue
                seen.add(match.job.id)
                postings.add(key)
                added.append(match)
            last = self.conn.execute(
                "SELECT COALESCE(MAX(rank), 0) FROM picks WHERE day = ?", (day.isoformat(),)
            ).fetchone()[0]
            self.conn.executemany(
                "INSERT INTO picks (day, job_id, rank, score, reasons) VALUES (?, ?, ?, ?, ?)",
                [
                    (day.isoformat(), match.job.id, rank, match.score, json.dumps(match.reasons))
                    for rank, match in enumerate(added, start=last + 1)
                ],
            )
            if alert_at:
                self.record_alerts([match.job.id for match in added], alert_at)
        return added

    def picks(self, day: date) -> list[Match]:
        rows = self.conn.execute(
            "SELECT jobs.*, picks.score AS pick_score, picks.reasons AS pick_reasons FROM picks "
            "JOIN jobs ON jobs.id = picks.job_id WHERE picks.day = ? ORDER BY picks.rank",
            (day.isoformat(),),
        ).fetchall()
        return [Match(self._row_to_job(row), row["pick_score"], json.loads(row["pick_reasons"])) for row in rows]

    def picked_job_ids(self, before: date | None = None) -> set[int]:
        query, params = "SELECT DISTINCT job_id FROM picks", ()
        if before is not None:
            query, params = query + " WHERE day < ?", (before.isoformat(),)
        return {row[0] for row in self.conn.execute(query, params)}

    def alerted_job_ids(self) -> set[int]:
        return {row[0] for row in self.conn.execute("SELECT job_id FROM alerts")}

    def record_alerts(self, job_ids: Iterable[int], at: datetime) -> None:
        """Remember the jobs that hirejutsu watch alerted on."""
        with self._write():
            self.conn.executemany(
                "INSERT INTO alerts (job_id, at) VALUES (?, ?)", [(job_id, _to_text(at)) for job_id in job_ids]
            )

    def pick_count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM picks").fetchone()[0]

    def log_fetch(self, source: str, started_at: datetime, seconds: float, found: int, added: int,
                  error: str = "", warning: str = "") -> None:
        outcome = "failed" if error else "partial" if warning else "ok"
        with self._write():
            self.conn.execute(
                "INSERT INTO fetches (source, started_at, seconds, found, added, error, outcome) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (source, _to_text(started_at), seconds, found, added, error or warning, outcome),
            )

    def last_refresh(self) -> datetime | None:
        row = self.conn.execute("SELECT MAX(started_at) FROM fetches WHERE outcome IN ('ok', 'partial')").fetchone()
        return _to_datetime(row[0])

    def failed_sources(self) -> list[str]:
        return [row["source"] for row in self.last_fetches() if row["outcome"] == "failed"]

    def retry_times(self, now: datetime) -> dict[str, datetime]:
        """Earliest worker retry after consecutive failed refreshes."""
        delays = (15, 30, 60, 120, 240, 480, 720)
        waiting = {}
        for name in self.failed_sources():
            recent = self.conn.execute(
                "SELECT started_at, seconds, outcome FROM fetches WHERE source = ? "
                "ORDER BY started_at DESC, id DESC LIMIT ?", (name, len(delays)),
            ).fetchall()
            streak = 0
            for row in recent:
                if row["outcome"] != "failed":
                    break
                streak += 1
            if streak:
                last = recent[0]
                wait = timedelta(seconds=last["seconds"], minutes=delays[streak - 1])
                due = datetime.fromisoformat(last["started_at"]) + wait
                if due > now:
                    waiting[name] = due
        return waiting

    def source_health(self) -> list[sqlite3.Row]:
        """Compare the latest run with the previous complete fetch of the same source."""
        return self.conn.execute(
            """
            SELECT current.source, current.started_at, current.outcome, current.found, current.error,
                   previous.started_at AS previous_at, previous.found AS previous_found, details.oldest
            FROM fetches AS current
            LEFT JOIN fetches AS previous ON previous.id = (
                SELECT MAX(id) FROM fetches
                WHERE source = current.source AND outcome = 'ok' AND id < current.id
            )
            LEFT JOIN (
                SELECT source, MIN(checked_at) AS oldest FROM job_details JOIN jobs ON jobs.id = job_id
                WHERE closed_at IS NULL AND description <> '' GROUP BY source
            ) AS details ON details.source = current.source
            WHERE current.id IN (SELECT MAX(id) FROM fetches GROUP BY source)
            ORDER BY current.source
            """
        ).fetchall()

    def last_fetches(self) -> list[sqlite3.Row]:
        """Latest fetch of every source."""
        return self.conn.execute(
            "SELECT * FROM fetches WHERE id IN (SELECT MAX(id) FROM fetches GROUP BY source) ORDER BY source"
        ).fetchall()

    def prune(self, not_seen_since: datetime, *, preview: bool = False) -> int:
        """Count or remove untouched jobs without picks, notes, alerts or plans."""
        eligible = """
            FROM jobs WHERE status = 'new' AND note = '' AND last_seen < ?
            AND id NOT IN (SELECT job_id FROM picks)
            AND id NOT IN (SELECT job_id FROM application_plans)
            AND id NOT IN (SELECT job_id FROM alerts)
            AND id NOT IN (SELECT job_id FROM events)
        """
        cutoff = (_to_text(not_seen_since),)
        if preview:
            return self.conn.execute("SELECT COUNT(*) " + eligible, cutoff).fetchone()[0]
        with self.conn:
            self._expire_ai_replies()
            return self.conn.execute("DELETE " + eligible, cutoff).rowcount

    def ai_reply(self, job_id: int, task: str, key: str) -> str | None:
        row = self.conn.execute(
            "SELECT reply FROM ai_replies WHERE job_id = ? AND task = ? AND input_hash = ? "
            "AND created_at > datetime('now', '-7 days')",
            (job_id, task, key),
        ).fetchone()
        return row["reply"] if row else None

    def _expire_ai_replies(self) -> None:
        self.conn.execute("DELETE FROM ai_replies WHERE created_at <= datetime('now', '-7 days')")

    def save_ai_reply(self, job_id: int, task: str, key: str, reply: str) -> None:
        """Keep only the latest answer for each task on a job."""
        with self.conn:
            self._expire_ai_replies()
            self.conn.execute(
                "INSERT OR REPLACE INTO ai_replies (job_id, task, input_hash, reply) VALUES (?, ?, ?, ?)",
                (job_id, task, key, reply),
            )

    def ai_score(self, job_id: int, model: str, resume_hash: str) -> tuple[float, str] | None:
        row = self.conn.execute(
            "SELECT score, reason FROM ai_scores WHERE job_id = ? AND model = ? AND resume_hash = ?",
            (job_id, model, resume_hash),
        ).fetchone()
        return (row["score"], row["reason"]) if row else None

    def save_ai_scores(self, model: str, resume_hash: str, scores: dict[int, tuple[float, str]]) -> None:
        """Remember AI scores, given as job id to (score, reason)."""
        with self.conn:
            self.conn.executemany(
                "INSERT OR REPLACE INTO ai_scores (job_id, model, resume_hash, score, reason) VALUES (?, ?, ?, ?, ?)",
                [(job_id, model, resume_hash, score, reason) for job_id, (score, reason) in scores.items()],
            )
