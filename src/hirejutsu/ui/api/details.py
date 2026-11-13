"""Your details: applicant.yaml, which application forms and the emails hirejutsu drafts use."""

import re

import yaml

from ...applicant import EMAIL, applicant_path, found_in_resume, load_applicant, template, text
from ...config import Config
from ...errors import HirejutsuError
from ...resume import read_text, resume_path
from ...yamlfile import comments, update_file
from ..routes import ApiError, Request, route

# The details at the top of applicant.yaml, with their labels.
YOU = [("first_name", "First name"), ("last_name", "Last name"), ("email", "Email"), ("phone_code", "Country code"),
       ("phone", "Phone")]
# The groups of the screen, each with its section of applicant.yaml and its keys there. Address, links and answers
# also show any other key the file has.
GROUPS = [
    ("You", "", YOU),
    ("Address", "address", [("line1", "Street"), ("city", "City"), ("state", "State"),
                            ("postal_code", "Postal code"), ("country", "Country")]),
    ("Links", "links", [("linkedin", "LinkedIn"), ("github", "GitHub"), ("portfolio", "Portfolio")]),
    ("Answers to common questions", "answers", [
        ("how_did_you_hear", "How you heard of the job"), ("notice_period", "Notice period"),
        ("current_salary", "Current salary"), ("expected_salary", "Expected salary"),
        ("authorized_to_work", "Authorized to work"), ("needs_sponsorship", "Needs sponsorship"),
        ("willing_to_relocate", "Willing to relocate"), ("worked_here_before", "Worked here before"),
        ("gender", "Gender"), ("ethnicity", "Ethnicity"), ("veteran_status", "Veteran status"),
        ("disability", "Disability"),
    ]),
]
# The lists of the screen: the key, its name, the button that adds an entry, and the keys of an entry.
LISTS = [
    ("work", "Jobs", "Add a job", [("title", "Title"), ("company", "Company"), ("location", "Location"),
                                   ("start", "Start"), ("end", "End"), ("description", "What you did")]),
    ("education", "Schools", "Add a school", [("school", "School"), ("degree", "Degree"),
                                              ("field_of_study", "Field of study"), ("start", "Start"),
                                              ("end", "End"), ("grade", "Grade")]),
]
# Where the details found in a resume go on the screen.
FOUND = {"linkedin": "links.linkedin", "github": "links.github"}
# A phone number without its country code, the country code, and a key of applicant.yaml.
PHONE = re.compile(r"[\d ().-]{6,20}")
CODE = re.compile(r"\+?\d{1,4}")
NAME = re.compile(r"[A-Za-z_][\w-]*")


@route("GET", "/api/details")
def details(request: Request) -> dict:
    """Your details as the screen shows them: from applicant.yaml, or for a new one from the starter file, with
    what your resume gives to start from."""
    config = request.app.config
    path = applicant_path(config)
    new = not path.exists()
    if not new:
        # A file hirejutsu can't use is refused here, with what is wrong with it.
        load_applicant(config)
    data = yaml.safe_load(template() if new else path.read_text(encoding="utf-8")) or {}
    hints = comments(template())
    return {
        "file": str(path),
        "new": new,
        "found": found(config) if new else {},
        "groups": [group(name, section, keys, data, hints) for name, section, keys in GROUPS],
        "lists": [listed(key, name, add, keys, data, hints) for key, name, add, keys in LISTS],
    }


@route("POST", "/api/details")
def save(request: Request) -> dict:
    """Save the details in values that changed, by key like links.github. When one is wrong none is saved, and the
    answer has what is wrong with each, by key."""
    sent = request.body.get("values")
    if not isinstance(sent, dict) or not all(isinstance(value, str) for value in sent.values()):
        raise ApiError("Send your details as text")
    for key in sent:
        if not known(key):
            raise ApiError(f"Unknown detail {key}")
    values = {key: value.strip() for key, value in sent.items()}
    checked = {key: mistake(key, value) for key, value in values.items()}
    errors = {key: problem for key, problem in checked.items() if problem}
    if errors:
        return {"errors": errors}
    path = applicant_path(request.app.config)
    data = yaml.safe_load(path.read_text(encoding="utf-8") if path.exists() else template()) or {}
    changes = {tuple(key.split(".")): value or None for key, value in values.items() if current(data, key) != value}
    if changes:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(template(), encoding="utf-8")
        update_file(path, changes)
    return {"saved": [".".join(key) for key in changes]}


def known(key: str) -> bool:
    """True for a key the screen shows: one it names, or any in address, links and answers."""
    section, _, name = key.rpartition(".")
    if not section:
        return key in dict(YOU)
    return section in ("address", "links", "answers") and bool(NAME.fullmatch(name))


def mistake(key: str, value: str) -> str:
    """What is wrong with a detail, or "" when nothing is."""
    if not value:
        return ""
    if key == "email" and not EMAIL.fullmatch(value):
        return "Enter an email address, like asha@example.com"
    if key == "phone" and not PHONE.fullmatch(value):
        return "Use digits, spaces and dashes, without the country code"
    if key == "phone_code" and not CODE.fullmatch(value):
        return "Enter a country code, like +91"
    if key.startswith("links.") and not value.lower().startswith(("http://", "https://")):
        return "Start the link with https://"
    return ""


def current(data: dict, key: str) -> str:
    """A detail in what applicant.yaml holds, as text."""
    section, _, name = key.rpartition(".")
    values = data.get(section) if section else data
    return text(values.get(name)) if isinstance(values, dict) else ""


def group(name: str, section: str, keys: list, data: dict, hints: dict) -> dict:
    """A group of details with the value of each. Address, links and answers also show the other keys in the file."""
    values = data.get(section) if section else data
    values = values if isinstance(values, dict) else {}
    labels = dict(keys)
    if section:
        labels.update({key: key.replace("_", " ").capitalize() for key in values
                       if isinstance(key, str) and key not in labels})
    fields = []
    for key, label in labels.items():
        full = f"{section}.{key}" if section else key
        fields.append({"key": full, "label": label, "kind": "text", "hint": hints.get(full, ""),
                       "value": text(values.get(key))})
    return {"name": name, "hint": hints.get(section, ""), "fields": fields}


def listed(key: str, name: str, add: str, keys: list, data: dict, hints: dict) -> dict:
    """Jobs or schools: the keys of an entry and each filled in entry of the file."""
    return {
        "key": key, "name": name, "add": add, "hint": hints.get(key, ""),
        "fields": [{"key": field, "label": label, "kind": "long" if field == "description" else "text"}
                   for field, label in keys],
        "entries": [{field: text(entry.get(field)) for field, _ in keys} for entry in data.get(key) or []
                    if isinstance(entry, dict) and any(text(value) for value in entry.values())],
    }


def found(config: Config) -> dict:
    """What your resume gives for a new applicant.yaml, by the keys of the screen, as applicant --edit fills in."""
    try:
        resume = read_text(resume_path(config))
    except HirejutsuError:
        return {}
    return {FOUND.get(key, key): value for key, value in found_in_resume(resume).items()}
