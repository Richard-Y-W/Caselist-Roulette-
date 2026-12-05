import argparse
import socket
import sys
import threading
import time
import webbrowser

import uvicorn

from .app import create_app


def main():
    if "--pick-folder" in sys.argv:
        from .dialog import pick_folder
        pick_folder()
        return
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
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    if not args.no_browser:
        def open_when_ready():
            while not server.started and not server.should_exit:
                time.sleep(0.1)
            if server.started:
                webbrowser.open(url)
        threading.Thread(target=open_when_ready, daemon=True).start()
    print(f"\nCaselist Roulette\n{url}\n\nRuns only on this computer. Close this window or press Ctrl+C to stop.\n", flush=True)
    try:
        server.run(sockets=[sock])
    finally:
        sock.close()


if __name__ == "__main__":
    main()
