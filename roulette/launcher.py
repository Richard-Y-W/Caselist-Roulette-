import argparse
import os
import socket
import sys
import threading
import time
import webbrowser

import uvicorn

from .app import create_app
from .store import default_home


def configure_windowed_logging():
    """Finder-launched apps have no terminal; retain startup errors on disk."""
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        directory = default_home() / "logs"
        directory.mkdir(parents=True, exist_ok=True)
        log = (directory / "launcher.log").open("a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log


def main():
    if "--pick-folder" in sys.argv:
        from .dialog import pick_folder
        pick_folder()
        return
    configure_windowed_logging()
    parser = argparse.ArgumentParser(description="Caselist Roulette — local team evidence tools")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    # Hold the socket through startup to avoid a port-allocation race.
    sock = socket.socket()
    sock.bind(("127.0.0.1", args.port))
    sock.listen(128)
    port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    app = create_app()
    # Both streams are real log files in the Mac bundle, so Uvicorn's ordinary
    # error handler can retain complete tracebacks without an attached terminal.
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    if not args.no_browser and os.environ.get("ROULETTE_NO_BROWSER") != "1":
        def open_when_ready():
            while not server.started and not server.should_exit:
                time.sleep(0.1)
            if server.started:
                webbrowser.open(url)
        threading.Thread(target=open_when_ready, daemon=True).start()
    print(f"\nCaselist Roulette\n{url}\n\nRuns only on this computer. Close this window or press Ctrl+C to stop.\n", flush=True)
    try:
        if sys.platform == "darwin" and getattr(sys, "frozen", False) and not args.no_browser:
            from .mac_controller import run_controller
            run_controller(server, sock, url)
        else:
            server.run(sockets=[sock])
    finally:
        sock.close()


if __name__ == "__main__":
    main()
