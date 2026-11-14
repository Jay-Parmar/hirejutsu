"""The front end files: served from the app's own folder only, and the page with the session token."""

import re
from pathlib import Path

import pytest

from hirejutsu.ui.server import STATIC
from uiclient import AppClient

HTML = "text/html; charset=utf-8"
ROOT = Path(__file__).parent.parent


@pytest.fixture
def client(tmp_path):
    with AppClient(tmp_path) as client:
        yield client


def test_the_page_carries_the_session_token(client):
    for path in ("/", "/index.html"):
        response = client.send("GET", path)
        assert response.status == 200
        assert response.headers["Content-Type"] == HTML
        assert f'<meta name="token" content="{client.server.token}">' in response.body.decode()


def test_front_end_files_are_served_with_their_type(client):
    response = client.send("GET", "/app.css")
    assert response.status == 200
    assert response.headers["Content-Type"] == "text/css; charset=utf-8"
    assert b":root" in response.body


def test_scripts_in_folders_are_served_as_modules_can_load_them(client):
    for path in ("/app.js", "/screens/today.js"):
        response = client.send("GET", path)
        assert (response.status, response.headers["Content-Type"]) == (200, "text/javascript; charset=utf-8")
    assert client.send("GET", "/icon.svg").headers["Content-Type"] == "image/svg+xml"


def test_every_file_the_front_end_names_is_there():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    for path in re.findall(r'(?:href|src)="/([^"]+)"', page):
        assert (STATIC / path).is_file(), path
    for script in STATIC.rglob("*.js"):
        for path in re.findall(r'from "([^"]+)"', script.read_text(encoding="utf-8")):
            assert path.startswith(".") and (script.parent / path).is_file(), f"{script.name} imports {path}"


def test_the_front_end_loads_nothing_from_the_internet():
    # url(#brush) names something on the page itself, which loads nothing.
    for file in front_end_files():
        assert not re.search(r"https?://|url\((?!#)|@import", file.read_text(encoding="utf-8")), file.name


def test_the_front_end_has_dialogs_of_its_own_only():
    for script in STATIC.rglob("*.js"):
        assert not re.search(r"\b(alert|confirm|prompt)\(", script.read_text(encoding="utf-8")), script.name


def test_the_app_and_its_guide_have_no_long_dashes():
    files = [*STATIC.rglob("*.*"), *STATIC.parent.rglob("*.py"), ROOT / "src/hirejutsu/commands/ui.py",
             ROOT / "run-ui.bat", ROOT / "docs/app.md", *(ROOT / "tests").glob("test_ui_*.py"),
             ROOT / "tests/uiclient.py"]
    for file in files:
        text = file.read_text(encoding="utf-8")
        assert "\N{EM DASH}" not in text and "\N{EN DASH}" not in text, file.name


def front_end_files() -> list[Path]:
    return [file for file in STATIC.rglob("*.*") if file.suffix in (".html", ".css", ".js")]


def test_nothing_outside_the_front_end_folder_is_served(client):
    for path in ("/../server.py", "/..%2fserver.py", "/%2e%2e/server.py", "/static/../server.py", "/./app.css",
                 "/..\\server.py", "/C:/Windows/win.ini", "/app.css/", "/app.css%00.html", "/.app.css", "/APP.CSS",
                 "/routes.py", "/__init__.py", "/missing.js", "/app"):
        response = client.send("GET", path)
        assert (response.status, response.json) == (404, {"error": "Not found"}), path


def test_a_page_needs_the_session_cookie(client):
    for path in ("/", "/app.css"):
        response = client.send("GET", path, Cookie=None)
        assert (response.status, response.json) == (403, {"error": "Open the app with hirejutsu ui"})


def test_a_post_to_a_page_is_not_allowed(client):
    assert client.send("POST", "/", {}).status == 405


def test_every_answer_keeps_the_page_to_the_app(client):
    for response in (client.send("GET", "/"), client.send("GET", "/app.css"), client.send("GET", "/missing.js"),
                     client.send("GET", "/", Cookie=None), client.send("GET", "/api/nothing")):
        assert response.headers["Content-Security-Policy"] == (
            "default-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        )
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["Referrer-Policy"] == "no-referrer"
