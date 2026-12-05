"""Build a self-contained native download, including the local web interface."""
import os
from pathlib import Path
import argparse
import io
import platform
import uuid
import subprocess
import sys
import tarfile
import zipfile

root = Path(__file__).resolve().parents[1]
os.chdir(root)
parser = argparse.ArgumentParser()
parser.add_argument("--package-only", action="store_true", help="Archive an existing build without rebuilding")
args = parser.parse_args()
if not args.package_only:
    mode = ["--onedir", "--windowed", "--osx-bundle-identifier", "org.caselist-roulette.desktop", "--codesign-identity", "-"] if sys.platform == "darwin" else ["--onefile"]
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", *mode,
                "--name", "CaselistRoulette", "--add-data", "roulette/static:roulette/static",
                "--collect-all", "docx",
                "--collect-submodules", "keyring.backends", "--hidden-import", "roulette.dialog",
                "run.py"], check=True)

system = {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "Linux")
machine = platform.machine().lower().replace("amd64", "x86_64").replace("aarch64", "arm64")
executable = root / "dist" / ("CaselistRoulette.exe" if system == "Windows" else "CaselistRoulette")
app_bundle = root / "dist/CaselistRoulette.app"
if system == "macOS":
    executable = app_bundle / "Contents/MacOS/CaselistRoulette"
if not executable.is_file():
    raise SystemExit("No built executable found. Run this script without --package-only first.")
folder = "CaselistRoulette"
guide = ("Caselist Roulette\n\n"
         "Extract this entire archive first. On Windows, double-click CaselistRoulette.exe.\n"
         "On macOS, double-click CaselistRoulette.app. You can drag it into Applications first.\n"
         "On Linux, open a terminal in the extracted folder and run ./CaselistRoulette.\n"
         "If executable permission is missing, run: chmod +x CaselistRoulette\n"
         "The Mac bundle is ad-hoc signed, not Developer ID signed or Apple-notarized.\n"
         "If macOS blocks it, check Privacy & Security for the specific app message.\n"
         "Use your organization's normal app approval process.\n\n"
         "No Python installation is needed for these packaged downloads. Your browser opens\n"
         "a local app. On Mac, use the Dock's Quit command when finished.\n"
         "On Windows/Linux, keep the terminal open while using it.\n"
         "Mac startup logs: ~/Library/Application Support/CaselistRoulette/logs/launcher.log\n\n"
         "Connect your own OpenCaselist account in Connections. For native Google Docs,\n"
         "follow GOOGLE_SETUP.md or the setup guide inside the app.\n\n"
         "Documentation: https://github.com/Richard-Y-W/Caselist-Roulette-\n"
         "Downloads: https://github.com/Richard-Y-W/Caselist-Roulette-/releases/latest\n").encode()
files = {"START-HERE.txt": guide,
         "GOOGLE_SETUP.md": (root / "docs/GOOGLE_SETUP.md").read_bytes(), "LICENSE": (root / "LICENSE").read_bytes()}
if system == "macOS":
    # ditto preserves the bundle's symlinks and executable permissions. Repacking
    # .app contents with an ordinary byte-only ZIP writer breaks those links.
    stage = root / "build" / ("mac-distribution-" + uuid.uuid4().hex)
    payload = stage / folder
    payload.mkdir(parents=True)
    subprocess.run(["ditto", str(app_bundle), str(payload / app_bundle.name)], check=True)
    for name, data in files.items():
        (payload / name).write_bytes(data)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(payload / app_bundle.name)], check=True)
    archive = root / "dist" / f"CaselistRoulette-macOS-{machine}.zip"
    subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(payload), str(archive)], check=True)
elif system == "Windows":
    files[executable.name] = executable.read_bytes()
    archive = root / "dist" / "CaselistRoulette-Windows.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(folder + "/" + name, data)
else:
    files[executable.name] = executable.read_bytes()
    archive = root / "dist" / f"CaselistRoulette-{system}-{machine}.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(folder + "/" + name)
            info.size = len(data)
            info.mode = 0o755 if name == executable.name else 0o644
            tar.addfile(info, io.BytesIO(data))
print(f"Built download: {archive}")
