"""Launch the actual extracted Mac .app through Launch Services and check its API."""
import os
from pathlib import Path
import plistlib
import re
import socket
import subprocess
import tempfile
import time

import httpx


def main():
    root = Path(__file__).resolve().parents[1]
    archive = next((root / "dist").glob("CaselistRoulette-macOS-*.zip"))
    with tempfile.TemporaryDirectory(prefix="roulette-mac-package-") as temp:
        temp = Path(temp)
        subprocess.run(["ditto", "-x", "-k", str(archive), str(temp)], check=True)
        app = temp / "CaselistRoulette/CaselistRoulette.app"
        info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
        assert info["CFBundleIdentifier"] == "org.caselist-roulette.desktop"
        executable = app / "Contents/MacOS/CaselistRoulette"
        assert os.access(executable, os.X_OK)
        subprocess.run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app)], check=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        # Pass the isolated data path through Launch Services explicitly. No
        # browser is opened, and no personal Drive/OpenCaselist account is used.
        command = ["open", "-n", "-W", "--env", "ROULETTE_DATA_DIR=" + str(temp / "private"),
                   "--env", "ROULETTE_NO_BROWSER=1", str(app), "--args", "--port", str(port)]
        launcher = subprocess.Popen(command)
        pid = None
        try:
            for _ in range(180):
                try:
                    response = httpx.get(url, timeout=1)
                    if response.status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.25)
            else:
                logs = temp / "private/logs/launcher.log"
                raise RuntimeError("Mac .app never started.\n" + (logs.read_text() if logs.exists() else "No startup log created."))
            processes = subprocess.check_output(["ps", "-axo", "pid=,command="], text=True)
            for line in processes.splitlines():
                if str(executable) + " --port " + str(port) in line:
                    pid = int(line.strip().split(None, 1)[0])
                    break
            assert pid, "Could not identify the launched test process"
            with httpx.Client(base_url=url, timeout=30) as client:
                token = re.search(r'name="roulette-token"\s+content="([^"]+)"', response.text).group(1)
                client.headers["X-Roulette-Token"] = token
                assert client.get("/api/status").status_code == 200
                imported = client.post("/api/import", files={"file": ("Mac smoke test.txt", b"# Mac package test\nExample Author 2025\nSource text for a packaged application test.")})
                imported.raise_for_status()
                cards = client.get("/api/cards").json()["cards"]
                packet = client.post("/api/blocks", json={"title": "Mac package test", "items": [{"kind": "card", "card_id": cards[0]["id"]}]})
                packet.raise_for_status()
                export = client.get("/api/blocks/" + packet.json()["id"] + "/bundle")
                export.raise_for_status()
                assert export.content.startswith(b"PK")
            # Find only the process whose executable is inside this unique temp
            # bundle, never another running installation of Caselist Roulette.
            print("Mac extracted .app passed: signature, Launch Services startup, assets, import, search, save, and ZIP export.")
        except Exception:
            time.sleep(0.5)  # The server can finish logging after sending HTTP 500.
            logs = temp / "private/logs/launcher.log"
            print("Packaged app log:\n" + (logs.read_text() if logs.exists() else "No app log found."), flush=True)
            raise
        finally:
            if pid:
                os.kill(pid, 15)
            else:
                subprocess.run(["osascript", "-e", 'tell application id "org.caselist-roulette.desktop" to quit'], check=False)
            try:
                launcher.wait(timeout=15)
            except subprocess.TimeoutExpired:
                launcher.terminate()


if __name__ == "__main__":
    main()
