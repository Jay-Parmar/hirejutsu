"""Portable local profiles with a consistent SQLite snapshot."""

import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
from pathlib import Path

import yaml

from .app import App
from .applicant import applicant_path
from .errors import HirejutsuError
from .resume import resume_paths
from .store import Store
from .tailor import bank_path

DATABASE = "hirejutsu.db"
MANIFEST = "snapshot.json"
SETTINGS = {"profile", "search", "ranking", "learning", "sources", "companies", "direct",
            "followups", "prep", "ui", "report", "alerts", "tailor", "referrals"}
PRIVATE = re.compile(r"password|secret|token|api.?key|authorization|headers|cookie|webhook|url|proxy", re.I)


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
    target = target.absolute()
    if target.exists() or target.is_symlink() or not target.parent.is_dir():
        raise HirejutsuError("Choose a new folder inside an existing directory.")
    return target


def snapshot_db(store: Store, destination: Path) -> None:
    db = sqlite3.connect(destination)
    try:
        store.conn.backup(db)
        # A restored home starts with fresh browser plans and no cached prompts.
        with db:
            db.execute("DELETE FROM application_plans")
            db.execute("DELETE FROM ai_scores")
            db.execute("DELETE FROM ai_replies")
            db.execute("UPDATE fetches SET error = 'fetch failed' WHERE error <> ''")
        db.execute("VACUUM")
    finally:
        db.close()


def backup(app: App, target: Path, write: bool) -> dict:
    target = new_folder(target)
    data, files, skipped = selection(app)
    result = {"files": len(files) + 2, "skipped": skipped, "written": write}
    if not write:
        return result
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        stage = Path(folder)
        snapshot_db(app.store, stage / DATABASE)
        (stage / "config.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
        for name, source in files.items():
            out = stage / name
            out.parent.mkdir(exist_ok=True)
            shutil.copyfile(source, out)
        hashes = {name: digest(stage / name) for name in [DATABASE, "config.yaml", *files]}
        (stage / MANIFEST).write_text(json.dumps({"version": 1, "files": hashes}), encoding="utf-8")
        stage.rename(new_folder(target))
    return result


def read_manifest(folder: Path) -> dict:
    try:
        manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise HirejutsuError("Cannot read this snapshot.") from exc
    if not isinstance(manifest, dict) or manifest.get("version") != 1:
        raise HirejutsuError("Unknown snapshot format.")
    files = manifest.get("files")
    if not isinstance(files, dict) or not {DATABASE, "config.yaml"}.issubset(files):
        raise HirejutsuError("Incomplete snapshot.")
    for name in files:
        if (not re.fullmatch(r"[\w. -]+|(?:tailored|tailored-index)/[\w. -]+", name)
                or Path(name).suffix.lower() not in {".db", ".yaml", ".pdf", ".md", ".txt", ".docx", ".csv", ".json"}
                or not (folder / name).resolve().is_relative_to(folder.resolve())
                or not (folder / name).is_file() or (folder / name).is_symlink()):
            raise HirejutsuError("Invalid snapshot file.")
    return files


def restore(source: Path, target: Path, write: bool) -> dict:
    target = new_folder(target)
    files = read_manifest(source)
    if not write:
        for name, expected in files.items():
            if digest(source / name) != expected:
                raise HirejutsuError("Snapshot file changed. Restore stopped.")
    else:
        with tempfile.TemporaryDirectory(dir=target.parent) as folder:
            stage = Path(folder)
            for name, expected in files.items():
                out = stage / name
                out.parent.mkdir(exist_ok=True)
                shutil.copyfile(source / name, out)
                if digest(out) != expected:
                    raise HirejutsuError("Snapshot file changed. Restore stopped.")
            with Store(stage / DATABASE) as store:
                if store.conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise HirejutsuError("Snapshot database check failed.")
            stage.rename(new_folder(target))
    return {"files": len(files), "written": write}
