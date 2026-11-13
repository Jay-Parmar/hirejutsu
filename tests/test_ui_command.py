"""The ui command: it starts the app's server, opens its window and stops with it."""

import http.client
import re
import threading
import time

import pytest

from hirejutsu.cli import main
from hirejutsu.ui.server import Server

ADDRESS = re.compile(r"http://127\.0\.0\.1:(\d+)/\?token=(\S+)")


@pytest.fixture
def served(monkeypatch):
    """The servers the command started. They don't serve: serve_forever returns at once."""
    servers = []
    monkeypatch.setattr(Server, "serve_forever", lambda server, poll_interval=0.5: servers.append(server))
    return servers


def hj(home, *args) -> int:
    return main(["--home", str(home), "ui", *args])


def test_no_window_only_serves_and_prints_the_address_with_the_token(tmp_path, served, capsys):
    assert hj(tmp_path, "--no-window", "--port", "0") == 0
    server, = served
    out = capsys.readouterr().out
    assert f"The app is at {server.start_url}" in out
    assert "Press Ctrl+C to stop it." in out
    assert server.home == tmp_path


def test_the_server_is_closed_when_the_command_ends(tmp_path, served, capsys):
    hj(tmp_path, "--no-window", "--port", "0")
    assert served[0].socket.fileno() == -1
    assert capsys.readouterr().out.rstrip().endswith("The app has stopped.")


def test_ctrl_c_stops_the_app(tmp_path, monkeypatch, capsys):
    def interrupted(server, poll_interval=0.5):
        raise KeyboardInterrupt

    monkeypatch.setattr(Server, "serve_forever", interrupted)
    assert hj(tmp_path, "--no-window", "--port", "0") == 0
    assert "The app has stopped." in capsys.readouterr().out


def test_the_command_serves_the_app_until_it_quits(tmp_path, capsys):
    command = threading.Thread(target=hj, args=(tmp_path, "--no-window", "--port", "0"))
    command.start()
    port, token = address(capsys)
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    connection.request("POST", "/api/quit", b"{}", {
        "Cookie": f"hirejutsu_{port}={token}", "X-Hirejutsu-Token": token, "Origin": f"http://127.0.0.1:{port}",
    })
    assert connection.getresponse().status == 200
    connection.close()
    command.join(30)
    assert not command.is_alive()


def address(capsys) -> tuple[int, str]:
    """The port and token the command printed, once it has."""
    out = ""
    for _ in range(600):
        out += capsys.readouterr().out
        found = ADDRESS.search(out)
        if found:
            return int(found[1]), found[2]
        time.sleep(0.05)
    raise AssertionError(f"No address in: {out}")
