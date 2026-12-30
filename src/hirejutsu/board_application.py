"""Opt-in native forms on SmartRecruiters, Workable and Recruitee."""

import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from . import browser, verified_application
from .applicant import Applicant
from .destinations import board_target, manual_destination
from .fill import contact, phone_and_place
from .forms import Field, Report
from .verified_application import Handoff, ManualReview, VerifiedPage

FORM_WAIT = 10
NAMES = {
    "smartrecruiters": {
        "firstName": "first_name", "lastName": "last_name", "email": "email",
        "resume": "resume", "phoneNumber": "phone", "coverLetter": "cover_letter",
    },
    "workable": {
        "firstname": "first_name", "lastname": "last_name", "email": "email",
        "resume": "resume", "phone": "phone", "cover_letter": "cover_letter",
    },
    "recruitee": {
        "candidate[name]": "name", "candidate[email]": "email", "candidate[cv]": "resume",
        "candidate[phone]": "phone", "candidate[cover_letter]": "cover_letter",
    },
}
FIELDS = {
    "first_name": ("text", {"first name"}),
    "last_name": ("text", {"last name"}),
    "name": ("text", {"name", "full name"}),
    "email": ("email", {"email", "email address", "e-mail"}),
    "phone": ("tel", {"phone", "phone number"}),
    "resume": ("file", {"resume", "cv", "resume / cv", "résumé"}),
    "cover_letter": ("textarea", {"cover letter"}),
}


def identity_fields(portal: str) -> set[str]:
    return {"name", "email"} if portal == "recruitee" else {"first_name", "last_name", "email"}


def recognize(portal: str, rows: list[dict]) -> list[str] | None:
    """Match the field names, labels and native types without reading values."""
    keys = []
    for row in rows:
        name, label = row.get("name"), row.get("label")
        if not isinstance(name, str) or not isinstance(label, str) or not label.strip():
            return None
        key = NAMES.get(portal, {}).get(name)
        kind = row.get("input_type")
        title = " ".join(label.casefold().split()).rstrip("*").strip()
        if key:
            expected, labels = FIELDS[key]
            if kind != expected or title not in labels:
                return None
        elif re.fullmatch(r"questions\[[A-Za-z0-9_-]{1,64}\]", name) and kind in ("text", "textarea"):
            if not title or any(title in labels for _, labels in FIELDS.values()):
                return None
            key = name
        else:
            return None
        if key in keys:
            return None
        keys.append(key)
    return keys if identity_fields(portal) | {"resume"} <= set(keys) else None


class BoardPage(VerifiedPage):
    reader = "board.js"
    form_selector = "form"
    resume_id = "resume"

    def __init__(self, window: browser.FormPage, url: str):
        super().__init__(window, url)
        self.system, self.posting = manual_destination(url)
        self.identity_fields = identity_fields(self.system)
        self.controls = None
        self.shape = None
        self.pending = None
        self.invalid = []

    def matches(self, link: str) -> bool:
        if manual_destination(link) != (self.system, self.posting):
            return False
        if self.system == "smartrecruiters":
            return urlsplit(link).query == "oga=true"
        return link.rstrip("/") == self.expected_url.rstrip("/")

    def find_form(self, tab) -> list[dict]:
        data = tab.evaluate(browser.script(self.reader), ["fields", [self.form, self.controls]])
        self.verify_destination()
        if not data and self.form is None:
            return []
        if not data or data.get("changed"):
            raise ManualReview("form_changed")
        if data.get("unsafe") or not self.matches(data["action"]):
            raise Handoff("unexpected_form_action")
        rows = data["fields"]
        keys = recognize(self.system, rows)
        if not keys:
            raise ManualReview("form_changed" if self.shape else "unrecognized_form")
        values = [row.pop("value") for row in rows]
        self.invalid = data.pop("invalid")
        if self.shape is not None and data != self.shape:
            raise ManualReview("form_changed")
        self.shape = data
        return [
            dict(ref=row["ref"], ids=[key], label=row["label"], input_type=row["input_type"],
                 kind=row["input_type"] if row["input_type"] in ("file", "textarea") else "text",
                 options=[], required=row["required"], max_length=row["max_length"], value=value)
            for row, key, value in zip(rows, keys, values)
        ]

    def pin_form(self) -> None:
        super().pin_form()
        self.controls = self.call(lambda tab: self.form.evaluate_handle("form => [...form.elements]"))
        if not self.controls:
            raise ManualReview("form_changed")

    def fill(self, field: Field, value: str) -> bool:
        self.pending = field
        try:
            return super().fill(field, value)
        finally:
            self.pending = None

    def control(self, kind: str, index: int):
        """Only touch the original control after checking the whole form again."""
        handle = self.controls.evaluate_handle("(controls, i) => controls[i]", index).as_element()
        fields = self.checked_fields(complete=not self.pending or self.pending.ids[0] not in self.identity_fields)
        if kind != "control" or not handle or (self.pending and self.pending not in fields):
            raise ManualReview("form_changed")
        if any(saved not in fields for saved, _ in self.written):
            raise ManualReview("form_changed")
        if self.pending and self.pending.kind == "file" and any(
            field.ref in self.invalid and field.ids[0] in self.identity_fields for field in fields
        ):
            raise ManualReview("invalid_fields")
        return handle

    def invalid_fields(self, snapshot: list[Field]) -> list[Field]:
        if self.checked_fields() != snapshot:
            raise ManualReview("form_changed")
        return [field for field in snapshot if field.ref in self.invalid]

    def fill_fields(self, details: Applicant, resume: Path, letter: Path | None, cover_text: str) -> Report:
        """Write exact contact fields first. Leave custom questions for review."""
        fields = self.checked_fields()
        values = {want.ids[0]: want.value for want in contact(details) + phone_and_place(details, fields)}
        values.update(cover_letter=cover_text, resume=str(resume))
        for field in sorted(fields, key=lambda f: (f.ids[0] not in self.identity_fields, f.kind == "file")):
            value = values.get(field.ids[0])
            if value and not field.value and not self.fill(field, value):
                raise ManualReview("form_changed")
        return Report(self.system)


def run(settings: dict, url: str, details: Applicant, resume: Path, letter: Path | None,
        handoff: Callable[[dict], None]) -> None:
    target = board_target(url, settings.get("playbooks"))
    verified_application.run(settings, target[1] if target else None, details, resume, letter,
                             handoff, BoardPage, FORM_WAIT)
