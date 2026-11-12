"""The bullet bank: your resume as true lines to pick from, kept in resume.yaml in the data folder."""

import re
from dataclasses import dataclass, field, fields
from pathlib import Path

import yaml

from .applicant import School, text
from .errors import ConfigError
from .resume import DATE_RANGE, TITLE_SEPARATORS, TITLE_WORDS, UNTIL_NOW

SECTIONS = ("summaries", "skills", "work", "projects", "education")
ROLE_FIELDS = ("title", "company", "location", "start", "end", "bullets")
PROJECT_FIELDS = ("name", "link", "bullets")
# Schools are written as in applicant.yaml.
SCHOOL_FIELDS = tuple(item.name for item in fields(School))
# What separates the items of a list on one line. A comma in brackets, as in "AWS (EKS, RDS)", does not.
LIST_SEPARATOR = re.compile(r"[,;|\N{BULLET}\N{MIDDLE DOT}](?![^(]*\))")
# A mark at the start of a line that makes it a bullet. PDFs often turn Word's bullet into U+F0B7.
BULLET = re.compile(
    r"^[-*\N{BULLET}\N{BLACK CIRCLE}\N{WHITE BULLET}\N{TRIANGULAR BULLET}\N{HYPHEN BULLET}\N{BLACK SQUARE}"
    r"\N{BLACK SMALL SQUARE}\N{EN DASH}\N{EM DASH}\N{CHECK MARK}\U0000f0b7\U0000f0a7]\s*"
)
# Resume headings, and the section of the bank their lines go to. "other" is for those it has no place for.
HEADINGS = {
    "summaries": r"(professional |career )?(summary|profile)|objective|about( me)?",
    "skills": r"(technical |key |core )?skills( and tools)?|(core )?competencies|technologies|tech stack",
    "work": r"(work |professional |relevant )?experience|employment( history)?|(work|career) history|internships?",
    "projects": r"(personal |selected |side |key |academic )?projects",
    "education": r"education|academics|academic background|qualifications",
    "other": r"certifications?|certificates|awards?|achievements|honou?rs( and awards)?|publications|languages"
             r"|interests|hobbies|volunteering|activities|courses|training|references",
}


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


def from_resume(resume: str) -> tuple[Bank, list[str]]:
    """A bank with the lines of a resume put where they seem to belong, and the lines that fit nowhere."""
    bank, left = Bank(), []
    for section, lines in _sections(resume):
        if section == "summaries":
            bank.summaries += _summary_lines(lines)
        elif section == "skills":
            bank.skills.update(_skill_groups(lines))
        elif section == "work":
            bank.work += [_role(heading, bullets) for heading, bullets in _entries_of(lines)]
        elif section == "other":
            left += lines
    return bank, left


def _sections(resume: str) -> list[tuple[str, list[str]]]:
    """The lines of a resume under the heading above them. Lines above the first heading come under ""."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in resume.splitlines():
        # Markdown resumes mark headings with # and bold text with **.
        line = re.sub(r"^#+\s*|\*\*", "", line.strip())
        section = _heading(line)
        if section:
            sections.append((section, []))
        elif line:
            sections[-1][1].append(line)
    return sections


def _heading(line: str) -> str | None:
    """The section of the bank a resume heading stands for, or None when the line is no heading."""
    words = " ".join(re.sub(r"[^a-z]", " ", line.lower().replace("&", " and ")).split())
    return next((section for section, pattern in HEADINGS.items() if re.fullmatch(pattern, words)), None)


def _summary_lines(lines: list[str]) -> list[str]:
    """The lines of a summary joined into one, then each of its bullets."""
    paragraph = " ".join(line for line in lines if not BULLET.match(line))
    return ([paragraph] if paragraph else []) + [BULLET.sub("", line) for line in lines if BULLET.match(line)]


def _skill_groups(lines: list[str]) -> dict[str, list[str]]:
    """Skills by group, from lines like "Languages: Python, Go". Without group names they go under ""."""
    groups: dict[str, list[str]] = {}
    group = ""
    for number, line in enumerate(lines):
        line = BULLET.sub("", line)
        label, colon, rest = line.partition(":")
        if colon and len(label.split()) <= 4:
            group, line = label.strip(), rest
        elif number == 0 or not lines[number - 1].endswith(","):
            group = ""
        groups.setdefault(group, []).extend(split_list(line))
    if "" in groups and len(groups) > 1:
        groups["Other"] = groups.pop("")
    return groups


def _entries_of(lines: list[str]) -> list[tuple[str, list[str]]]:
    """The entries of a section as (heading, bullets). A heading can take two lines and a bullet can wrap."""
    entries: list[list] = [["", []]]
    for line in lines:
        heading, bullets = entries[-1]
        if BULLET.match(line):
            bullets.append(BULLET.sub("", line))
        elif bullets and (line[0].islower() or bullets[-1].endswith(",")):
            # A bullet that went on to the next line.
            bullets[-1] += " " + line
        elif _starts_entry(line, heading, bullets):
            entries.append([line, []])
        elif bullets or (DATE_RANGE.search(heading) and (line.endswith(".") or len(line.split()) > 8)):
            # A bullet without a mark, as text taken from a PDF often has.
            bullets.append(line)
        else:
            entries[-1][0] = f"{heading} | {line}" if heading else line
    return [(heading, bullets) for heading, bullets in entries if heading or bullets]


def _starts_entry(line: str, heading: str, bullets: list[str]) -> bool:
    """True if a line without a bullet mark begins the next job, project or school."""
    if bullets:
        return bool(DATE_RANGE.search(line)) or any(_is_title(part) for part in _parts(line))
    return bool(DATE_RANGE.search(line) and DATE_RANGE.search(heading))


def _role(heading: str, bullets: list[str]) -> Role:
    """A job from a heading like "Senior Engineer | Acme | Pune | Jan 2021 - Present", and its bullets."""
    start, end, rest = _dates(heading)
    parts = _parts(rest)
    title = next((part for part in parts if _is_title(part)), parts[0] if parts else "")
    others = [part for part in parts if part != title]
    company = others[0] if others else ""
    return Role(title, company, ", ".join(others[1:]), start, end, [Bullet(line) for line in bullets])


def _dates(heading: str) -> tuple[str, str, str]:
    """The start and end of the dates in a heading, and the heading without them. An end at present is ""."""
    found = DATE_RANGE.search(heading)
    if not found:
        return "", "", heading
    end = "" if re.fullmatch(UNTIL_NOW, found.group(2), re.IGNORECASE) else found.group(2)
    return found.group(1).strip(" ,"), end.strip(" ,"), f"{heading[:found.start()]} | {heading[found.end():]}"


def _parts(heading: str) -> list[str]:
    """The parts of a heading between separators like | , ( and " at "."""
    return [part.strip() for part in TITLE_SEPARATORS.split(heading) if part.strip()]


def _is_title(part: str) -> bool:
    """True for a short, capitalized part with a job title word, like "Senior Engineer"."""
    word = TITLE_WORDS.search(part)
    return bool(word) and word.group()[0].isupper() and part[0].isupper() and len(part.split()) <= 6
