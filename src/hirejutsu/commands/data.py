"""Preview and create local profile snapshots."""

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .. import backup
from ..errors import HirejutsuError
from ..report import old_reports


def register(sub) -> None:
    data = sub.add_parser("data", help="manage local data")
    tasks = data.add_subparsers(dest="task", required=True)
    save = tasks.add_parser("backup", help="preview a local snapshot")
    restore = tasks.add_parser("restore", help="verify a local snapshot and restore to a new home")
    restore.add_argument("source", type=Path, help="trusted snapshot folder")
    for task in (save, restore):
        task.add_argument("destination", type=Path, help="new folder to create")
        task.add_argument("--write", action="store_true", help="write the files after checking them")
        task.set_defaults(func=run)
    clean = tasks.add_parser("clean", help="preview old untracked jobs, daily reports and expired model replies")
    clean.add_argument("--days", type=int, default=90, help="job and report age in days (default 90)")
    clean.add_argument("--write", action="store_true", help="remove the selected data")
    clean.set_defaults(func=run)


def cleanup(app, days: int, write: bool) -> dict:
    if not 1 <= days <= 36500:
        raise HirejutsuError("Choose a retention period between 1 and 36500 days.")
    home = backup.profile_home(app)
    age = timedelta(days=days)
    reports = []
    folder = app.config.reports_dir
    if home in folder.absolute().parents and home.resolve() in folder.resolve().parents:
        reports = old_reports(folder, date.today() - age)
    size = sum(path.stat().st_size for path in reports)
    expired = jobs = 0
    if app.config.db_path.exists():
        expired = app.store.conn.execute(
            "SELECT COUNT(*) FROM ai_replies WHERE created_at <= datetime('now', '-7 days')"
        ).fetchone()[0]
        jobs = app.store.prune(datetime.now(timezone.utc) - age, preview=not write)
    if write:
        for path in reports:
            path.unlink(missing_ok=True)
    return {"jobs": jobs, "expired_replies": expired, "reports": len(reports), "report_bytes": size, "written": write}


def run(app, args) -> int:
    try:
        if args.task == "clean":
            result = cleanup(app, args.days, args.write)
        elif args.task == "backup":
            result = backup.backup(app, args.destination, args.write)
        else:
            result = backup.restore(args.source, args.destination, args.write)
    except (OSError, sqlite3.Error) as exc:
        raise HirejutsuError("Check the local folder, available space and database.") from exc
    print(json.dumps(result, separators=(",", ":")))
    return 0
