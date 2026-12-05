"""Build a self-contained native download, including the local web interface."""
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
os.chdir(root)
subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile",
                "--name", "CaselistRoulette", "--add-data", "roulette/static:roulette/static",
                "--collect-submodules", "keyring.backends", "--hidden-import", "roulette.dialog",
                "run.py"], check=True)
print("Built executable in dist/. Run it to open the app in your browser.")
