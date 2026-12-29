"""Portable local profiles with a consistent SQLite snapshot."""

import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import yaml

from .app import App
from .applicant import applicant_path
from .errors import HirejutsuError
from .resume import resume_paths
from .store import MIGRATIONS, Store
from .tailor import bank_path

DATABASE = "hirejutsu.db"
MANIFEST = "snapshot.json"
SETTINGS = {"profile", "search", "ranking", "learning", "sources", "companies", "direct",
            "followups", "prep", "ui", "report", "alerts", "tailor", "referrals"}
PRIVATE = re.compile(r"password|secret|token|api.?key|authorization|headers|cookie|webhook|url|proxy", re.I)
RESUME = re.compile(r"resume\.(?:pdf|docx|md|txt)")
VERSION = re.compile(r"resume-[1-9]\d*\.(?:pdf|docx|md|txt)")
FIXED = {DATABASE, "config.yaml", "applicant.yaml", "resume.yaml", "companies.yaml", "Connections.csv", "people.yaml"}
INDEX = re.compile(r"tailored-index/[1-9]\d{0,18}\.json")
TAILORED = re.compile(r"tailored/[\w-][\w .-]*\.docx")
DEVICE = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)", re.I)


def allowed_name(name: str) -> bool:
    if name not in FIXED and not any(pattern.fullmatch(name) for pattern in (RESUME, VERSION, INDEX, TAILORED)):
        return False
    leaf = name.rsplit("/", 1)[-1]
    return len(leaf.encode("utf-8")) <= 255 and not DEVICE.match(leaf)


def local_folder(path: Path) -> Path:
    if str(path).startswith(("//", "\\\\")):
        raise HirejutsuError("Choose a local folder.")
    return path.absolute()


def clean_settings(data):
    """Keep local settings and drop connection details."""
    if isinstance(data, dict):
        return {key: clean_settings(value) for key, value in data.items() if not PRIVATE.search(str(key))}
    if isinstance(data, list):
        return [clean_settings(item) for item in data]
    return "" if isinstance(data, str) and "://" in data else data


def selection(app: App) -> tuple[dict, dict[str, Path], int]:
    config = app.config
    data = clean_settings({k: v for k, v in config.data.items() if k in SETTINGS})
    files = {}
    skipped = 0

    def include(path: Path, name: str) -> str:
        nonlocal skipped
        path = path.absolute()
        browser = config.path(config.section("workday").get("profile_folder") or "browser").resolve()
        if path.resolve().is_relative_to(browser) or path.resolve() == (app.home / "config.yaml").resolve():
            skipped += 1
            return name
        if not path.is_file():
            if not path.resolve().is_relative_to(app.home.resolve()):
                skipped += 1
        else:
            if (path.is_symlink() or not path.resolve().is_relative_to(app.home.resolve())
                    or path.suffix.lower() not in {".pdf", ".docx", ".md", ".txt", ".yaml", ".yml", ".csv"}):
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
        for path in (app.home / folder).glob("*" + suffix):
            if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(app.home.resolve()):
                files[f"{folder}/{path.name}"] = path
    return data, files, skipped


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


def snapshot_db(path: Path, destination: Path) -> None:
    if path.exists():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as source, closing(
            sqlite3.connect(destination)
        ) as db:
            source.backup(db)
    with Store(destination) as store:
        db = store.conn
        db.execute("PRAGMA journal_mode = DELETE")
        # A restored home starts with fresh browser plans and no cached prompts.
        with db:
            db.execute("DELETE FROM application_plans")
            db.execute("DELETE FROM ai_scores")
            db.execute("DELETE FROM ai_replies")
            db.execute("UPDATE fetches SET error = 'fetch failed' WHERE error <> ''")
        db.execute("VACUUM")


def backup(app: App, target: Path, write: bool) -> dict:
    target = new_folder(target)
    home = local_folder(app.home)
    if any((home / name).is_symlink() for name in ("config.yaml", DATABASE)):
        raise HirejutsuError("Use a local profile without linked settings or databases.")
    data, files, skipped = selection(app)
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
            shutil.copyfile(source, out)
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
            if not live and (db.execute("PRAGMA quick_check").fetchone()[0] != "ok"
                             or db.execute("PRAGMA foreign_key_check").fetchone()):
                raise HirejutsuError("Snapshot database check failed.")
            if not live:
                for table in ("application_plans", "ai_scores", "ai_replies"):
                    if db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
                        raise HirejutsuError("Snapshot has active plans or cached model results.")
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
            with Store(stage / DATABASE):
                pass
            stage.rename(new_folder(target))
    return {"files": len(files), "resume": resume, **counts, "written": write}
