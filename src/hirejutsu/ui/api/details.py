"""Your details: applicant.yaml, which application forms and the emails hirejutsu drafts use."""

import yaml

from ...applicant import applicant_path, found_in_resume, load_applicant, template, text
from ...config import Config
from ...errors import HirejutsuError
from ...resume import read_text, resume_path
from ...yamlfile import comments
from ..routes import Request, route

# The groups of the screen, each with its keys in applicant.yaml and their labels. Address, links and answers
# also show any other key the file has.
GROUPS = [
    ("You", "", [("first_name", "First name"), ("last_name", "Last name"), ("email", "Email"),
                 ("phone_code", "Country code"), ("phone", "Phone")]),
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
