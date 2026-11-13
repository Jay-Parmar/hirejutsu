"""The front end files: served from the app's own folder only, and the page with the session token."""

import pytest

from uiclient import AppClient

HTML = "text/html; charset=utf-8"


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
