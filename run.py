#!/usr/bin/env python3
"""Start DoomTerminal:  python3 run.py

The first run creates a private environment in .venv and installs requirements.txt into it, then the optional OpenBB
packages in requirements-openbb.txt (a large download; the app starts without them if that fails). Later runs only
reinstall when one of those files changed. Uses nothing outside the Python standard library, so read it before you run it.
Extra arguments go to app.py (for example: python3 run.py --check).
"""
import hashlib
import os
import shutil
import subprocess
import sys
import venv

HERE = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(HERE, ".venv")
PY = os.path.join(VENV, "Scripts", "python.exe") if os.name == "nt" else os.path.join(VENV, "bin", "python")
REQ = os.path.join(HERE, "requirements.txt")
STAMP = os.path.join(VENV, ".req_hash")
# optional extras: (requirements file, stamp, what it is, module to import once after installing, oldest Python it supports)
EXTRAS = [("requirements-openbb.txt", ".obb_hash", "OpenBB (Settings > Data source)", "openbb", (3, 10)),
          ("requirements-edgar.txt", ".edgar_hash", "edgartools (SEC filings for the Search tab)", "edgar", (3, 11)),
          ("requirements-bots.txt", ".bots_hash", "NautilusTrader (Markets > Bot)", "nautilus_trader", (3, 12))]


def changed(req, stamp):
    """The file's hash when it differs from the one recorded at the last install, else None."""
    with open(req, "rb") as f:
        want = hashlib.sha256(f.read()).hexdigest()
    return None if os.path.exists(stamp) and open(stamp).read().strip() == want else want


def television():
    """Optional: Television's server (an npm package) into this folder's node_modules/, never system-wide. Tried once per version below."""
    want, stamp = "@telepath-computer/television@latest v1", os.path.join(VENV, ".tv_hash")
    npm, node = shutil.which("npm"), shutil.which("node")
    if (os.path.exists(stamp) and open(stamp).read().strip() == want) or not (npm and node):
        return                                       # no Node.js: nothing to say, Settings > Television explains
    try:
        ver = tuple(int(x) for x in subprocess.check_output([node, "--version"], text=True).strip().lstrip("v").split(".")[:2])
        if ver < (22, 12):
            print(f"Skipping Television: it needs Node.js 22.12 or newer (this is {ver[0]}.{ver[1]}).", flush=True)
        else:
            print("Installing Television into this folder (node_modules/)...", flush=True)
            subprocess.check_call([npm, "install", "--prefix", HERE, "--no-save", "--no-fund", "--no-audit", "--loglevel=error", "@telepath-computer/television@latest"])
            print("Television is ready: Settings > Television.", flush=True)
    except (subprocess.CalledProcessError, OSError, ValueError):
        print(f"Television could not be installed; the app works without it.\nTo try again later: delete {stamp} and run this again.", flush=True)
    with open(stamp, "w") as f:
        f.write(want)


def extras():
    """Optional packages. Each is tried once per version of its requirements file and never stops the app."""
    for req, stamp, what, module, need in EXTRAS:
        req, stamp = os.path.join(HERE, req), os.path.join(VENV, stamp)
        want = os.path.exists(req) and changed(req, stamp)
        if not want:
            continue
        if sys.version_info < need:
            print(f"Skipping {what}: it needs Python {need[0]}.{need[1]} or newer. Everything else works without it.", flush=True)
        else:
            print(f"Installing {what} (a large download: several minutes, once)...", flush=True)
            try:
                subprocess.check_call([PY, "-m", "pip", "install", "-q", "-r", req])
                # OpenBB builds its command tree on its first import, and that only works in a program's main thread: do it here, once
                subprocess.check_call([PY, "-c", f"import {module}"], stdout=subprocess.DEVNULL)
                print(f"{what} is ready.", flush=True)
            except (subprocess.CalledProcessError, OSError):
                print(f"{what} could not be installed; the app works without it.\nTo try again later: delete {stamp} and run this again.", flush=True)
        with open(stamp, "w") as f:
            f.write(want)


def main():
    if sys.version_info < (3, 9):
        sys.exit("Python 3.9 or newer is needed: https://www.python.org/downloads/")
    if not os.path.exists(PY):
        print("First run: creating a private Python environment and installing packages (1-2 minutes)...", flush=True)
        venv.create(VENV, with_pip=True)
    want = changed(REQ, STAMP)
    if want:
        subprocess.check_call([PY, "-m", "pip", "install", "-q", "-r", REQ])
        with open(STAMP, "w") as f:
            f.write(want)
    if "--check" not in sys.argv:
        extras()
        television()
    app = subprocess.Popen([PY, os.path.join(HERE, "app.py")] + sys.argv[1:])
    while True:
        try:
            sys.exit(app.wait())
        except KeyboardInterrupt:                    # Ctrl+C reaches the app too: wait for it to say goodbye instead of printing a traceback
            pass


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError:
        sys.exit("Installing the packages failed. Check your internet connection and run this again.")
