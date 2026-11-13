"""How well a resume fits a job: the job's skills it shows, the ones it doesn't and which version fits best."""

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from .config import Config
from .errors import HirejutsuError
from .models import Job, Match, Profile
from .ranking import NEUTRAL, RANKING_DEFAULTS, cosine, tfidf_vector, word_counts
from .resume import find_skills, read_version, resume_paths, spellings, term_pattern

log = logging.getLogger(__name__)

# The parts of a job post, the one that matters most first. A skill named in more than one counts in the first.
PARTS = ("required", "other", "nice to have")
REQUIRED, OTHER, OPTIONAL = PARTS
# Words in a heading that starts the part of a post saying what the job requires.
REQUIRED_WORDS = re.compile(
    r"\b(requirements?|required|must[- ]haves?|qualifications|what you(?:['\u2019]ll| will)? need|looking for"
    r"|who you are|about you)\b",
    re.IGNORECASE,
)
# Words in a heading that starts a nice to have part, or in a line whose skills are nice to have, as in
# "Kubernetes is a plus".
OPTIONAL_WORDS = re.compile(
    r"\b(nice[- ]to[- ]haves?|good[- ]to[- ]haves?|bonus|preferred|preferably|a plus|pluses|desirable|desired"
    r"|an advantage|ideally)\b",
    re.IGNORECASE,
)
# How much a skill the job names counts toward a resume's fit, by the part of the post it is in.
PART_WEIGHTS = {REQUIRED: 2, OTHER: 1, OPTIONAL: 0.5}
# Most skills a pick's reason names.
MAX_MISSING = 3
# The mark at the start of a list item, left out when a resume line is shown.
BULLET = re.compile(r"^[-*\N{BULLET}\N{WHITE BULLET}]\s*")
# Most characters of a resume line shown. A longer line is cut around the skill it shows.
SHOWN = 100


@dataclass
class Fit:
    """How one resume fits a job."""

    path: Path
    # From 0 to 1, higher for a resume that fits better.
    score: float = 0.0
    # The job's skills the resume shows, each with the line of the resume that shows it.
    shown: list[tuple[str, str]] = field(default_factory=list)
    # The job's skills the resume doesn't show, each with the part of the post it is in.
    missing: list[tuple[str, str]] = field(default_factory=list)


def add_best_resume(matches: list[Match], profile: Profile, config: Config) -> list[Match]:
    """Each match with a reason naming the resume that fits it best and what the job asks that it doesn't show."""
    resumes = resume_texts(config, profile, strict=False)
    named = []
    for match in matches:
        line = reason(fits(match.job, resumes, profile.skills)[0], versions=len(resumes) > 1)
        named.append(Match(match.job, match.score, [*match.reasons, line]) if line else match)
    return named


def resume_texts(config: Config, profile: Profile, strict: bool = True) -> dict[Path, str]:
    """The text of your resume, read for the profile, and of each version under resumes, by path.

    Unless strict, a version that can't be read is left out with a warning.
    """
    main, *versions = resume_paths(config)
    texts = {main: profile.text}
    for path in versions:
        try:
            texts[path] = read_version(path)
        except HirejutsuError as exc:
            if strict:
                raise
            log.warning("Choosing the best resume without %s: %s", path.name, exc)
    return texts


def reason(fit: Fit, versions: bool) -> str:
    """Like "Best resume: backend.pdf; missing: Go, Kubernetes", with up to MAX_MISSING skills the job asks for.

    With no versions to choose from it only says what your resume misses, or nothing when it misses nothing.
    """
    missing = ", ".join([skill for skill, part in fit.missing if part != OPTIONAL][:MAX_MISSING])
    if not versions:
        return f"Missing from your resume: {missing}" if missing else ""
    best = f"Best resume: {fit.path.name}"
    return f"{best}; missing: {missing}" if missing else best


def fits(job: Job, resumes: dict[Path, str], skills: list[str]) -> list[Fit]:
    """How each resume, given as text by path, fits the job, best first."""
    asked = job_skills(job, skills)
    found = [resume_fit(path, text, job, asked) for path, text in resumes.items()]
    # A tie keeps the order of resumes, so your resume comes before a version that fits as well.
    return sorted(found, key=lambda fit: fit.score, reverse=True)


def resume_fit(path: Path, text: str, job: Job, asked: list[tuple[str, str]]) -> Fit:
    """How a resume fits a job, given the skills the job names with the part of the post each is in."""
    lines = [BULLET.sub("", line.strip()) for line in text.splitlines()]
    fit = Fit(path)
    for skill, part in asked:
        line = _proof(lines, spellings(skill))
        if line:
            fit.shown.append((skill, line))
        else:
            fit.missing.append((skill, part))
    fit.score = _score(asked, fit.missing, text, f"{job.title}\n{job.description}")
    return fit


def _score(asked: list[tuple[str, str]], missing: list[tuple[str, str]], text: str, job_text: str) -> float:
    """The share of the job's skills a resume shows mixed with how close its words are, as ranking mixes them."""
    total = sum(PART_WEIGHTS[part] for _, part in asked)
    skills = 1 - sum(PART_WEIGHTS[part] for _, part in missing) / total if total else NEUTRAL
    ours, theirs = word_counts(text.lower()), word_counts(job_text.lower())
    # With no other jobs to learn from, every word weighs the same.
    same = dict.fromkeys([*ours, *theirs], 1.0)
    words = cosine(tfidf_vector(ours, same), tfidf_vector(theirs, same))
    weights = RANKING_DEFAULTS["weights"]
    return (weights["skills"] * skills + weights["text"] * words) / (weights["skills"] + weights["text"])


def _proof(lines: list[str], terms: list[tuple[str, bool]]) -> str:
    """The first line that names a skill in any of its spellings, cut around it when long, or "" when none does."""
    for line in lines:
        for term, exact in terms:
            found = term_pattern(term, exact).search(line)
            if found:
                return _around(line, found.start())
    return ""


def _around(line: str, start: int) -> str:
    """The line, or SHOWN characters of it from a little before start when it is longer."""
    if len(line) <= SHOWN:
        return line
    begin = max(0, min(start - SHOWN // 3, len(line) - SHOWN))
    end = begin + SHOWN
    return ("..." if begin else "") + line[begin:end] + ("..." if end < len(line) else "")


def job_skills(job: Job, skills: list[str]) -> list[tuple[str, str]]:
    """The skills a job names, from the built-in list and your skills, each with the part of the post it is in.

    Skills in a required part come first and those only in a nice to have part last.
    """
    yours = [_name(skill) for skill in skills if skill.strip()]
    names = list(dict.fromkeys([*find_skills(f"{job.title}\n{job.description}"), *yours]))
    spelled = {name: spellings(name) for name in names}
    found = dict.fromkeys(_named(job.title, spelled), OTHER)
    part = OTHER
    for line in job.description.splitlines():
        named = _named(line, spelled)
        if not named:
            # A line that names no skill can be a heading.
            part = _heading(line) or part
        here = OPTIONAL if OPTIONAL_WORDS.search(line) else part
        for name in named:
            if name not in found or PARTS.index(here) < PARTS.index(found[name]):
                found[name] = here
    return sorted(found.items(), key=lambda item: PARTS.index(item[1]))


def _name(skill: str) -> str:
    """The name of a skill in the built-in list, which spellings gives first, or the skill as you wrote it."""
    return spellings(skill)[0][0]


def _named(line: str, spelled: dict[str, list[tuple[str, bool]]]) -> list[str]:
    """The skills a line names in any of their spellings."""
    return [
        name for name, terms in spelled.items() if any(term_pattern(term, exact).search(line) for term, exact in terms)
    ]


def _heading(line: str) -> str | None:
    """The part of the post a heading starts, or None for a line that is not a heading."""
    line = line.strip()
    if line.startswith(("-", "\N{BULLET}")) or line.startswith("*") and not line.startswith("**"):
        return None
    marked = line.startswith(("#", "**")) or line.rstrip("*").endswith(":")
    if not marked and len(line.split()) > 5:
        return None
    if OPTIONAL_WORDS.search(line):
        return OPTIONAL
    if REQUIRED_WORDS.search(line):
        return REQUIRED
    return OTHER if marked else None
