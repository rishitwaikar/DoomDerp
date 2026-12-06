#!/usr/bin/env python3
"""Start the Stock Screener:  python3 run.py

The first run creates a private environment in .venv and installs requirements.txt into it; later runs only
reinstall when requirements.txt changed. Uses nothing outside the Python standard library, so read it before you run it.
Extra arguments go to app.py (for example: python3 run.py --check).
"""
import hashlib
import os
import subprocess
import sys
import venv

HERE = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(HERE, ".venv")
PY = os.path.join(VENV, "Scripts", "python.exe") if os.name == "nt" else os.path.join(VENV, "bin", "python")
REQ = os.path.join(HERE, "requirements.txt")
STAMP = os.path.join(VENV, ".req_hash")


def main():
    if sys.version_info < (3, 9):
        sys.exit("Python 3.9 or newer is needed: https://www.python.org/downloads/")
    if not os.path.exists(PY):
        print("First run: creating a private Python environment and installing packages (1-2 minutes)...", flush=True)
        venv.create(VENV, with_pip=True)
    with open(REQ, "rb") as f:
        want = hashlib.sha256(f.read()).hexdigest()
    have = open(STAMP).read().strip() if os.path.exists(STAMP) else ""
    if have != want:
        subprocess.check_call([PY, "-m", "pip", "install", "-q", "-r", REQ])
        with open(STAMP, "w") as f:
            f.write(want)
    sys.exit(subprocess.call([PY, os.path.join(HERE, "app.py")] + sys.argv[1:]))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError:
        sys.exit("Installing the packages failed. Check your internet connection and run this again.")
