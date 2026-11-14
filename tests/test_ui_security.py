"""The rules that keep the app's server to the app window."""

import pytest

from hirejutsu.ui.routes import Routes
from uiclient import AppClient


@pytest.fixture
def calls():
    return []


@pytest.fixture
def client(tmp_path, calls):
    routes = Routes()

    @routes.route("GET", "/api/hello")
    def hello(request):
        return {"hello": "you"}

    @routes.route("POST", "/api/change")
    def change(request):
        calls.append(request.body)
        return {"changed": True}

    with AppClient(tmp_path, routes) as client:
        yield client


def test_the_app_answers_on_127_0_0_1_and_localhost(client):
    assert client.send("GET", "/api/hello").status == 200
    assert client.send("GET", "/api/hello", Host=f"localhost:{client.server.port}").status == 200


def test_a_request_for_another_host_is_refused(client, calls):
    port = client.server.port
    for host in ("evil.example", f"evil.example:{port}", f"127.0.0.1:{port + 1}", "127.0.0.1", f"0.0.0.0:{port}"):
        for response in (client.send("GET", "/api/hello", Host=host), client.send("POST", "/api/change", {}, Host=host)):
            assert (response.status, response.json) == (403, {"error": "Wrong host"})
    assert calls == []


def test_a_request_without_a_host_is_refused(client):
    answer = client.raw(b"GET /api/hello HTTP/1.0\r\n\r\n")
    assert answer.startswith(b"HTTP/1.0 403 ")
    assert answer.endswith(b'{"error": "Wrong host"}')


def test_each_start_makes_a_new_long_token(tmp_path, client):
    with AppClient(tmp_path, Routes()) as other:
        assert other.server.token != client.server.token
    assert len(client.server.token) >= 40


def test_the_start_url_keeps_the_token_in_a_cookie_and_leaves_the_url(client):
    server = client.server
    assert server.start_url == f"http://127.0.0.1:{server.port}/?token={server.token}"
    response = client.send("GET", f"/?token={server.token}", Cookie=None)
    assert response.status == 303
    assert response.headers["Location"] == "/"
    assert response.headers["Set-Cookie"] == (
        f"hirejutsu_{server.port}={server.token}; HttpOnly; SameSite=Strict; Path=/"
    )


def test_a_wrong_token_in_the_url_is_refused(client):
    for token in ("wrong", "", client.server.token[:-1], "caf%C3%A9"):
        response = client.send("GET", f"/?token={token}", Cookie=None)
        assert (response.status, response.json) == (403, {"error": "Open the app with hirejutsu ui"})
        assert "Set-Cookie" not in response.headers


def test_every_request_needs_the_session_cookie(client, calls):
    server = client.server
    for cookie in (None, f"{server.cookie}=wrong", f"hirejutsu_1={server.token}", f"{server.cookie}="):
        for response in (client.send("GET", "/api/hello", Cookie=cookie),
                         client.send("POST", "/api/change", {}, Cookie=cookie)):
            assert (response.status, response.json) == (403, {"error": "Open the app with hirejutsu ui"})
    assert calls == []


def test_a_post_needs_the_token_in_its_header(client, calls):
    for token in (None, "", "wrong", client.server.token[:-1]):
        response = client.send("POST", "/api/change", {}, X_Hirejutsu_Token=token)
        assert (response.status, response.json) == (403, {"error": "Changes must come from the app"})
    assert calls == []


def test_a_post_needs_the_app_as_its_origin(client, calls):
    port = client.server.port
    for origin in (None, "null", "http://evil.example", f"http://127.0.0.1:{port + 1}", f"https://127.0.0.1:{port}",
                   f"http://localhost:{port}", f"http://127.0.0.1:{port}/"):
        response = client.send("POST", "/api/change", {}, Origin=origin)
        assert (response.status, response.json) == (403, {"error": "Changes must come from the app"})
    assert calls == []


def test_a_post_from_the_app_on_localhost_is_taken(client, calls):
    host = f"localhost:{client.server.port}"
    assert client.send("POST", "/api/change", {"a": 1}, Host=host, Origin=f"http://{host}").status == 200
    assert calls == [{"a": 1}]


def test_a_get_needs_no_token_header_or_origin(client):
    assert client.send("GET", "/api/hello", X_Hirejutsu_Token=None, Origin=None).status == 200


def test_the_cookie_may_come_with_others(client):
    cookie = f"theme=dark; {client.server.cookie}={client.server.token}; other=1"
    assert client.send("GET", "/api/hello", Cookie=cookie).status == 200
