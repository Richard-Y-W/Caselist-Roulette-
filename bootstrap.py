"""One-click source launcher; installs dependencies only on first run or upgrade."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import venv


def main():
    if sys.version_info < (3, 13):
        raise SystemExit("Install Python 3.13 or newer, then open the launcher again: https://www.python.org/downloads/")
    root = Path(__file__).resolve().parent
    os.chdir(root)
    executable = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not executable.exists():
        print("First launch: creating a private Python environment…", flush=True)
        venv.create(root / ".venv", with_pip=True)
    fingerprint = hashlib.sha256((root / "pyproject.toml").read_bytes()).hexdigest()
    marker = root / ".venv" / ".roulette-installed"
    if not marker.exists() or marker.read_text() != fingerprint:
        print("Installing Caselist Roulette dependencies…", flush=True)
        subprocess.run([str(executable), "-m", "pip", "install", "-e", "."], check=True)
        marker.write_text(fingerprint)
    return subprocess.call([str(executable), "run.py", *sys.argv[1:]])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"Setup did not finish: {exc}\nCheck your internet connection and Python installation, then try again.", file=sys.stderr)
        sys.exit(1)
