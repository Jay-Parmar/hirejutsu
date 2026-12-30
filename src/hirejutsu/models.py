"""Data types shared across the app."""

import re
from dataclasses import dataclass, field
from datetime import datetime

from .destinations import posting_for


@dataclass
class Job:
    source: str
    external_id: str
    title: str
    company: str
    url: str
    location: str = ""
    remote: bool | None = None
    description: str = ""
    posted_at: datetime | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str = ""
    salary_period: str = ""
    employment_type: str = ""
    department: str = ""
    tags: list[str] = field(default_factory=list)
    id: int | None = None
    status: str = "new"
    status_at: datetime | None = None
    note: str = ""
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    # When a career page that lists every job stopped listing this one.
    closed_at: datetime | None = None
    # When this job was first seen, or an earlier copy of it if it was taken down and posted again.
    listed_since: datetime | None = None
    # Listing fingerprint carried into fresh detail responses. Never renewed on cache hits.
    detail_revision: str = field(default="", compare=False, repr=False)

    @property
    def key(self) -> str:
        return f"{self.source}:{self.external_id}"

    @property
    def posting_key(self) -> str:
        """The posting identity across sources, falling back to the source record."""
        posting = posting_for(self.url)
        return posting[1] if posting else self.key

    @property
    def fingerprint(self) -> str:
        """Company and title for spotting likely reposts on the same site."""
        title = re.sub(r"[^\w+#]+", "", self.title.casefold())
        return f"{_squash(self.company)}|{title}"


def _squash(text: str) -> str:
    text = re.sub(r"\b(inc|llc|ltd|limited|corp|gmbh|pvt|private)\b", "", text.lower())
    return re.sub(r"[^a-z0-9]+", "", text)


@dataclass
class Profile:
    text: str = ""
    skills: list[str] = field(default_factory=list)
    titles: list[str] = field(default_factory=list)
    years: float | None = None
    locations: list[str] = field(default_factory=list)


@dataclass
class Match:
    job: Job
    score: float
    reasons: list[str] = field(default_factory=list)
