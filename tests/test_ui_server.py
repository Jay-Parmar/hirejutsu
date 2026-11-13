import json
import socket
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from hirejutsu.errors import HirejutsuError
from hirejutsu.store import MIGRATIONS, Store
from hirejutsu.ui import server
from hirejutsu.ui.routes import Routes
from uiclient import AppClient


@pytest.fixture
def calls():
    return []


@pytest.fixture
def apps():
    return []


@pytest.fixture
def client(tmp_path, calls, apps):
    routes = Routes()

    @routes.route("GET", "/api/hello")
    def hello(request):
        apps.append(request.app)
        return {"hello": request.query.get("name", "you")}

    @routes.route("GET", "/api/jobs")
    def jobs(request):
        apps.append(request.app)
        return {"jobs": len(request.app.store.find_jobs())}

    @routes.route("POST", "/api/notes/<int:id>")
    def note(request):
        calls.append(request)
        return {"id": request.params["id"], "body": request.body}

    @routes.route("GET", "/api/mistake")
    def mistake(request):
        raise HirejutsuError("No job with id 9")

    @routes.route("GET", "/api/crash")
    def crash(request):
        raise RuntimeError("secret detail")

    with AppClient(tmp_path, routes) as client:
        yield client


def test_the_server_listens_on_this_computer_only(client):
    assert client.server.server_address[0] == "127.0.0.1"


def test_the_server_starts_on_the_port_asked_for(tmp_path):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    started = server.start(tmp_path, port)
    started.server_close()
    assert started.port == port


def test_a_taken_port_is_left_for_the_next_free_one(tmp_path, client):
    for taken in (client.server.port, listening_socket()):
        port = taken if isinstance(taken, int) else taken.getsockname()[1]
        started = server.start(tmp_path, port)
        started.server_close()
        assert port < started.port <= port + 20


def test_the_app_server_answers_every_route_of_the_api_package(tmp_path):
    started = server.start(tmp_path, 0)
    started.server_close()
    handler, values = started.routes.find("GET", "/api/status")
    assert handler.__module__ == "hirejutsu.ui.api.shell"


def test_no_free_port_is_an_error(tmp_path, monkeypatch):
    def taken(home, port, routes=None):
        raise OSError("in use")

    monkeypatch.setattr(server, "Server", taken)
    with pytest.raises(HirejutsuError, match="No free port from 8765 to 8784. Choose another with --port."):
        server.start(tmp_path, 8765)


def listening_socket() -> socket.socket:
    found = socket.socket()
    found.bind(("127.0.0.1", 0))
    found.listen()
    return found


def test_a_route_answers_with_json(client):
    response = client.send("GET", "/api/hello?name=Asha")
    assert response.status == 200
    assert response.headers["Content-Type"] == "application/json; charset=utf-8"
    assert response.json == {"hello": "Asha"}


def test_each_request_has_an_app_of_its_own_whose_store_is_closed_after(tmp_path, client, apps, monkeypatch):
    closed = []
    close = Store.close
    monkeypatch.setattr(Store, "close", lambda store: (closed.append(store), close(store)))
    assert client.get("/api/jobs") == {"jobs": 0}
    assert client.get("/api/jobs") == {"jobs": 0}
    first, second = apps
    assert first is not second and first.home == tmp_path
    assert closed == [first.store, second.store]


def test_the_database_is_made_and_brought_up_to_date_before_any_request(tmp_path):
    started = server.start(tmp_path, 0)
    started.server_close()
    connection = sqlite3.connect(tmp_path / "hirejutsu.db")
    try:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    finally:
        connection.close()


def test_requests_that_come_together_on_a_new_data_folder_all_get_an_answer(tmp_path):
    with AppClient(tmp_path / "new") as client:
        with ThreadPoolExecutor(8) as pool:
            answers = list(pool.map(lambda number: client.send("GET", "/api/status").status, range(24)))
    assert answers == [200] * 24


def test_a_request_that_needs_no_store_opens_none(client, apps):
    client.get("/api/hello")
    assert "store" not in vars(apps[0])


def test_a_post_gets_its_json_body_and_the_values_in_its_path(client):
    assert client.post("/api/notes/7", {"text": "called back"}) == {"id": 7, "body": {"text": "called back"}}


def test_a_post_without_a_body_gets_an_empty_one(client):
    response = client.send("POST", "/api/notes/7", b"")
    assert response.json == {"id": 7, "body": {}}


def test_a_body_that_is_not_a_json_object_is_refused(client, calls):
    for body in (b"{not json", b"[1, 2]", b"\xff"):
        response = client.send("POST", "/api/notes/7", body)
        assert response.status == 400
        assert response.json == {"error": "Send a JSON object"}
    assert calls == []


def test_a_body_that_is_too_big_is_refused(client, calls):
    response = client.send("POST", "/api/notes/7", None, Content_Length="2000000")
    assert (response.status, response.json) == (413, {"error": "Too much data"})
    assert calls == []


def test_an_unknown_route_is_a_json_error(client):
    response = client.send("GET", "/api/nothing")
    assert (response.status, response.json) == (404, {"error": "Nothing at /api/nothing"})


def test_a_known_route_with_another_method_is_a_json_error(client):
    response = client.send("GET", "/api/notes/7")
    assert (response.status, response.json) == (405, {"error": "GET is not allowed here"})


def test_a_mistake_the_user_can_fix_is_a_json_error(client):
    response = client.send("GET", "/api/mistake")
    assert (response.status, response.json) == (400, {"error": "No job with id 9"})


def test_a_crash_is_a_short_json_error_and_its_trace_goes_to_the_log(client, caplog):
    response = client.send("GET", "/api/crash")
    assert (response.status, response.json) == (500, {"error": "Something went wrong. See the console or log."})
    assert b"secret" not in response.body and b"Traceback" not in response.body
    assert "RuntimeError: secret detail" in caplog.text


def test_other_methods_get_a_json_error_and_no_cors_headers(client):
    for method in ("OPTIONS", "PUT", "DELETE", "PATCH"):
        response = client.send(method, "/api/hello", Origin="http://evil.example", Access_Control_Request_Method="POST")
        assert response.status == 501
        assert response.headers["Content-Type"] == "application/json; charset=utf-8"
        assert response.json == {"error": f"Unsupported method ('{method}')"}
        assert not [name for name in response.headers if name.lower().startswith("access-control")]


def test_a_broken_request_gets_a_json_error(client):
    answer = client.raw(b"GET /api/hello HTTP/9.9\r\n\r\n")
    assert b"<" not in answer
    assert json.loads(answer[answer.index(b"{"):])["error"]


def test_a_request_that_breaks_off_prints_no_trace(client, capsys):
    try:
        raise ConnectionResetError("the window closed")
    except ConnectionResetError:
        client.server.handle_error(None, ("127.0.0.1", 50000))
    assert capsys.readouterr().err == ""


def test_no_answer_has_cors_headers(client):
    for response in (client.send("GET", "/api/hello", Origin="http://evil.example"),
                     client.send("POST", "/api/notes/1", {}, Origin="http://evil.example"),
                     client.send("GET", "/api/nothing")):
        assert not [name for name in response.headers if name.lower().startswith("access-control")]
