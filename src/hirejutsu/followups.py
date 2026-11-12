"""Following up on what you sent about a job, and the day's to-do list. Nothing here sends anything."""

from datetime import date, timedelta


def working_days_after(day: date, count: int) -> date:
    """The date count working days after day. Saturday and Sunday do not count."""
    while count > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            count -= 1
    return day
