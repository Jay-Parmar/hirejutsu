"""Value-free structural samples for hosted application forms."""

import json
from pathlib import Path

from .forms import Field

KINDS = {"text", "textarea", "select", "radio", "checkbox", "checkboxes", "date", "file", "prompt"}
TYPES = KINDS | {"email", "tel", "number", "url", "password", "search", "hidden", ""}
ROLES = {"name", "first_name", "last_name", "email", "phone", "resume", "cover_letter",
         "_systemfield_name", "_systemfield_email", "_systemfield_resume"}


def describe(portal: str, fields: list[Field]) -> dict:
    """Keep allowlisted roles and field constraints. Drop all free text."""
    samples = []
    for item in fields:
        role = next((name for name in item.ids if name in ROLES), "custom")
        limit = item.max_length
        samples.append({
            "role": role,
            "kind": item.kind if item.kind in KINDS else "other",
            "type": item.input_type if item.input_type in TYPES else "other",
            "required": bool(item.required),
            "options": len(item.options),
            "limit": limit if type(limit) is int and 0 <= limit <= 100000 else None,
        })
    return {"version": 1, "portal": portal, "fields": samples}


def replay(sample: dict) -> list[Field]:
    """Build empty controls for local playbook tests."""
    fields = []
    for index, row in enumerate(sample["fields"]):
        key = row["role"] if row["role"] != "custom" else f"field-{index}"
        options = tuple(f"Option {i + 1}" for i in range(min(1000, row["options"])))
        fields.append(Field(index, (key,), key.replace("_", " ").title(), row["kind"],
                            required=row["required"], input_type=row["type"], max_length=row["limit"],
                            options=options))
    return fields


def encode(sample: dict) -> bytes:
    return (json.dumps(sample, indent=2, sort_keys=True) + "\n").encode("utf-8")


def baseline(home: Path, number: int) -> Path:
    return home / "fixtures" / f"job-{number}.json"


def load_pin(settings: dict, home: Path, number: int) -> None:
    try:
        settings["fixture"] = baseline(home, number).read_bytes()
    except FileNotFoundError:
        settings.pop("fixture", None)
