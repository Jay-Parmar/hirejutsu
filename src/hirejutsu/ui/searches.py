"""What the app's searches found on the web, kept for the day so a screen shows it again without searching again."""

import json
from datetime import date, datetime
from pathlib import Path

from ..config import Config


def path(config: Config, name: str, day: date) -> Path:
    """Where a search keeps what it found on a day, like reports/outreach-2026-11-13.json."""
    return config.reports_dir / f"{name}-{day.isoformat()}.json"


def save(config: Config, name: str, at: datetime, found: dict) -> None:
    """Keep what a search found at that time, in place of what it found earlier that day."""
    file = path(config, name, at.date())
    file.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"at": at.isoformat(), "found": found}, ensure_ascii=False, indent=2)
    file.write_text(text + "\n", encoding="utf-8")


def load(config: Config, name: str, day: date) -> tuple[str, dict]:
    """When a search last ran on the day, like "09:42", and what it found. Nothing when it did not run."""
    try:
        data = json.loads(path(config, name, day).read_text(encoding="utf-8"))
        at, found = datetime.fromisoformat(data["at"]), data["found"]
    except (OSError, ValueError, KeyError, TypeError):
        # A file that can't be read counts as none, and the next search writes it again.
        return "", {}
    return f"{at.astimezone():%H:%M}", found if isinstance(found, dict) else {}
