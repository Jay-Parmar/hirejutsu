"""Resumes and cover notes tailored to one job, made only from the lines in your bullet bank.

Everything here picks and orders what you wrote. Nothing is rewritten or added.
"""

from dataclasses import dataclass

from .bank import Bank
from .models import Job
from .ranking import has_term
from .resume import find_skills, spellings, term_pattern


@dataclass
class Wanted:
    """What a job asks for: the skills it names, each with all its spellings."""

    skills: dict[str, list[tuple[str, bool]]]


def wanted(job: Job, bank: Bank) -> Wanted:
    """The known skills the job names."""
    return Wanted({name: spellings(name) for name in find_skills(f"{job.title}\n{job.description}")})


def summary(bank: Bank, want: Wanted) -> str:
    """The summary line that names the most of the job's skills. The first one wins a tie."""
    return max(bank.summaries, key=lambda line: len(shown(line, want)), default="")


def shown(text: str, want: Wanted) -> list[str]:
    """The job's skills that text names."""
    return [skill for skill, spelled in want.skills.items() if shows(text, spelled)]


def shows(text: str, spelled: list[tuple[str, bool]]) -> bool:
    """True if text names a skill in any of its spellings."""
    lowered = text.lower()
    return any(
        term_pattern(spelling, True).search(text) if exact else has_term(lowered, spelling.lower())
        for spelling, exact in spelled
    )
