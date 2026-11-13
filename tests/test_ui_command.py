"""The ui command: it starts the app's server, opens its window and stops with it."""

import http.client
import re
import socket
import sys
import threading
import time
from datetime import date
from types import SimpleNamespace

import pytest
import yaml

from hirejutsu.cli import main
from hirejutsu.commands import ui
from hirejutsu.config import template
from hirejutsu.ui.server import UI_DEFAULTS, Server

ADDRESS = re.compile(r"http://127\.0\.0\.1:(\d+)/\?token=(\S+)")


@pytest.fixture
def served(monkeypatch):
    """The servers the command started. They don't serve: serve_forever returns at once."""
    servers = []
    monkeypatch.setattr(Server, "serve_forever", lambda server, poll_interval=0.5: servers.append(server))
    return servers


@pytest.fixture
def windows(monkeypatch):
    """The windows the command opened, as (address, profile folder), each in a browser that ends at once."""
    opened = []
    browser = SimpleNamespace(wait=lambda: 0)
    monkeypatch.setattr(ui, "open_window", lambda url, profile: opened.append((url, profile)) or browser)
    return opened


def hj(home, *args) -> int:
    return main(["--home", str(home), "ui", *args])


def test_the_app_opens_in_its_window_with_a_profile_in_the_data_folder(tmp_path, served, windows, capsys):
    assert hj(tmp_path, "--port", str(free_port())) == 0
    assert windows == [(served[0].start_url, tmp_path / "app-browser")]
    out = capsys.readouterr().out
    assert "The app is open in a window of its own." in out
    assert "token" not in out


def test_an_app_started_while_one_is_open_gets_a_profile_of_its_own(tmp_path, served, windows):
    with socket.socket() as first:
        first.bind(("127.0.0.1", 0))
        first.listen()
        assert hj(tmp_path, "--port", str(first.getsockname()[1])) == 0
    server, = served
    assert windows == [(server.start_url, tmp_path / f"app-browser-{server.port}")]


def test_closing_the_window_stops_the_app(tmp_path, monkeypatch, capsys):
    closed = threading.Event()
    monkeypatch.setattr(ui, "open_window", lambda url, profile: SimpleNamespace(wait=closed.wait))
    monkeypatch.setattr(ui, "HANDED_OVER", 0)
    command = threading.Thread(target=hj, args=(tmp_path, "--port", "0"), daemon=True)
    command.start()
    assert "Close it or press Ctrl+C to stop the app." in printed(capsys, "The app is open")
    assert command.is_alive()
    closed.set()
    command.join(30)
    assert not command.is_alive()


def test_a_browser_that_closes_after_a_while_stops_the_server(monkeypatch):
    assert stops_after(monkeypatch, seconds=60) == ["stopped"]


def test_a_browser_that_hands_the_window_to_one_already_open_leaves_the_server_running(monkeypatch):
    assert stops_after(monkeypatch, seconds=0.2) == []


def stops_after(monkeypatch, seconds: float) -> list[str]:
    """What happens to the server when the window's browser ends that long after it started."""
    stopped = []
    clock = iter([1000.0, 1000.0 + seconds])
    monkeypatch.setattr(ui, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    server = SimpleNamespace(shutdown=lambda: stopped.append("stopped"))
    ui.stop_with(SimpleNamespace(wait=lambda: 0), server)
    return stopped


def test_the_command_says_when_the_app_opened_in_your_browser_instead(tmp_path, served, monkeypatch, capsys):
    monkeypatch.setattr(ui, "open_window", lambda url, profile: None)
    assert hj(tmp_path, "--port", "0") == 0
    assert "The app is open in your browser." in capsys.readouterr().out


def test_no_window_only_serves_and_prints_the_address_with_the_token(tmp_path, served, windows, capsys):
    assert hj(tmp_path, "--no-window", "--port", "0") == 0
    server, = served
    out = capsys.readouterr().out
    assert f"The app is at {server.start_url}" in out
    assert "Press Ctrl+C to stop it." in out
    assert server.home == tmp_path
    assert windows == []


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_the_port_comes_from_the_config(tmp_path, served):
    port = free_port()
    (tmp_path / "config.yaml").write_text(f"ui:\n  port: {port}\n", encoding="utf-8")
    assert hj(tmp_path, "--no-window") == 0
    assert served[0].port == port


def test_the_port_option_wins_over_the_config(tmp_path, served):
    port = free_port()
    (tmp_path / "config.yaml").write_text("ui:\n  port: 1\n", encoding="utf-8")
    assert hj(tmp_path, "--no-window", "--port", str(port)) == 0
    assert served[0].port == port


def test_the_template_shows_the_port_with_its_default():
    assert yaml.safe_load(template())["ui"] == UI_DEFAULTS == {"port": 8765}


def test_a_port_in_the_config_that_is_no_port_is_an_error(tmp_path, served, capsys):
    for port in ("abc", "0", "70000", "true", "80.5"):
        (tmp_path / "config.yaml").write_text(f"ui:\n  port: {port}\n", encoding="utf-8")
        assert hj(tmp_path, "--no-window") == 2
        assert "ui.port must be a number from 1 to 65535" in capsys.readouterr().out
    assert served == []


def test_a_port_option_that_is_no_port_is_an_error(tmp_path, served, capsys):
    for port in ("70000", "-1"):
        assert hj(tmp_path, "--no-window", "--port", port) == 2
        assert "The port must be a number from 1 to 65535" in capsys.readouterr().out
    assert served == []


def test_log_writes_the_output_to_the_run_log_when_there_is_no_console(tmp_path, served, windows, monkeypatch):
    # No stdout or stderr, as under pythonw.exe.
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    assert hj(tmp_path, "--port", "0", "--log") == 0
    sys.stdout.close()
    log = tmp_path / "logs" / f"run-{date.today().isoformat()}.log"
    assert "The app is open in a window of its own." in log.read_text(encoding="utf-8")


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
    command = threading.Thread(target=hj, args=(tmp_path, "--no-window", "--port", "0"), daemon=True)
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
    found = ADDRESS.search(printed(capsys, "?token="))
    return int(found[1]), found[2]


def printed(capsys, text: str) -> str:
    """What the command printed so far, once a whole line with the text is there."""
    out = ""
    for _ in range(600):
        out += capsys.readouterr().out
        if any(text in line for line in out.splitlines(keepends=True) if line.endswith("\n")):
            return out
        time.sleep(0.05)
    raise AssertionError(f"No {text} in: {out}")
