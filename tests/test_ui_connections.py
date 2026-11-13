"""The app's server takes every connection its window opens at once, even when it is slow to answer."""

import socket

from hirejutsu.ui.server import start


def test_the_server_keeps_more_waiting_connections_than_a_browser_opens_at_once(tmp_path):
    # Nothing answers here, so the connections wait. Windows refuses one once the waiting ones fill the
    # backlog, and a browser opens six at a time to load the page and its scripts.
    server = start(tmp_path, 0)
    connections = []
    try:
        for _ in range(20):
            connections.append(socket.create_connection(("127.0.0.1", server.port), timeout=5))
    finally:
        for connection in connections:
            connection.close()
        server.server_close()
    assert len(connections) == 20
