"""Add a submitted job to local history without visiting the posting."""

from datetime import date, datetime, time, timezone
from urllib.parse import urlsplit

from .agent_coverage import public_host
from .backup import private_link
from .errors import HirejutsuError
from .models import Job
from .sources.base import url_id
from .store import Store


CHANNELS = ("career", "board", "referral", "email", "other")


def submission_time(value: str) -> datetime | None:
    """Keep the current time for today. Anchor older dates at local noon."""
    if not value:
        return None
    try:
        day = date.fromisoformat(value)
        if day.isoformat() != value:
            raise ValueError
        today = date.today()
        if day > today:
            raise HirejutsuError("The application date cannot be in the future.")
        if day == today:
            return None
        return datetime.combine(day, time(12)).astimezone(timezone.utc)
    except (ValueError, OSError, OverflowError) as exc:
        raise HirejutsuError("Use a valid local application date in YYYY-MM-DD format.") from exc


def record_applied(store: Store, *, title: str, company: str, url: str, note: str | None = None,
                   applied_on: str = "", channel: str = "", expected_id: int | None = None) -> tuple[Job, bool]:
    """Return the saved job and whether this request added an application."""
    title, company = title.strip(), company.strip()
    if not title or not company or not title.isprintable() or not company.isprintable():
        raise HirejutsuError("Give a job title and company, each on one line.")
    note = (note or "").strip()
    if any(not char.isprintable() and char not in "\r\n\t" for char in note):
        raise HirejutsuError("Remove control characters from the note.")
    if len(url) > 2048:
        raise HirejutsuError("Use a job URL of at most 2048 characters.")
    host = public_host(url)
    if not host or not url.isprintable() or urlsplit(url).netloc.lower() != host or private_link(url):
        raise HirejutsuError("Use a public HTTP or HTTPS job URL without credentials, private tokens or a port.")
    if channel and channel not in CHANNELS:
        raise HirejutsuError("Choose a listed application channel or leave it blank.")
    posting = Job("manual", url_id(url), title, company, url)
    return store.record_application(posting, note or None, applied_at=submission_time(applied_on),
                                    channel=channel or "manual", expected_id=expected_id)
