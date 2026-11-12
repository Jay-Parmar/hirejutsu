"""Learning from your own applications: which ways of applying get answers."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from .companies import ATSES
from .models import Job
from .outreach import EMAILED
from .referrals import ASKED
from .store import Store

# Statuses that mean you applied, and the ones among them that mean the company answered.
APPLIED = ("applied", "interview", "offer", "rejected")
ANSWERS = ("interview", "offer", "rejected")
# A referral ask or a recruiter email counts for an application when it came before it or at most
# this many days after.
NOTE_DAYS = 3
# Fewer applications than this are too few to tell anything from their answer rate.
FEW = 5
CAREER_PAGE = "career page"
JOB_BOARD = "job board"
# How soon after a job was posted you applied: the most days of each band, and its name.
TIMING = [
    (1, "within a day of posting"),
    (3, "2 to 3 days after posting"),
    (7, "4 to 7 days after posting"),
    (None, "8 or more days after posting"),
]
# The score a job was picked with: the lowest score of each band, and its name.
SCORES = [
    (0.7, "to picks scoring 0.70 and up"),
    (0.6, "to picks scoring 0.60 to 0.69"),
    (0.5, "to picks scoring 0.50 to 0.59"),
    (0.0, "to picks scoring below 0.50"),
]


@dataclass
class Application:
    """A job you applied to, when you did and when the company answered."""

    job: Job
    applied: datetime
    # The first interview, offer or rejection. None while there is none.
    answered: datetime | None = None
    # You asked someone for a referral, or emailed a recruiter, around the time you applied.
    asked: bool = False
    emailed: bool = False
    # The job came from a fresh alert.
    alerted: bool = False
    # The job's score when it was picked. None when it never was.
    score: float | None = None

    @property
    def days_after_posting(self) -> int:
        """Days from when the job was posted, or first seen if that was earlier, to when you applied."""
        posted = min(when for when in (self.job.posted_at, self.job.first_seen) if when)
        return max(0, days_between(posted, self.applied))

    @property
    def days_to_answer(self) -> int | None:
        """Days from applying to the first answer. None without an answer that came after applying."""
        if self.answered is None or self.answered <= self.applied:
            return None
        return days_between(self.applied, self.answered)


def days_between(start: datetime, end: datetime) -> int:
    """Calendar days in your time zone from start to end."""
    return (end.astimezone().date() - start.astimezone().date()).days


def load_applications(store: Store) -> list[Application]:
    """Every job you applied to or got further with."""
    alerted = store.alerted_job_ids()
    scores = store.pick_scores()
    return [
        application(job, store.history(job.id), job.id in alerted, scores.get(job.id))
        for job in store.find_jobs(statuses=APPLIED)
    ]


def application(job: Job, history: list, alerted: bool = False, score: float | None = None) -> Application:
    """What the history of a job you applied to says about the application."""
    applied = next(at for status, at, _ in history if status in APPLIED)
    answered = next((at for status, at, _ in history if status in ANSWERS), None)
    until = applied + timedelta(days=NOTE_DAYS)
    notes = [note for _, at, note in history if note and at <= until]
    return Application(
        job, applied, answered,
        asked=any(ASKED.fullmatch(note) for note in notes),
        emailed=any(note.startswith(EMAILED) for note in notes),
        alerted=alerted,
        score=score,
    )


def channel(source: str) -> str:
    """Career page for jobs from the company career page sources, job board for the rest."""
    return CAREER_PAGE if source in ATSES else JOB_BOARD


@dataclass
class Group:
    """Applications that have something in common, like where you applied."""

    label: str
    applications: list[Application]

    @property
    def answers(self) -> int:
        return sum(1 for application in self.applications if application.answered)

    @property
    def rate(self) -> float:
        """The share of the applications that got an answer."""
        return self.answers / len(self.applications) if self.applications else 0.0

    @property
    def too_few(self) -> bool:
        return len(self.applications) < FEW


def channels(applications: list[Application]) -> dict[str, Group]:
    """The applications made on career pages and on job boards, by channel."""
    groups = {name: Group(f"on a {name}", []) for name in (CAREER_PAGE, JOB_BOARD)}
    for application in applications:
        groups[channel(application.job.source)].applications.append(application)
    return groups


def by_channel(applications: list[Application]) -> list[Group]:
    """Applications by where and how you applied. One can be in more than one group."""
    return [
        *channels(applications).values(),
        Group("with a referral ask", [application for application in applications if application.asked]),
        Group("with a recruiter email", [application for application in applications if application.emailed]),
        Group("from a fresh alert", [application for application in applications if application.alerted]),
    ]


def by_timing(applications: list[Application]) -> list[Group]:
    """Applications by how many days after the job was posted you applied."""
    groups = {name: Group(name, []) for _, name in TIMING}
    for application in applications:
        days = application.days_after_posting
        name = next(name for most, name in TIMING if most is None or days <= most)
        groups[name].applications.append(application)
    return list(groups.values())


def by_score(applications: list[Application]) -> list[Group]:
    """Applications by the score the job was picked with, leaving out jobs that were never picked."""
    groups = {name: Group(name, []) for _, name in SCORES}
    for application in applications:
        if application.score is not None:
            name = next(name for lowest, name in SCORES if application.score >= lowest)
            groups[name].applications.append(application)
    return list(groups.values())


def answer_days(applications: list[Application]) -> list[int]:
    """Days until the first answer, for each application that got one."""
    return [application.days_to_answer for application in applications if application.days_to_answer is not None]
