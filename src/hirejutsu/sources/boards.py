"""Big job boards searched through python-jobspy.

These sites forbid scraping in their terms, so every board here is off until the user turns it on.
"""

import logging
import re
import threading
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from ..errors import HirejutsuError
from ..fetch_notes import board_note, refusal_advice
from ..models import Job
from ..text import clean, html_to_text, parse_date
from . import register
from .base import Source

log = logging.getLogger(__name__)

PERIODS = {"yearly": "year", "monthly": "month", "weekly": "week", "daily": "day", "hourly": "hour"}
# Two simultaneous searches of the same board share the same jobspy loggers.
_locks = defaultdict(threading.Lock)
# LinkedIn job pages sometimes leak the end of a CSS class attribute into the description.
CLASS_JUNK = re.compile(r'^[^\n]*\]:[^\n]*?">\s*')
# Treat explicit work-mode statements as evidence, rather than mentions of remote teams/tools.
MODE_PREFIX = (
    r"^\s*(?:[-•*]\s*)?(?:(?:location|job location|work\s*(?:mode|model|type|arrangement)|workplace(?: type)?)\s*:\s*"
    r"|(?:(?:this|the)\s+(?:role|position|job)\s+is|this\s+is)\s+(?:an?\s+)?)"
)
REMOTE_LINE = re.compile(MODE_PREFIX + r"(?:fully\s+|100%\s+)?remote\b", re.IGNORECASE | re.MULTILINE)
# Hybrid cloud and on-site customer deployments can be part of a remote engineer's work.
OFFICE_MODE = re.compile(
    MODE_PREFIX + r"(?:hybrid|on[- ]?site|in[- ]office)\b"
    r"|\b(?:hybrid|on[- ]?site)\s+(?:role|position|job|work(?:ing)?\s+(?:model|arrangement))\b"
    r"|\bwork from (?:the )?office\b",
    re.IGNORECASE | re.MULTILINE,
)


class _Recorder(logging.Handler):
    """Keep safe diagnostics from both the board's logger and JobSpy 1.4 result metadata."""

    def __init__(self, label: str):
        super().__init__(logging.WARNING)
        self.label = label
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.add(record.levelno, record.getMessage())

    def add(self, level: int, message: str) -> None:
        # LinkedIn also logs this at the ordinary end of a result set.
        if level == logging.WARNING and "the end of the results, or throttled" in message:
            return
        note = board_note(self.label, message)
        self.records.append(logging.LogRecord(self.label, level, "", 0, note, (), None))

    def metadata(self, attrs: dict, site: str) -> None:
        for key, level in (("errors", logging.ERROR), ("warnings", logging.WARNING)):
            messages = attrs.get(key, {}).get(site, [])
            for message in [messages] if isinstance(messages, str) else messages:
                if message:
                    self.add(level, message)


def _scrape(**search):
    """Keep the result frame intact until its per-site diagnostics have been read."""
    try:
        from jobspy import scrape_jobs
    except ImportError as exc:
        raise HirejutsuError('python-jobspy is not installed. Run: pip install -e ".[jobspy]"') from exc
    return scrape_jobs(**search)


def _value(row: dict, key: str):
    """A cell, or None when it is empty."""
    value = row.get(key)
    # pandas fills empty cells with NaN or NaT, which are never equal to themselves.
    return None if value is None or value != value else value


def _text(row: dict, key: str) -> str:
    return clean(_value(row, key))


def _tags(row: dict) -> list[str]:
    """Naukri's skills, which jobspy joins with commas."""
    return [tag for tag in map(clean, _text(row, "skills").split(",")) if tag]


def _description(row: dict) -> str:
    description = CLASS_JUNK.sub("", html_to_text(_value(row, "description")))
    # Naukri often puts the required years only in this separate field. Keep it
    # in the text that ranking reads, even when the description omits the range.
    experience = _text(row, "experience_range")
    if experience:
        description = f"{description}\nRequired: {experience} of experience.".strip()
    return description


def _is_remote(place: str) -> bool:
    return place.strip().lower() == "remote"


class Board(Source):
    """A job board searched once per keyword and place. Subclasses set site to jobspy's name for it."""

    site = ""
    defaults = {
        "enabled": False, "results": 25, "max_searches": 3, "delay_seconds": 15, "descriptions": True,
        "search_order": "keyword_first",
    }

    def fetch(self) -> list[Job]:
        self.warning = ""
        jobs: list[Job] = []
        issues: list[str] = []
        failed = False
        self.attempted_searches: list[dict] = []
        self.completed_searches: list[dict] = []
        self.planned_searches = self.searches()
        for number, search in enumerate(self.planned_searches):
            if number:
                time.sleep(self.settings["delay_seconds"])
            self.attempted_searches.append(search.copy())
            try:
                rows, records = self.run(search)
            except HirejutsuError:
                raise
            except Exception as exc:
                issues.append(board_note(self.label, str(exc)))
                failed = True
                break
            jobs += [job for job in map(self.to_job, rows) if job]
            issues.extend(record.getMessage() for record in records)
            error = any(record.levelno >= logging.ERROR for record in records)
            failed |= error
            if any(refusal_advice(record.getMessage()) for record in records):
                failed = True
                break
            if not error:
                self.completed_searches.append(search.copy())
        # A site can report the same problem through both the logger and result metadata.
        note = " ".join(dict.fromkeys(issues))
        if failed and not jobs:
            raise HirejutsuError(note)
        if issues:
            self.warning = (
                f"{len(self.completed_searches)} of {len(self.planned_searches)} searches completed without errors; "
                f"{len(self.attempted_searches)} attempted. " + note
            )
            log.warning("Some %s results may be missing: %s", self.name, note)
        return jobs

    def run(self, search: dict) -> tuple[list[dict], list[logging.LogRecord]]:
        """JobSpy 1.3 uses JobSpy:LinkedIn, 1.4 uses module names such as jobspy.linkedin."""
        recorder = _Recorder(self.label)
        with _locks[self.site]:
            loggers = [logging.getLogger(f"JobSpy:{self.label}"), logging.getLogger(f"jobspy.{self.name}")]
            saved = [(logger, logger.handlers, logger.propagate, logger.level) for logger in loggers]
            for logger in loggers:
                logger.handlers = [recorder]
                logger.propagate = False
                logger.setLevel(logging.WARNING)
            try:
                result = _scrape(**search)
            finally:
                for logger, handlers, propagate, level in saved:
                    logger.handlers = handlers
                    logger.propagate = propagate
                    logger.setLevel(level)
        recorder.metadata(getattr(result, "attrs", {}), self.site)
        rows = result.to_dict(orient="records") if hasattr(result, "to_dict") else result
        return rows, recorder.records

    def searches(self) -> list[dict]:
        if not self.query.keywords:
            raise HirejutsuError("No search keywords. Set search.keywords or profile.titles in the config.")
        places = self.places()
        keywords = self.query.keywords
        order = self.settings["search_order"]
        if order == "keyword_first":
            pairs = [(keyword, place) for keyword in keywords for place in places]
        elif order == "round_robin":
            # Cover different keywords and cities before repeating either one's full set.
            pairs = [(keyword, places[(number + turn) % len(places)])
                     for turn in range(len(places)) for number, keyword in enumerate(keywords)]
        else:
            raise HirejutsuError(f"Unknown {self.name}.search_order '{order}'. Use keyword_first or round_robin.")
        limit = self.settings["max_searches"]
        if order == "round_robin" and 0 < limit < len(pairs):
            # A capped daily search must not permanently leave out the last keywords/cities.
            offset = (datetime.now(timezone.utc).date().toordinal() * limit) % len(pairs)
            pairs = pairs[offset:] + pairs[:offset]
        return [self.search(keyword, place) for keyword, place in pairs[:limit]]

    def places(self) -> list[str]:
        """Cities and "remote" from the profile. No locations means anywhere."""
        return self.query.locations or [""]

    def search(self, keyword: str, place: str) -> dict:
        remote = _is_remote(place)
        search = {
            "site_name": self.site,
            "search_term": keyword,
            "location": None if remote else place.strip() or None,
            "is_remote": remote,
            "results_wanted": self.settings["results"],
            "hours_old": self.query.max_age_days * 24,
            "fetch_description": self.settings["descriptions"],
            "description_format": "html",
        }
        if "country" in self.settings:
            search["country_indeed"] = self.settings["country"]
        return search

    def to_job(self, row: dict) -> Job | None:
        title, url = _text(row, "title"), _text(row, "job_url")
        if not title or not url:
            return None
        return Job(
            source=self.name,
            external_id=str(row["id"]),
            title=title,
            company=_text(row, "company"),
            url=url,
            location=_text(row, "location"),
            remote=self.remote(row),
            description=_description(row),
            posted_at=parse_date(_value(row, "date_posted")),
            salary_min=_value(row, "min_amount"),
            salary_max=_value(row, "max_amount"),
            salary_currency=_text(row, "currency"),
            salary_period=PERIODS.get(_value(row, "interval"), ""),
            employment_type=_text(row, "job_type"),
            department=_text(row, "job_function"),
            tags=_tags(row),
        )

    def remote(self, row: dict) -> bool | None:
        # jobspy says False when a job is not flagged as remote, which does not mean on site.
        return True if _value(row, "is_remote") else None


@register
class Indeed(Board):
    name = "indeed"
    label = "Indeed"
    site = "indeed"
    defaults = {**Board.defaults, "results": 50, "country": "India"}


@register
class Naukri(Board):
    name = "naukri"
    label = "Naukri"
    site = "naukri"
    defaults = {**Board.defaults, "results": 20}

    def fetch(self) -> list[Job]:
        # Searches have no age limit (see search), so old jobs are dropped here.
        oldest = (datetime.now(timezone.utc) - timedelta(days=self.query.max_age_days)).date()
        return [job for job in super().fetch() if not job.posted_at or job.posted_at.date() >= oldest]

    def search(self, keyword: str, place: str) -> dict:
        # Naukri only filters on a bare city name, and an age limit makes it sort by date
        # instead of relevance, which buries the jobs that match.
        return {**super().search(keyword, place.split(",")[0]), "hours_old": None}

    def remote(self, row: dict) -> bool | None:
        mode = _value(row, "work_from_home_type")
        return mode == "Remote" if mode else super().remote(row)


@register
class LinkedIn(Board):
    name = "linkedin"
    label = "LinkedIn"
    site = "linkedin"
    # Each description adds a request. The dedicated outreach command opts in explicitly.
    defaults = {**Board.defaults, "delay_seconds": 30, "descriptions": False,
                "hours_old": 24, "search_order": "round_robin"}

    def search(self, keyword: str, place: str) -> dict:
        hours = self.settings["hours_old"]
        if isinstance(hours, bool) or not isinstance(hours, int) or hours <= 0:
            raise HirejutsuError("sources.linkedin.hours_old must be a positive whole number of hours.")
        # JobSpy passes this through to LinkedIn as f_TPR=r<hours * 3600>.
        return {**super().search(keyword, place), "hours_old": hours}

    def to_job(self, row: dict) -> Job | None:
        job = super().to_job(row)
        if job is None:
            return None
        posted = _value(row, "date_posted")
        precision = "unknown"
        if isinstance(posted, datetime):
            precision = "timestamp"
        elif isinstance(posted, date) or re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(posted or "")):
            precision = "day"
        elif job.posted_at is not None:
            precision = "timestamp"
        job.tags += [f"linkedin-window-hours:{self.settings['hours_old']}",
                     f"linkedin-fetched-at:{datetime.now(timezone.utc).isoformat()}",
                     f"linkedin-date-precision:{precision}"]
        return job

    def fetch(self) -> list[Job]:
        jobs = super().fetch()
        cutoff = datetime.now(timezone.utc) - timedelta(hours=self.settings["hours_old"])
        # JobSpy normally exposes only a date. Do not turn its midnight placeholder into an
        # exact timestamp: yesterday's jobs can still fall inside LinkedIn's rolling window.
        return [job for job in jobs if job.posted_at is None or (
            job.posted_at.date() >= cutoff.date() if "linkedin-date-precision:day" in job.tags
            else job.posted_at >= cutoff
        )]

    def remote(self, row: dict) -> bool | None:
        description = _description(row)
        if OFFICE_MODE.search(description):
            return False
        if REMOTE_LINE.search(description):
            return True
        return super().remote(row)

    def places(self) -> list[str]:
        # The logged-out search has no remote filter, so a "remote" search finds on-site jobs anywhere.
        cities = [place for place in super().places() if not _is_remote(place)]
        if not cities:
            raise HirejutsuError(
                "LinkedIn can only search cities when logged out. Add a city to profile.locations."
            )
        return cities


@register
class Glassdoor(Board):
    name = "glassdoor"
    label = "Glassdoor"
    site = "glassdoor"
    defaults = {**Board.defaults, "results": 30, "country": "India"}


@register
class ZipRecruiter(Board):
    """Lists jobs in the US and Canada only."""

    name = "ziprecruiter"
    label = "ZipRecruiter"
    site = "zip_recruiter"
    defaults = {**Board.defaults, "results": 20}
