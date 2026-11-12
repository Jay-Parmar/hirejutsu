"""The bullet bank: your resume as true lines to pick from, kept in resume.yaml in the data folder."""

import re
from dataclasses import dataclass, field, fields
from pathlib import Path

import yaml

from .applicant import School, text
from .errors import ConfigError

SECTIONS = ("summaries", "skills", "work", "projects", "education")
ROLE_FIELDS = ("title", "company", "location", "start", "end", "bullets")
PROJECT_FIELDS = ("name", "link", "bullets")
# Schools are written as in applicant.yaml.
SCHOOL_FIELDS = tuple(item.name for item in fields(School))
# What separates the items of a list on one line. A comma in brackets, as in "AWS (EKS, RDS)", does not.
LIST_SEPARATOR = re.compile(r"[,;|•·](?![^(]*\))")


@dataclass
class Bullet:
    text: str
    # Words the bullet shows without naming them. They count when matching a job and are never printed.
    tags: list[str] = field(default_factory=list)


@dataclass
class Role:
    title: str
    company: str = ""
    location: str = ""
    start: str = ""
    end: str = ""
    bullets: list[Bullet] = field(default_factory=list)


@dataclass
class Project:
    name: str
    link: str = ""
    bullets: list[Bullet] = field(default_factory=list)


@dataclass
class Bank:
    summaries: list[str] = field(default_factory=list)
    skills: dict[str, list[str]] = field(default_factory=dict)
    work: list[Role] = field(default_factory=list)
    projects: list[Project] = field(default_factory=list)
    education: list[School] = field(default_factory=list)


def load_bank(path: Path) -> Bank:
    """Everything in the bank file. A mistake is reported with the entry it is in."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"Cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must contain a mapping at the top level")
    unknown = [key for key in data if key not in SECTIONS]
    if unknown:
        raise ConfigError(f"Unknown section '{unknown[0]}' in {path}. Use {', '.join(SECTIONS)}.")
    return Bank(
        summaries=_summaries(data.get("summaries"), path),
        skills=_skills(data.get("skills"), path),
        work=[Role(**entry) for entry in _entries(data, "work", ROLE_FIELDS, "title", path)],
        projects=[Project(**entry) for entry in _entries(data, "projects", PROJECT_FIELDS, "name", path)],
        education=[School(**entry) for entry in _entries(data, "education", SCHOOL_FIELDS, "school", path)],
    )


def split_list(line: str) -> list[str]:
    """The items of a line like "Python, Go, AWS (EKS, RDS)"."""
    items = (item.rstrip(" .").strip() for item in LIST_SEPARATOR.split(line))
    return [item for item in items if item]


def _summaries(value, path: Path) -> list[str]:
    """The summary lines. A single one can be written as text."""
    if value is None:
        return []
    if isinstance(value, str):
        return [text(value)]
    if not isinstance(value, list):
        raise ConfigError(f"'summaries' in {path} must be a list of lines")
    return [text(line) for line in value if text(line)]


def _skills(value, path: Path) -> dict[str, list[str]]:
    """Skills by group. A plain list is one group named ""."""
    if value is None:
        return {}
    groups = value if isinstance(value, dict) else {"": value}
    return {text(group): _skill_names(names, path) for group, names in groups.items()}


def _skill_names(value, path: Path) -> list[str]:
    """A list of skills, or one line of them."""
    if isinstance(value, str):
        return split_list(value)
    if value is not None and not isinstance(value, list):
        raise ConfigError(f"'skills' in {path} must be a list, or groups like Languages: [Python, Go]")
    return [text(name) for name in value or [] if text(name)]


def _entries(data: dict, key: str, names: tuple, required: str, path: Path) -> list[dict]:
    """The filled in entries of a list section as text, with their bullets. Empty entries are skipped."""
    items = data.get(key) or []
    if not isinstance(items, list):
        raise ConfigError(f"'{key}' in {path} must be a list")
    entries = []
    for number, item in enumerate(items, start=1):
        where = f"'{key}' entry {number} in {path}"
        if not isinstance(item, dict):
            raise ConfigError(f"{where} must be a mapping")
        unknown = [name for name in item if name not in names]
        if unknown:
            raise ConfigError(f"Unknown setting '{unknown[0]}' in {where}")
        entry = {name: text(value) for name, value in item.items() if name != "bullets"}
        if "bullets" in names:
            entry["bullets"] = _bullets(item.get("bullets"), where)
        if not any(entry.values()):
            continue
        if not entry.get(required):
            raise ConfigError(f"{where} needs a {required}")
        entries.append(entry)
    return entries


def _bullets(items, where: str) -> list[Bullet]:
    """The bullets of an entry, leaving out empty ones."""
    if items is None:
        return []
    if not isinstance(items, list):
        raise ConfigError(f"The bullets in {where} must be a list")
    return [_bullet(item, where) for item in items if text(item)]


def _bullet(item, where: str) -> Bullet:
    """A bullet written as text, or as text with tags."""
    if not isinstance(item, dict):
        return Bullet(text(item))
    unknown = [name for name in item if name not in ("text", "tags")]
    if unknown:
        # YAML reads "Led the team: five people" as a setting named "Led the team".
        raise ConfigError(f"Unknown setting '{unknown[0]}' in a bullet of {where}. "
                          "Put quotes around a bullet that has a colon in it.")
    tags = item.get("tags") or []
    tags = [tags] if isinstance(tags, str) else tags
    if not isinstance(tags, list):
        raise ConfigError(f"The tags of a bullet in {where} must be a list")
    bullet = Bullet(text(item.get("text")), [text(tag) for tag in tags])
    if not bullet.text:
        raise ConfigError(f"A bullet in {where} has no text")
    return bullet
