"""ui command: the app, a window with your picks and jobs."""

from rich.text import Text

from ..ui.server import UI_DEFAULTS, start
from ..ui.window import PROFILE_FOLDER, open_window


def register(sub) -> None:
    parser = sub.add_parser("ui", help="open the app: your picks and jobs in a window of their own")
    parser.add_argument("--port", type=int, help="port to listen on (default: ui.port in the config, 8765)")
    parser.add_argument("--no-window", action="store_true", help="only start the app and print its address")
    parser.set_defaults(func=ui)


def ui(app, args) -> int:
    port = app.config.section("ui", UI_DEFAULTS)["port"] if args.port is None else args.port
    server = start(app.home, port)
    if args.no_window:
        app.console.print(Text(f"The app is at {server.start_url}"))
        app.console.print("Press Ctrl+C to stop it.")
    elif open_window(server.start_url, app.home / PROFILE_FOLDER):
        app.console.print("The app is open in a window of its own. Click Quit in it or press Ctrl+C to stop it.")
    else:
        app.console.print("The app is open in your browser. Click Quit in it or press Ctrl+C to stop it.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    app.console.print("The app has stopped.")
    return 0
