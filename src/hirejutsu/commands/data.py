"""Preview and create local profile snapshots."""

import json
import sqlite3
from pathlib import Path

from .. import backup
from ..errors import HirejutsuError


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


def run(app, args) -> int:
    try:
        if args.task == "backup":
            result = backup.backup(app, args.destination, args.write)
        else:
            result = backup.restore(args.source, args.destination, args.write)
    except (OSError, sqlite3.Error) as exc:
        raise HirejutsuError("Check the local folder, available space and database.") from exc
    print(json.dumps(result, separators=(",", ":")))
    return 0
