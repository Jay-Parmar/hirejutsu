"""Learn from recorded applications and explain changes to daily picks."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

from .companies import ATSES
from .config import Config
from .models import Job, Match
from .outreach import EMAILED
from .referrals import ASKED, company_key
from .store import APPLIED, Store, current_attempt

LEARNING_DEFAULTS = {
    "enabled": True,
    "min_ignored": 3,
    "wait_days": 30,
    "penalty": 0.1,
    "boost": 0.05,
}
# Outcomes counted in answer rates and response times.
ANSWERS = ("interview", "offer", "rejected")
# A referral ask or a recruiter email counts for an application when it came before it or at most
# this many days after.
NOTE_DAYS = 3
# Fewer applications than this are too few to tell anything from their answer rate.
FEW = 5
# Each channel needs this many complete response windows before its results affect picks.
CHANNEL_MIN = 10
CAREER_PAGE = "career page"
JOB_BOARD = "job board"
UNKNOWN_TIMING = "posting date unknown"
CHANNEL_LABELS = {
    "manual": "channel unknown",
    "referral": "by referral",
    "email": "by email",
    "other": "another channel",
}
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
    submitted_via: str | None = None
    resume: dict | None = None
    submission_known: bool = True
    # First recorded time for each outcome on this attempt.
    milestones: dict[str, datetime] = field(default_factory=dict)
    # A reply rules out silence even when the outcome is still unknown.
    hiring_team_replied: bool = False

    @property
    def days_after_posting(self) -> int | None:
        """Keep missing or contradictory publication dates out of timing comparisons."""
        if not self.submission_known or not self.job.posted_at or days_between(self.job.posted_at, self.applied) < 0:
            return None
        posted = min(self.job.posted_at, self.job.first_seen or self.job.posted_at)
        return days_between(posted, self.applied)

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
    sources = store.application_sources()
    histories = store.followup_events()
    applications = []
    for job in store.find_jobs(statuses=APPLIED):
        history = histories.get(job.id, [])
        attempt = current_attempt(history)
        if not any(event.status in APPLIED for event in attempt):
            continue
        alert, picked, score, via, resume = sources[job.id]
        if len(attempt) < len(history):
            reset = attempt[0].at
            if alert and alert <= reset:
                alert = None
            # A pick has no time of day, so a same-day reset makes its attribution uncertain.
            if picked and picked <= reset.astimezone().date().isoformat():
                score = None
        current = application(job, [event[:3] for event in attempt], alert is not None, score)
        if current.submission_known:
            current.submitted_via = via
            current.resume = resume
            applied = next(event for event in attempt if event.status == "applied")
            current.hiring_team_replied = any(
                event.action == "reply" and event.origin_id == applied.id for event in attempt
            )
        if alert and alert > current.applied:
            current.alerted = False
        if picked and picked > current.applied.astimezone().date().isoformat():
            current.score = None
        applications.append(current)
    return applications


def application(job: Job, history: list, alerted: bool = False, score: float | None = None) -> Application:
    """What the history of a job you applied to says about the application."""
    applied = next(at for status, at, _ in history if status in APPLIED)
    milestones = {}
    for status, at, _ in history:
        if status in ANSWERS and at >= applied:
            milestones[status] = min(milestones.get(status, at), at)
    answered = min(milestones.values(), default=None)
    until = applied + timedelta(days=NOTE_DAYS)
    notes = [note for _, at, note in history if note and at <= until]
    return Application(
        job, applied, answered,
        asked=any(ASKED.fullmatch(note) for note in notes),
        emailed=any(note.startswith(EMAILED) for note in notes),
        alerted=alerted,
        score=score,
        submission_known=any(status == "applied" for status, _, _ in history),
        milestones=milestones,
    )


@dataclass
class Outcomes:
    """Results for applications with a full response window."""

    mature: int = 0
    interviews: int = 0
    offers: int = 0
    positive: int = 0

    @property
    def rate(self) -> float:
        return self.positive / self.mature if self.mature else 0.0

    def comparison(self) -> dict:
        """Show counts even when the group is too small to compare rates."""
        counts = asdict(self)
        rates = {key: f"{counts[key] / self.mature:.0%}" if self.mature >= FEW else None
                 for key in ("interviews", "offers", "positive")}
        return {**counts, "rates": rates}


def outcomes(applications: list[Application], now: datetime, wait_days: int) -> Outcomes:
    """Give every submission the same time to reach an interview or offer."""
    window = timedelta(days=wait_days)
    result = Outcomes()
    for item in applications:
        if not item.submission_known or now - item.applied < window:
            continue
        reached = {status for status, at in item.milestones.items() if item.applied <= at <= item.applied + window}
        result.mature += 1
        result.interviews += "interview" in reached
        result.offers += "offer" in reached
        result.positive += bool({"interview", "offer"} & reached)
    return result


def resume_outcomes(applications: list[Application], now: datetime, wait_days: int) -> list[dict]:
    """Group current attempts by confirmed file content, even if the file was renamed."""
    versions: dict[str, list[Application]] = {}
    for item in applications:
        if item.resume and item.submission_known:
            versions.setdefault(item.resume["sha256"], []).append(item)
    rows = []
    for digest, items in versions.items():
        rows.append({
            "name": items[0].resume["name"], "version": digest[:8], "jobs": len(items),
            "waiting": sum(not item.milestones for item in items),
            "interviews": sum("interview" in item.milestones for item in items),
            "offers": sum("offer" in item.milestones for item in items),
            "window": outcomes(items, now, wait_days).comparison(),
        })
    return sorted(rows, key=lambda row: (-row["window"]["mature"], -row["jobs"], row["name"], row["version"]))


def channel(source: str) -> str:
    """Use the reported channel when available, falling back to the posting source."""
    if source in CHANNEL_LABELS:
        return source
    return CAREER_PAGE if source == "career" or source in ATSES else JOB_BOARD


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
    """Group applications by the channel used for this attempt."""
    groups = {name: Group(f"on a {name}", []) for name in (CAREER_PAGE, JOB_BOARD)}
    for application in applications:
        key = channel(application.submitted_via or application.job.source)
        if key not in groups:
            groups[key] = Group(CHANNEL_LABELS[key], [])
        groups[key].applications.append(application)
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
        if days is None:
            label = UNKNOWN_TIMING if application.submission_known else "submission date unknown"
            groups.setdefault(label, Group(label, [])).applications.append(application)
            continue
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


class Lessons:
    """What your applications so far say about the picks, and the score changes that come with it."""

    def __init__(self, settings: dict, ignored: dict[str, int] | None = None, better: tuple[str, str] | None = None):
        self.settings = settings
        # How many applications went unanswered, by company key, at companies that answered none.
        self.ignored = ignored or {}
        # The channel with a higher interview or offer rate and the reason to show.
        self.better = better

    def __bool__(self) -> bool:
        return bool(self.ignored or self.better)

    def rerank(self, matches: list[Match]) -> list[Match]:
        """The matches best first, after the changes learned. Unchanged when nothing was learned."""
        if not self:
            return matches
        return sorted((self._moved(match) for match in matches), key=lambda match: match.score, reverse=True)

    def _moved(self, match: Match) -> Match:
        change, reasons = 0.0, []
        ignored = self.ignored.get(company_key(match.job.company))
        if ignored:
            change -= self.settings["penalty"]
            reasons.append(f"No answer to {ignored} applications here")
        if self.better and channel(match.job.source) == self.better[0]:
            change += self.settings["boost"]
            reasons.append(self.better[1])
        if not reasons:
            return match
        score = min(1.0, max(0.0, match.score + change))
        return Match(match.job, round(score, 3), [*reasons, *match.reasons])


def load_lessons(store: Store, config: Config, now: datetime) -> Lessons:
    """What your applications so far say about the picks. Nothing when learning is off."""
    settings = config.section("learning", LEARNING_DEFAULTS)
    if not settings["enabled"]:
        return Lessons(settings)
    applications = load_applications(store)
    return Lessons(settings, ignored_companies(applications, settings, now),
                   better_channel(applications, now, settings["wait_days"]))


def ignored_companies(applications: list[Application], settings: dict, now: datetime) -> dict[str, int]:
    """Companies that answered none of your applications when at least min_ignored are wait_days old, by key."""
    cutoff = now - timedelta(days=settings["wait_days"])
    companies: dict[str, list[Application]] = {}
    for application in applications:
        key = company_key(application.job.company)
        if key:
            companies.setdefault(key, []).append(application)
    ignored = {}
    for key, found in companies.items():
        waited = [item for item in found if item.submission_known and item.applied <= cutoff]
        heard_back = any(item.answered or item.hiring_team_replied for item in found)
        if len(waited) >= settings["min_ignored"] and not heard_back:
            ignored[key] = len(waited)
    return ignored


def better_channel(applications: list[Application], now: datetime, wait_days: int) -> tuple[str, str] | None:
    """Boost a channel when its interview or offer rate is at least twice the other's."""
    groups = {key: outcomes(group.applications, now, wait_days) for key, group in channels(applications).items()}
    for name, other in ((CAREER_PAGE, JOB_BOARD), (JOB_BOARD, CAREER_PAGE)):
        best, rest = groups[name], groups[other]
        enough = min(best.mature, rest.mature) >= CHANNEL_MIN
        if enough and best.positive and best.positive * rest.mature >= 2 * rest.positive * best.mature:
            reason = (f"Interview or offer within {wait_days} days on {name}s "
                      f"{best.positive}/{best.mature} ({best.rate:.0%}), "
                      f"{other}s {rest.positive}/{rest.mature} ({rest.rate:.0%})")
            return name, reason
    return None
