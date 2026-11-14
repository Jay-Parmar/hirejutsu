"""Files the app wrote, like a tailored resume, opened in your own programs."""

import threading
from pathlib import Path

from ...desktop import edit_file, open_file, open_url
from ..routes import ApiError, Request, route

# Text the app wrote opens in your editor, as config.yaml does.
TEXT = (".md", ".txt")


@route("POST", "/api/files/<int:number>/open")
def open_written(request: Request) -> dict:
    """Open a file the app wrote: a page in your browser, text in your editor and others in their own program."""
    path = request.server.files.get(request.params["number"])
    if path.suffix == ".html":
        open_url(path.as_uri())
    elif path.suffix in TEXT:
        # The editor keeps the call waiting until you close it, so it waits on a thread of its own.
        threading.Thread(target=edit_file, args=(path,), daemon=True).start()
    else:
        opened(path, f"Cannot open {path.name}. Open its folder instead.")
    return {}


@route("POST", "/api/files/<int:number>/folder")
def open_folder(request: Request) -> dict:
    """Open the folder a file the app wrote is in."""
    folder = request.server.files.get(request.params["number"]).parent
    opened(folder, f"Cannot open {folder}")
    return {}


def written(request: Request, paths: list[Path]) -> list[dict]:
    """Files a route wrote, each with its name and the number that opens it."""
    return [{"number": request.server.files.add(path), "name": path.name} for path in paths]


def opened(path: Path, problem: str) -> None:
    """Open a file or folder in its own program, or say what went wrong, as when no program opens its kind."""
    try:
        open_file(path)
    except OSError as exc:
        raise ApiError(problem) from exc
