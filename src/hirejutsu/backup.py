"""Portable local profiles with a consistent SQLite snapshot."""

import csv
import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import fields
from pathlib import Path
from urllib.parse import unquote, urlsplit

import yaml

from .app import App
from .applicant import Applicant, applicant_path
from .bank import SECTIONS
from .companies import ATSES
from .config import template
from .destinations import GREENHOUSE_HOSTS
from .errors import HirejutsuError
from .resume import resume_paths
from .sources import available
from .store import MIGRATIONS, Store
from .tailor import TAILOR_DEFAULTS, bank_path

DATABASE = "hirejutsu.db"
MANIFEST = "snapshot.json"
SETTINGS = {"profile", "search", "ranking", "goals", "learning", "sources", "companies", "direct",
            "followups", "prep", "ui", "report", "alerts", "tailor", "referrals"}
PRIVATE = re.compile(
    r"password|passphrase|credential|secret|token|(?:api|access|private|auth).?key|authorization|headers|cookie|"
    r"webhook|proxy|session.?id|_env$", re.I,
)
PRIVATE_LINK = re.compile(
    r"//[^/?#\s]*@|[?&#;](?:[^?&#;\s=]*(?:token|signature|password|secret|credential|"
    r"(?:api|auth|private|access).?key(?:.?id)?)|key|sig|auth|authorization|session(?:.?id)?|jwt|passwd|pwd)=", re.I,
)
RESUME = re.compile(r"resume\.(?:pdf|docx|md|txt)")
VERSION = re.compile(r"resume-[1-9]\d*\.(?:pdf|docx|md|txt)")
FIXED = {DATABASE, "config.yaml", "applicant.yaml", "resume.yaml", "companies.yaml", "Connections.csv", "people.yaml"}
INDEX = re.compile(r"tailored-index/[1-9]\d{0,18}\.json")
TAILORED = re.compile(r"tailored/[\w-][\w .-]*\.docx")
TEXT_COPY = re.compile(r"tailored/(?:[\w-]+_)?(?:Resume_[\w-]+\.md|Cover_Note_[\w-]+\.txt)")
DEVICE = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)", re.I)


def allowed_name(name: str) -> bool:
    patterns = (RESUME, VERSION, INDEX, TAILORED, TEXT_COPY)
    if name not in FIXED and not any(pattern.fullmatch(name) for pattern in patterns):
        return False
    leaf = name.rsplit("/", 1)[-1]
    return len(leaf.encode("utf-8")) <= 255 and not DEVICE.match(leaf)


def local_folder(path: Path) -> Path:
    if str(path).startswith(("//", "\\\\")):
        raise HirejutsuError("Choose a local folder.")
    return path.absolute()


def profile_home(app: App) -> Path:
    home = local_folder(app.home)
    for path in (home / "config.yaml", home / DATABASE):
        if path.is_symlink() or (path.name == DATABASE and path.exists() and path.stat().st_nlink > 1):
            raise HirejutsuError("Use a local profile without linked settings or databases.")
    return home


def private_link(value: str) -> bool:
    """Greenhouse uses token for a public posting number on its embedded form."""
    if "?token=" in value or "&token=" in value:
        try:
            url = urlsplit(value)
        except ValueError:
            return True
        if (url.scheme == "https" and url.netloc.lower() in GREENHOUSE_HOSTS
                and url.path.rstrip("/") == "/embed/job_app"):
            value = re.sub(r"([?&])token=[0-9]+(?=&|#|$)", r"\1", value)
    return bool(PRIVATE_LINK.search(value) or ("%" in value and PRIVATE_LINK.search(unquote(value))))


def without_credentials(data):
    if isinstance(data, dict):
        return {key: without_credentials(value) for key, value in data.items() if not PRIVATE.search(str(key))}
    if isinstance(data, list):
        return [without_credentials(item) for item in data]
    return "" if isinstance(data, str) and private_link(data) else data


def clean_settings(data: dict) -> dict:
    """Restore only recognized local preferences, never connections or provider settings."""
    allowed = yaml.safe_load(template())
    allowed["tailor"] = TAILOR_DEFAULTS
    allowed["referrals"] = {"connections", "people", "boost", "max_searches"}
    saved = {}
    for part in SETTINGS - {"sources"}:
        if part in data and isinstance(data[part], dict):
            saved[part] = {k: v for k, v in data[part].items() if k in allowed[part]}
    sources = data.get("sources") or {}
    if not isinstance(sources, dict):
        raise HirejutsuError("Check the sources section before backing up.")
    if "sources" in data:
        saved["sources"] = {}
    for name, source in available().items():
        if name not in sources:
            continue
        settings = sources[name]
        if isinstance(settings, bool):
            saved["sources"][name] = settings
        elif isinstance(settings, dict):
            saved["sources"][name] = {k: v for k, v in settings.items() if k == "enabled" or k in source.defaults}
    return without_credentials(saved)


def selection(app: App) -> tuple[dict, dict[str, Path], int]:
    config = app.config
    data = clean_settings(config.data)
    files = {}
    skipped = 0
    home = app.home.resolve()
    browser = config.path(config.section("workday").get("profile_folder") or "browser").absolute()
    excluded = (browser, home / "browser", home / "logs")

    def include(path: Path, name: str) -> str:
        nonlocal skipped
        path = path.absolute()
        suffixes = {".yaml", ".yml"} if name.endswith(".yaml") else {Path(name).suffix}
        if (not allowed_name(name) or path.suffix.lower() not in suffixes or not path.is_relative_to(home)
                or any(path.is_relative_to(folder) for folder in excluded)
                or path == home / "config.yaml" or path.resolve() != path or path.is_symlink()):
            skipped += 1
        elif path.is_file():
            if path.stat().st_nlink > 1:
                skipped += 1
            else:
                files[name] = path
        return name

    first, *others = resume_paths(config)
    if any(path.suffix.lower() not in {".pdf", ".docx", ".md", ".txt"} for path in (first, *others)):
        raise HirejutsuError("Check the configured resume file extensions before backing up.")
    data["resume"] = include(first, "resume" + first.suffix.lower())
    versions = [include(path, f"resume-{i}{path.suffix.lower()}") for i, path in enumerate(others, 1)]
    data["resumes"] = [name for name in versions if name in files]
    data["applicant"] = include(applicant_path(config), "applicant.yaml")
    data["tailor"] = data.get("tailor") or {}
    data["tailor"]["bank"] = include(bank_path(config), "resume.yaml")
    include(app.home / "companies.yaml", "companies.yaml")
    referrals = data["referrals"] = data.get("referrals") or {}
    for key, name in (("connections", "Connections.csv"), ("people", "people.yaml")):
        path = config.path(referrals.get(key) or name)
        referrals[key] = include(path, name)
    for folder, suffix in (("tailored", ".docx"), ("tailored-index", ".json")):
        root = home / folder
        if root.resolve() == root:
            for path in root.glob("*" + suffix):
                include(path, f"{folder}/{path.name}")
    for name, path in list(files.items()):
        if TAILORED.fullmatch(name):
            for suffix in (".md", ".txt"):
                copy = path.with_suffix(suffix)
                if TEXT_COPY.fullmatch(f"tailored/{copy.name}"):
                    include(copy, f"tailored/{copy.name}")
    return data, files, skipped


YAML_FIELDS = {
    "applicant.yaml": {field.name for field in fields(Applicant)},
    "companies.yaml": {*ATSES, "removed", "starred"},
    "resume.yaml": SECTIONS,
}


def copy_profile_file(name: str, source: Path, out: Path) -> None:
    """Keep the fields used by Hirejutsu and leave out unrelated private metadata."""
    if name.endswith(".yaml"):
        data = yaml.safe_load(source.read_text(encoding="utf-8-sig"))
        if name in YAML_FIELDS and isinstance(data, dict):
            data = {key: value for key, value in data.items() if key in YAML_FIELDS[name]}
        elif data and not (name == "people.yaml" and isinstance(data, list)):
            raise HirejutsuError(f"Check {name} before backing up.")
        out.write_text(yaml.safe_dump(without_credentials(data), allow_unicode=True), encoding="utf-8")
    elif name == "Connections.csv":
        titles = ("First Name", "Last Name", "URL", "Email Address", "Company", "Position", "Connected On")
        with (source.open(encoding="utf-8-sig", newline="") as file,
              out.open("w", encoding="utf-8-sig", newline="") as copy):
            header = next((row for row in csv.reader(file) if row and row[0] == "First Name"), None)
            if not header or "Company" not in header:
                raise HirejutsuError("Check Connections.csv before backing up.")
            writer = csv.DictWriter(copy, fieldnames=titles, extrasaction="ignore")
            writer.writeheader()
            for row in csv.DictReader(file, fieldnames=header):
                writer.writerow(without_credentials(row))
    elif INDEX.fullmatch(name):
        info = json.loads(source.read_text(encoding="utf-8"))
        keys = {"key", "url", "revision", "resume", "resume_hash", "note", "note_hash"}
        if not isinstance(info, dict) or not keys.issubset(info):
            raise HirejutsuError("Check the tailored document index before backing up.")
        out.write_text(json.dumps({k: without_credentials(info[k]) for k in sorted(keys)}), encoding="utf-8")
    else:
        shutil.copyfile(source, out)


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def new_folder(target: Path) -> Path:
    target = local_folder(target)
    if target.exists() or target.is_symlink() or not target.parent.is_dir():
        raise HirejutsuError("Choose a new folder inside an existing directory.")
    return target


def remove_model_reasons(db: sqlite3.Connection) -> int:
    """Keep the original pick scores and local explanations."""
    updates = []
    for rowid, raw in db.execute("SELECT rowid, reasons FROM picks WHERE instr(reasons, 'AI: ') > 0"):
        try:
            reasons = json.loads(raw)
            if not isinstance(reasons, list) or not all(isinstance(item, str) for item in reasons):
                raise ValueError
        except (TypeError, ValueError, RecursionError) as exc:
            raise HirejutsuError("Invalid saved pick explanations.") from exc
        local = [item for item in reasons if not item.startswith("AI: ")]
        if local != reasons:
            updates.append((json.dumps(local), rowid))
    db.executemany("UPDATE picks SET reasons = ? WHERE rowid = ?", updates)
    return len(updates)


def check_history_links(db: sqlite3.Connection) -> None:
    """Refuse private links without changing posting identities or receipts."""
    query = "SELECT key, url FROM jobs"
    if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'application_receipts'").fetchone():
        query += " UNION ALL SELECT job_key, url FROM application_receipts"
    for row in db.execute(query):
        if any(not isinstance(value, str) or private_link(value) for value in row):
            raise HirejutsuError("A saved posting or receipt contains a private link. Copy stopped.")


def snapshot_db(path: Path, destination: Path) -> None:
    if path.exists():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as source, closing(
            sqlite3.connect(destination)
        ) as db:
            source.execute("BEGIN")
            check_history_links(source)
            source.backup(db)
    with Store(destination) as store:
        db = store.conn
        db.execute("PRAGMA journal_mode = DELETE")
        # A restored home starts with fresh browser plans and no cached prompts.
        with db:
            db.execute("DELETE FROM application_plans")
            db.execute("DELETE FROM writing_memory")
            db.execute("DELETE FROM ai_scores")
            db.execute("DELETE FROM ai_replies")
            remove_model_reasons(db)
            db.execute("UPDATE fetches SET error = 'fetch failed' WHERE error <> ''")
        db.execute("VACUUM")


def backup(app: App, target: Path, write: bool) -> dict:
    target = new_folder(target)
    home = profile_home(app)
    try:
        data, files, skipped = selection(app)
    except (TypeError, ValueError, RecursionError) as exc:
        raise HirejutsuError("Check the profile settings before backing up.") from exc
    result = {"files": len(files) + 2, "skipped": skipped, "resume": data["resume"] in files, "written": write}
    if not write:
        return {**result, **database_counts(home / DATABASE, live=True)}
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        stage = Path(folder)
        snapshot_db(home / DATABASE, stage / DATABASE)
        result.update(database_counts(stage / DATABASE))
        (stage / "config.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
        for name, source in files.items():
            out = stage / name
            out.parent.mkdir(exist_ok=True)
            try:
                copy_profile_file(name, source, out)
            except (yaml.YAMLError, csv.Error, ValueError, RecursionError) as exc:
                raise HirejutsuError("Check the selected profile documents before backing up.") from exc
        hashes = {name: digest(stage / name) for name in [DATABASE, "config.yaml", *files]}
        (stage / MANIFEST).write_text(json.dumps({"version": 1, "files": hashes}), encoding="utf-8")
        check_config(stage, read_manifest(stage))
        stage.rename(new_folder(target))
    return result


def unique_keys(pairs: list[tuple]) -> dict:
    found = {}
    for key, value in pairs:
        if key in found:
            raise ValueError("Duplicate key")
        found[key] = value
    return found


def read_manifest(folder: Path) -> dict:
    manifest_path = folder / MANIFEST
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise HirejutsuError("Cannot read this snapshot.")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    except (ValueError, OSError, RecursionError) as exc:
        raise HirejutsuError("Cannot read this snapshot.") from exc
    if not isinstance(manifest, dict) or type(manifest.get("version")) is not int or manifest["version"] != 1:
        raise HirejutsuError("Unknown snapshot format.")
    files = manifest.get("files")
    if not isinstance(files, dict) or not {DATABASE, "config.yaml"}.issubset(files):
        raise HirejutsuError("Incomplete snapshot.")
    names = set()
    for name, expected in files.items():
        if (not allowed_name(name) or name.casefold() in names or not isinstance(expected, str)
                or not re.fullmatch("[0-9a-f]{64}", expected)):
            raise HirejutsuError("Invalid snapshot file.")
        path = folder / name
        if path.is_symlink() or path.resolve() != folder.resolve() / name or not path.is_file():
            raise HirejutsuError("Invalid snapshot file.")
        names.add(name.casefold())
    return files


def check_config(folder: Path, files: dict) -> bool:
    try:
        data = yaml.safe_load((folder / "config.yaml").read_text(encoding="utf-8"))
        settings = {key: value for key, value in data.items() if key in SETTINGS}
        versions = data.get("resumes", [])
        refs = data["referrals"]
        valid = (
            set(data) <= SETTINGS | {"resume", "resumes", "applicant"} and settings == clean_settings(settings)
            and RESUME.fullmatch(data["resume"]) and isinstance(versions, list)
            and all(VERSION.fullmatch(name) and name in files for name in versions)
            and data["applicant"] == "applicant.yaml" and data["tailor"]["bank"] == "resume.yaml"
            and refs["people"] == "people.yaml" and refs["connections"] == "Connections.csv"
        )
    except (AttributeError, KeyError, TypeError, ValueError, yaml.YAMLError, RecursionError):
        valid = False
    if not valid:
        raise HirejutsuError("Invalid snapshot settings.")
    return data["resume"] in files


def database_counts(path: Path, *, live: bool = False) -> dict:
    """Verify a snapshot without migrating or creating files beside it."""
    if live and not path.exists():
        return {"jobs": 0, "picks": 0, "events": 0}
    try:
        uri = path.resolve().as_uri() + ("?mode=ro" if live else "?mode=ro&immutable=1")
        with closing(sqlite3.connect(uri, uri=True)) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if not 1 <= version <= len(MIGRATIONS):
                raise HirejutsuError("Unsupported snapshot database version.")
            check_history_links(db)
            if not live and (db.execute("PRAGMA quick_check").fetchone()[0] != "ok"
                             or db.execute("PRAGMA foreign_key_check").fetchone()):
                raise HirejutsuError("Snapshot database check failed.")
            if not live:
                for table in ("application_plans", "ai_scores", "ai_replies"):
                    if db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
                        raise HirejutsuError("Snapshot has active plans or cached model results.")
                if (db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='writing_memory'").fetchone()
                        and db.execute("SELECT 1 FROM writing_memory LIMIT 1").fetchone()):
                    raise HirejutsuError("Snapshot contains remembered answers.")
                db.execute("SELECT source, started_at, error FROM fetches LIMIT 0")
            return {name: db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
                    for name in ("jobs", "picks", "events")}
    except sqlite3.Error as exc:
        raise HirejutsuError("Snapshot database check failed.") from exc


def restore(source: Path, target: Path, write: bool) -> dict:
    target = new_folder(target)
    source = local_folder(source)
    files = read_manifest(source)
    if not write:
        for name, expected in files.items():
            if digest(source / name) != expected:
                raise HirejutsuError("Snapshot file changed. Restore stopped.")
        resume = check_config(source, files)
        counts = database_counts(source / DATABASE)
    else:
        with tempfile.TemporaryDirectory(dir=target.parent) as folder:
            stage = Path(folder)
            for name, expected in files.items():
                out = stage / name
                out.parent.mkdir(exist_ok=True)
                shutil.copyfile(source / name, out)
                if digest(out) != expected:
                    raise HirejutsuError("Snapshot file changed. Restore stopped.")
            resume = check_config(stage, files)
            counts = database_counts(stage / DATABASE)
            with Store(stage / DATABASE) as store:
                # Early snapshots kept model explanations alongside local reasons.
                with store.conn:
                    changed = remove_model_reasons(store.conn)
                if changed:
                    store.conn.execute("VACUUM")
            stage.rename(new_folder(target))
    return {"files": len(files), "resume": resume, **counts, "written": write}
