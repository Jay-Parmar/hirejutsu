"""Setup: what a new user needs before the first picks, a config and a resume hirejutsu can read."""

import base64
import re
import tempfile
from pathlib import Path

from ...config import CONFIG_NAME, Config, init_home, load_config
from ...errors import HirejutsuError
from ...resume import load_profile, read_text
from ...yamlfile import update_file
from ..routes import ApiError, Request, route

# The kinds of resume hirejutsu reads, and the largest the setup takes, in bytes.
KINDS = (".pdf", ".docx", ".txt", ".md")
MAX_RESUME = 5_000_000
PROGRESS = ".setup-step"
# Names Windows keeps for devices. No file can have one, whatever its extension.
DEVICES = {"CON", "PRN", "AUX", "NUL", *(f"COM{number}" for number in range(1, 10)),
           *(f"LPT{number}" for number in range(1, 10))}


@route("GET", "/api/setup")
def setup(request: Request) -> dict:
    """Whether a new user needs the setup, where the data folder is and what was read from the resume."""
    app = request.app
    resume = read_resume(app.config)
    needed = not (app.home / CONFIG_NAME).exists() or not resume["read"]
    result = {"needed": needed, "folder": str(app.home), "resume": resume}
    if not needed:
        try:
            step = (app.home / PROGRESS).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return result
        if step in ("search", "details"):
            result["step"] = step
    return result


@route("POST", "/api/setup/progress")
def progress(request: Request) -> dict:
    """Remember the next unfinished step for a new profile."""
    step = request.text("step")
    path = request.app.home / PROGRESS
    if step not in ("details", "done"):
        raise ApiError("Unknown setup step")
    if step == "done":
        path.unlink(missing_ok=True)
    elif path.exists():
        path.write_text(step, encoding="utf-8")
        return {"step": step}
    return {}


@route("POST", "/api/setup/resume")
def choose_resume(request: Request) -> dict:
    """Keep the resume chosen in the setup in the data folder, and make it the one hirejutsu reads.

    The file comes as base64 text in data, and name is its own name, of which only a clean version is used. A
    different file of that name is only written over with replace true. Until then the answer names it.
    """
    name = file_name(request.text("name"))
    data = decoded(request.text("data"))
    home = request.app.home
    if (home / name).exists() and (home / name).read_bytes() != data and request.body.get("replace") is not True:
        return {"exists": name}
    check_text(name, data)
    onboarding = not (home / CONFIG_NAME).exists() or not read_resume(request.app.config)["read"]
    init_home(home)
    (home / name).write_bytes(data)
    update_file(home / CONFIG_NAME, {("resume",): name})
    if onboarding or (home / PROGRESS).exists():
        (home / PROGRESS).write_text("search", encoding="utf-8")
    return read_resume(load_config(home))


def read_resume(config: Config) -> dict:
    """The resume's file name and what was read from it, or why it can't be read. One not there yet has no problem."""
    path = config.path(config.get("resume", "resume.pdf"))
    if not path.exists():
        return {"name": path.name, "read": False, "problem": ""}
    try:
        profile = load_profile(config)
    except HirejutsuError as exc:
        return {"name": path.name, "read": False, "problem": str(exc)}
    return {"name": path.name, "read": True, "skills": profile.skills, "titles": profile.titles,
            "years": profile.years}


def file_name(sent: str) -> str:
    """The name to keep a resume under: its own name without any folders, in letters, digits, spaces, dots,
    dashes and underscores, with an extension hirejutsu reads."""
    stem, dot, extension = re.split(r"[\\/]", sent)[-1].rpartition(".")
    extension = f".{extension.lower()}"
    if not dot or extension not in KINDS:
        raise ApiError("Choose a .pdf, .docx, .txt or .md file")
    stem = re.sub(r"[^\w.-]+", " ", stem).strip(" .-")[:80].strip(" .-")
    # Windows takes "con .old.pdf" for the device too, so spaces before the first dot don't count.
    if stem.split(".")[0].strip().upper() in DEVICES:
        stem = f"resume {stem}"
    return f"{stem or 'resume'}{extension}"


def decoded(data: str) -> bytes:
    """The file a request sent as base64 text."""
    try:
        found = base64.b64decode(data, validate=True)
    except ValueError as exc:
        raise ApiError("The file did not arrive whole. Choose it again.") from exc
    if not found:
        raise ApiError("That file is empty")
    if len(found) > MAX_RESUME:
        raise ApiError("That file is over 5 MB. Choose a smaller one.")
    return found


def check_text(name: str, data: bytes) -> None:
    """Refuse a resume hirejutsu can't read text from, before it is kept."""
    with tempfile.TemporaryDirectory() as folder:
        trial = Path(folder) / name
        trial.write_bytes(data)
        try:
            text = read_text(trial)
        except HirejutsuError as exc:
            raise ApiError(str(exc).replace(str(trial), name)) from exc
        except Exception as exc:
            # A broken file can trip the PDF and Word readers in ways of their own.
            raise ApiError(f"Can't read {name}. Save it again from your editor, or use a .docx or .txt file.") from exc
    if not text.strip():
        raise ApiError(f"No text found in {name}")
