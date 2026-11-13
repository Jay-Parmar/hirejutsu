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
