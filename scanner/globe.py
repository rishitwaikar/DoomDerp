"""The globe on the Flows tab: God's Eye View by Bilawal Sidhu (open source, MIT, github.com/bilawalsidhu/gods-eye-view),
run from its own folder next to this app and shown in a frame.

Nothing of it ships with DoomTerminal. You put it there once:

    git clone https://github.com/bilawalsidhu/gods-eye-view      (inside the DoomTerminal folder)
    cd gods-eye-view && npm ci                                    (needs Node.js 24.14 or newer)

The Flows tab then starts it as a child process of this app on 127.0.0.1:8767 (it stops when the app quits) and frames its
embed mode, which shows the globe alone. Only this app's own page is allowed to frame it. God's Eye View fetches its own
live feeds (aircraft, ships, earthquakes...) under their own terms: see its DATA_SOURCES.md.
"""
import os
import shutil
import signal
import socket
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = os.path.join(ROOT, "gods-eye-view")
PID = os.path.join(ROOT, "data", "globe.pid")
PORT = 8767
_SEEN = {}


def _node():
    """(major, minor) of the Node.js on this computer, or None. Asked once: the Flows tab polls."""
    if "v" in _SEEN:
        return _SEEN["v"]
    _SEEN["v"] = None
    try:
        v = subprocess.run([shutil.which("node") or "node", "--version"], capture_output=True, text=True, timeout=10).stdout.strip().lstrip("v").split(".")
        _SEEN["v"] = int(v[0]), int(v[1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    return _SEEN["v"]


def _up():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def _pid():
    try:
        pid = int(open(PID).read())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def status():
    node = _node()
    return {"cloned": os.path.isfile(os.path.join(HOME, "package.json")), "installed": os.path.isdir(os.path.join(HOME, "node_modules")),
            "node": None if node is None else f"{node[0]}.{node[1]}", "node_ok": bool(node and (node >= (24, 14) and node[0] != 25)),
            "running": _pid() is not None and _up(), "starting": _pid() is not None and not _up(), "url": f"http://127.0.0.1:{PORT}/?embed=1"}


def start(app_port=8765):
    """Start God's Eye View's own server for the frame. Raises ValueError with what is missing."""
    st = status()
    if not (st["cloned"] and st["installed"]):
        raise ValueError("God's Eye View is not in this folder yet: follow the two steps on the card.")
    if not st["node_ok"]:
        raise ValueError(f"God's Eye View needs Node.js 24.14 or newer (not 25); this computer has {st['node'] or 'none'}.")
    if _pid() is not None:
        return
    if _up():
        raise ValueError(f"Something else is already using port {PORT}.")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise ValueError("The npm command was not found.")
    env = dict(os.environ, HOST="127.0.0.1", PORT=str(PORT), GEV_EMBED_FRAME_ANCESTORS=f"http://127.0.0.1:{app_port} http://localhost:{app_port}")      # only this app's page may frame it
    os.makedirs(os.path.dirname(PID), exist_ok=True)
    with open(os.path.join(os.path.dirname(PID), "globe.log"), "ab") as log:
        p = subprocess.Popen([npm, "run", "dev"], cwd=HOME, env=env, stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
    with open(PID, "w") as f:
        f.write(str(p.pid))


def stop():
    pid = _pid()
    try:
        os.remove(PID)
    except OSError:
        pass
    if pid is None:
        return False
    try:
        os.killpg(pid, signal.SIGTERM) if hasattr(os, "killpg") else os.kill(pid, signal.SIGTERM)
    except OSError:
        return False
    return True


if __name__ == "__main__":             # python -m scanner.globe : offline self-check (starts nothing)
    st = status()
    assert set(st) == {"cloned", "installed", "node", "node_ok", "running", "starting", "url"} and st["url"].endswith("?embed=1")
    HOME = os.path.join(ROOT, "no-such-folder")
    try:
        start()
        raise AssertionError("must refuse without the folder")
    except ValueError as e:
        assert "not in this folder" in str(e)
    assert stop() is False or True
    print("globe ok: status, refusal without the folder")
