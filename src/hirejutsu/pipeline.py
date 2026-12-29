"""Fetching jobs from all sources into the store."""

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .fetch_notes import fetch_note
from .models import Job
from .store import Store

log = logging.getLogger(__name__)


@dataclass
class FetchResult:
    source: str
    jobs: list[Job] = field(default_factory=list)
    seconds: float = 0.0
    error: str = ""
    added: int = 0
    warning: str = ""
    # For sources that list every open job: the keys of all jobs on the boards that loaded, by company name.
    listings: dict[str, set[str]] | None = None
    # Jobs the boards no longer list, closed by this fetch.
    closed: list[Job] = field(default_factory=list)

    @property
    def found(self) -> int:
        return len(self.jobs)


def fetch_problem(results: list[FetchResult]) -> str:
    """A fresh run needs at least one working source, even if it has no jobs."""
    if not results:
        return "no_sources"
    return "fetch_failed" if all(result.error for result in results) else ""


def fetch_all(sources: list, store: Store, workers: int = 8, now: datetime | None = None) -> list[FetchResult]:
    """Fetch every source in parallel and save what they return."""
    now = now or datetime.now(timezone.utc)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(_fetch_one, sources))
    for result in results:
        with store.refresh(result.source, now) as current:
            if not current:
                result.error = "Skipped because a newer refresh already finished."
                continue
            result.jobs, result.added, skipped = store.save_fetched(result.jobs, now)
            if skipped:
                message = f"Skipped conflicting posting IDs ({len(skipped)})."
                if result.jobs:
                    result.warning = f"{result.warning} {message}".strip()
                else:
                    result.error = message
            if result.listings is not None:
                result.closed = store.record_listings(result.source, result.listings, now, skipped=skipped)
            store.log_fetch(result.source, now, result.seconds, result.found, result.added, result.error, result.warning)
    return results


def _fetch_one(source) -> FetchResult:
    started = time.monotonic()
    try:
        # Keep duplicate keys until the store has checked their destinations.
        jobs = [job for job in source.fetch() if job.title.strip() and job.url.strip()]
        error = ""
    except Exception as exc:
        raw = f"{type(exc).__name__}: {exc}"
        jobs, error = [], fetch_note(raw)
        log.warning("%s failed: %s", source.name, error, exc_info=error == raw and log.isEnabledFor(logging.DEBUG))
    # Only a fetch that worked can tell which jobs are gone.
    listings = None if error else getattr(source, "listings", None)
    warning = "" if error else fetch_note(source.warning)
    return FetchResult(source.name, jobs, round(time.monotonic() - started, 2), error, warning=warning,
                       listings=listings)
