"""Work that takes longer than a request, like a run, done in the background one task at a time."""

import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from ..app import App
from ..errors import HirejutsuError
from .routes import ApiError

log = logging.getLogger(__name__)

FAILED = "Something went wrong. See the console or log."


class Busy(ApiError):
    status = 409


@dataclass
class Task:
    """One piece of background work: what it is, the lines it says as it goes and what it comes to."""

    id: int
    name: str
    # The id of the job the task is about, like the one whose form it fills, or None.
    job: int | None = None
    started: datetime = field(default_factory=lambda: datetime.now().astimezone())
    ended: datetime | None = None
    lines: list[str] = field(default_factory=list)
    result: dict | None = None
    error: str = ""
    # The thread of the task adds lines while the threads of requests read them.
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    @property
    def running(self) -> bool:
        return self.ended is None

    def say(self, line: str) -> None:
        """Add a line to what the task has done so far."""
        with self.lock:
            self.lines.append(line)

    def end(self, result: dict | None = None, error: str = "") -> None:
        with self.lock:
            self.result, self.error, self.ended = result, error, datetime.now().astimezone()

    def view(self) -> dict:
        """The task as the app shows it."""
        with self.lock:
            return {
                "id": self.id,
                "name": self.name,
                "job": self.job,
                "running": self.running,
                "started": f"{self.started:%H:%M}",
                "ended": f"{self.ended:%H:%M}" if self.ended else "",
                "lines": list(self.lines),
                "result": self.result,
                "error": self.error,
            }


class Tasks:
    """The app's background work: one task at a time, and the last one kept until the next starts."""

    def __init__(self, home: Path):
        self.home = home
        self.last: Task | None = None
        self.lock = threading.Lock()

    def start(self, name: str, work: Callable[[App, Task], dict], job: int | None = None) -> Task:
        """Start work(app, task) in a thread of its own. It adds lines with task.say and returns its result."""
        with self.lock:
            if self.last and self.last.running:
                raise Busy(f"{self.last.name} is still running. Wait for it to finish.")
            self.last = Task(self.last.id + 1 if self.last else 1, name, job)
            task = self.last
        threading.Thread(target=self.run, args=(task, work), daemon=True).start()
        return task

    def run(self, task: Task, work: Callable[[App, Task], dict]) -> None:
        # SQLite connections can't be shared between threads, so a task has an App of its own, like a request.
        app = App(self.home)
        try:
            result, error = work(app, task), ""
        except HirejutsuError as exc:
            result, error = None, str(exc)
        except Exception:
            # The trace is for you, in the console or log, and never goes to the page.
            log.exception("%s failed", task.name)
            result, error = None, FAILED
        finally:
            if "store" in vars(app):
                app.store.close()
        task.end(result, error)
