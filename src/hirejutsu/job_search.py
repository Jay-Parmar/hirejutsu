"""Cursor format shared by the All jobs screen and agent searches."""

import re
from datetime import datetime, timezone

from .models import Job

CURSOR_TIME = "%Y%m%d%H%M%S%f"


def search_cursor(value: str) -> tuple[datetime | None, int]:
    """Keep the ordering key even if the last job leaves the results."""
    if value == "0":
        return None, 0
    if not re.fullmatch(r"[0-9]{20}\.[1-9][0-9]{0,18}", value):
        raise ValueError("Invalid search cursor")
    stamp, number = value.split(".")
    when = datetime.strptime(stamp, CURSOR_TIME).replace(tzinfo=timezone.utc)
    if int(number) > 2**63 - 1:
        raise ValueError("Invalid job ID")
    return when, int(number)


def cursor_for(job: Job, age: str) -> str:
    when = job.posted_at if age.startswith("posted") else job.first_seen
    return f"{when.strftime(CURSOR_TIME)}.{job.id}"
