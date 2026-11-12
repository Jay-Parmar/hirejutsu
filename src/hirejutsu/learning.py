"""Learning from your own applications: which ways of applying get answers."""

from dataclasses import dataclass
from datetime import datetime

from .models import Job
from .store import Store

# Statuses that mean you applied, and the ones among them that mean the company answered.
APPLIED = ("applied", "interview", "offer", "rejected")
ANSWERS = ("interview", "offer", "rejected")


@dataclass
class Application:
    """A job you applied to, when you did and when the company answered."""

    job: Job
    applied: datetime
    # The first interview, offer or rejection. None while there is none.
    answered: datetime | None = None


def load_applications(store: Store) -> list[Application]:
    """Every job you applied to or got further with."""
    return [application(job, store.history(job.id)) for job in store.find_jobs(statuses=APPLIED)]


def application(job: Job, history: list) -> Application:
    """What the history of a job you applied to says about the application."""
    applied = next(at for status, at, _ in history if status in APPLIED)
    answered = next((at for status, at, _ in history if status in ANSWERS), None)
    return Application(job, applied, answered)
