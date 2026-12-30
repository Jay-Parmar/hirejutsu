"""Check LinkedIn exports against the profile that wrote them."""

import hashlib
import json
import re
from pathlib import Path

from .config import Config
from .errors import HirejutsuError
from .models import Job
from .yamlfile import replace_file

BATCH = re.compile(r"linkedin-outreach-([0-9]{8}-[0-9]{6})(?:-([0-9]{1,8}))?")
EMAIL_FILE = re.compile(r"emails/[a-zA-Z0-9-]+\.eml")
MAX_MANIFEST = 8 * 1024 * 1024


def posting_revision(job: Job) -> str:
    """Check the listing that supplied the recipient and attachment evidence."""
    fields = [job.company, job.title, job.location, job.remote, job.description]
    return hashlib.sha256(json.dumps(fields).encode("utf-8")).hexdigest()


def _index(config: Config) -> Path:
    folder = config.home.resolve() / "outreach-index"
    if folder.is_symlink() or folder.resolve() != folder:
        raise HirejutsuError("The outreach index must stay in this profile.")
    return folder


def _regular(path: Path) -> bool:
    return path.resolve() == path and not path.is_symlink() and path.is_file()


def register(config: Config, batch: str, contents: bytes) -> None:
    """Keep the manifest digest outside the reports folder."""
    if not BATCH.fullmatch(batch):
        raise ValueError("Invalid outreach batch")
    index = _index(config)
    index.mkdir(parents=True, exist_ok=True)
    path = index / batch
    if path.resolve() != path or path.is_symlink():
        raise HirejutsuError("Cannot write the outreach index.")
    replace_file(path, hashlib.sha256(contents).hexdigest().encode("ascii"))


def recent(config: Config) -> list[str]:
    """Newest exports first, including multiple runs in one second."""
    index = _index(config)
    if not index.is_dir():
        return []
    batches = []
    for path in index.iterdir():
        match = BATCH.fullmatch(path.name)
        if match and _regular(path):
            batches.append((match[1], int(match[2] or 0), path.name))
    return [name for _, _, name in sorted(batches, reverse=True)[:50]]


def load(config: Config, batch: str) -> list[dict]:
    """Read only an intact, registered manifest from the configured reports folder."""
    if not BATCH.fullmatch(batch):
        raise ValueError("Invalid outreach batch")
    index = _index(config) / batch
    path = config.reports_dir.resolve() / batch / "drafts.json"
    if not _regular(index) or index.stat().st_size != 64 or not _regular(path):
        raise ValueError("Missing export")
    with path.open("rb") as stream:
        contents = stream.read(MAX_MANIFEST + 1)
    digest = hashlib.sha256(contents).hexdigest()
    if len(contents) > MAX_MANIFEST or digest != index.read_text(encoding="ascii"):
        raise ValueError("Changed export")
    manifest = json.loads(contents)
    if manifest["workflow"] != "linkedin-outreach" or manifest["drafts_only"] is not True:
        raise ValueError("Unknown export")
    return manifest["drafts"]


def email_matches(config: Config, batch: str, record: dict) -> bool:
    """Check the selected unsent message, including its attachments."""
    if not BATCH.fullmatch(batch) or not EMAIL_FILE.fullmatch(record["eml"]):
        return False
    path = config.reports_dir.resolve() / batch / record["eml"]
    try:
        if not _regular(path) or ("eml_bytes" in record and path.stat().st_size != record["eml_bytes"]):
            return False
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(65536), b""):
                digest.update(chunk)
    except (OSError, RuntimeError):
        return False
    return digest.hexdigest() == record["eml_sha256"]
