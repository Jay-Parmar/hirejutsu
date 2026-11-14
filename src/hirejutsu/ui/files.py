"""The files the app wrote while it runs, like a tailored resume. These are the only files it opens."""

import threading
from pathlib import Path

from .routes import NotFound


class Files:
    """Each file the app wrote, by a number. A request names the number, never a path, so it opens only these."""

    def __init__(self):
        self.paths: list[Path] = []
        self.lock = threading.Lock()

    def add(self, path: Path) -> int:
        """The number of a file the app wrote. A file written again keeps its number."""
        with self.lock:
            if path not in self.paths:
                self.paths.append(path)
            return self.paths.index(path) + 1

    def get(self, number: int) -> Path:
        """The file with this number, while it is still there."""
        with self.lock:
            if not 1 <= number <= len(self.paths):
                raise NotFound(f"No file {number}")
            path = self.paths[number - 1]
        if not path.exists():
            raise NotFound(f"{path.name} is not there any more")
        return path
