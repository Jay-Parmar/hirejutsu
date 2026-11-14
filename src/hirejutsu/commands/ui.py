"""ui command: the app, a window with your picks and jobs."""

import threading
import time

from rich.text import Text

from ..ui.server import load_settings, start
from ..ui.window import PROFILE_FOLDER, open_window

# A browser that ends within this many seconds only handed the window to one still running with the same
# profile. That one can't be waited for, so the app goes on until you quit it.
HANDED_OVER = 3


def register(sub) -> None:
    parser = sub.add_parser("ui", help="open the app: your picks and jobs in a window of their own")
    parser.add_argument("--port", type=int, help="port to listen on (default: ui.port in the config, 8765)")
    parser.add_argument("--no-window", action="store_true", help="only start the app and print its address")
    parser.add_argument("--log", action="store_true", help="write all output to logs/run-YYYY-MM-DD.log instead")
    parser.set_defaults(func=ui)


def ui(app, args) -> int:
    port = load_settings(app.config)["port"] if args.port is None else args.port
    server = start(app.home, port)
    if args.no_window:
        app.console.print(Text(f"The app is at {server.start_url}"))
        app.console.print("Press Ctrl+C to stop it.")
    else:
        # An app started while another is open gets the next port. With a profile of its own its window
        # also gets a browser of its own, which ends when that window is closed.
        folder = PROFILE_FOLDER if server.port == port else f"{PROFILE_FOLDER}-{server.port}"
        browser = open_window(server.start_url, app.home / folder)
        if browser:
            threading.Thread(target=stop_with, args=(browser, server), daemon=True).start()
            app.console.print("The app is open in a window of its own. Close it or press Ctrl+C to stop the app.")
        else:
            app.console.print("The app is open in your browser. Click Quit in it or press Ctrl+C to stop the app.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    app.console.print("The app has stopped.")
    return 0


def stop_with(browser, server) -> None:
    """Stop the server when the browser of the app window ends, which it does once the window is closed."""
    started = time.monotonic()
    browser.wait()
    if time.monotonic() - started >= HANDED_OVER:
        server.shutdown()
