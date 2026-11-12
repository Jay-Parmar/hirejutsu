"""How well a resume fits a job: the job's skills it shows, the ones it doesn't and which version fits best."""

from .models import Job
from .resume import find_skills, spellings, term_pattern

# The parts of a job post, the one that matters most first.
PARTS = ("required", "other", "nice to have")
REQUIRED, OTHER, OPTIONAL = PARTS


def job_skills(job: Job, skills: list[str]) -> list[tuple[str, str]]:
    """The skills a job names, from the built-in list and your skills, each with the part of the post it is in."""
    names = list(dict.fromkeys([*find_skills(f"{job.title}\n{job.description}"), *map(_name, skills)]))
    spelled = {name: spellings(name) for name in names}
    found = dict.fromkeys(_named(job.title, spelled), OTHER)
    for line in job.description.splitlines():
        for name in _named(line, spelled):
            found.setdefault(name, OTHER)
    return list(found.items())


def _name(skill: str) -> str:
    """The name of a skill in the built-in list, which spellings gives first, or the skill as you wrote it."""
    return spellings(skill)[0][0]


def _named(line: str, spelled: dict[str, list[tuple[str, bool]]]) -> list[str]:
    """The skills a line names in any of their spellings."""
    return [
        name for name, terms in spelled.items() if any(term_pattern(term, exact).search(line) for term, exact in terms)
    ]
