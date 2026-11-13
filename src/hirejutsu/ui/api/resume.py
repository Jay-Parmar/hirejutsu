"""Your resume: what hirejutsu read from it, as hirejutsu resume shows it, its other versions and your bullet bank."""

from pathlib import Path

from ... import tailor
from ...bank import load_bank
from ...commands.resume import FEW_SKILLS
from ...config import Config
from ...errors import HirejutsuError
from ...followups import count
from ...resume import find_skills, load_profile, read_version, resume_path, resume_paths
from ..routes import Request, route


@route("GET", "/api/resume")
def resume(request: Request) -> dict:
    """What hirejutsu has from your resume, where your settings win, then its other versions and your bullet bank."""
    config = request.app.config
    return {"read": read(config), "versions": versions(config), "bank": bank(config)}


def read(config: Config) -> dict:
    """The skills, titles, years and places hirejutsu has from your resume, or why it can't read it."""
    try:
        path = resume_path(config)
        profile = load_profile(config)
    except HirejutsuError as exc:
        return {"problem": str(exc)}
    return {
        "problem": "",
        "file": path.name,
        "path": str(path),
        "characters": len(profile.text),
        "skills": profile.skills,
        "titles": profile.titles,
        "years": "unknown" if profile.years is None else f"{profile.years:g}",
        "places": profile.locations,
        "few": len(profile.skills) < FEW_SKILLS,
    }


def versions(config: Config) -> dict:
    """The other versions of your resume under resumes, each with the skills it shows or why it can't be read."""
    try:
        paths = resume_paths(config)[1:]
    except HirejutsuError as exc:
        return {"problem": str(exc), "files": []}
    return {"problem": "", "files": [version(path) for path in paths]}


def version(path: Path) -> dict:
    """One version of your resume: its file and the skills it shows, or why it can't be read."""
    try:
        text = read_version(path)
    except HirejutsuError as exc:
        return {"name": path.name, "skills": [], "problem": str(exc)}
    return {"name": path.name, "skills": find_skills(text), "problem": ""}


def bank(config: Config) -> dict:
    """Your bullet bank, which Tailor resume picks from: whether it is there, what is in it or what is wrong."""
    try:
        path = tailor.bank_path(config)
    except HirejutsuError as exc:
        return {"name": "", "path": "", "there": False, "line": "", "problem": str(exc)}
    found = {"name": path.name, "path": str(path), "there": path.exists(), "line": "", "problem": ""}
    if not found["there"]:
        return found
    try:
        entries = load_bank(path)
    except HirejutsuError as exc:
        return {**found, "problem": str(exc)}
    bullets = sum(len(entry.bullets) for entry in [*entries.work, *entries.projects])
    if not bullets:
        return {**found, "line": f"No bullets in {path.name} yet. Add yours under work."}
    line = (f"{count(len(entries.work), 'job')}, {count(bullets, 'bullet')}, {count(len(entries.projects), 'project')} "
            f"and {count(len(entries.education), 'school')} in {path.name}.")
    return {**found, "line": line}
