"""Television: put DoomDerp's views on the agent-facing display by Telepath (github.com/telepath-computer/television, MIT).

Television is a separate program: a small server plus a viewer, driven by its `tv` command. This module only calls that command,
the way Television's own guide tells agents to: it keeps one channel called DoomDerp and registers artifacts on it, either a
snapshot written as a self-contained HTML file or the live app by its local address.

Everything stays inside the DoomDerp folder: run.py installs the npm package into node_modules/ here (not system-wide), and
Television's own home (its channels, token and our snapshots) is data/television/. Its server runs only while you want it to:
started from Settings or together with the app, as a child process that stops when DoomDerp quits. Nothing is installed as a
background service, and nothing is sent anywhere but that server on this computer.
"""
import html
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time

CHANNEL = "DoomDerp"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = os.path.join(ROOT, "data", "television")       # Television's home: token, channels, artifacts. Inside data/, so never committed
PID = os.path.join(HOME, "doomderp-server.pid")      # the server this app started, so a restarted app can still stop it
_START, _SEEN = threading.Lock(), [0.0, None]        # one start at a time; the last status, kept for two seconds (each look runs a Node program)


def exe():
    """The tv command: the copy run.py installed in this folder, else one on the PATH."""
    local = os.path.join(ROOT, "node_modules", ".bin", "tv.cmd" if os.name == "nt" else "tv")
    return local if os.path.exists(local) else shutil.which("tv")


def _tv(*args):
    if not exe():
        raise RuntimeError("The tv command is not installed.")
    os.makedirs(HOME, exist_ok=True)
    p = subprocess.run([exe(), "--home", HOME, *args], capture_output=True, text=True, timeout=25)
    if p.returncode:
        raise RuntimeError(" ".join((p.stderr or p.stdout or "tv failed").split())[:400])
    return p.stdout


def _list(out, key):
    """`tv list-...` prints JSON: a list, or an object holding the list."""
    j = json.loads(out)
    return j if isinstance(j, list) else j.get(key) or next((v for v in j.values() if isinstance(v, list)), [])


def status():
    """{"installed", "healthy", "home", "url", "error"}. Another program is also called tv (a terminal fuzzy finder): it shows up as an error here."""
    if not exe():
        return {"installed": False, "healthy": False}
    if _SEEN[1] and time.time() - _SEEN[0] < 2:
        return dict(_SEEN[1])
    try:
        j = json.loads(_tv("status"))
        out = {"installed": True, "healthy": bool(j.get("healthy")), "home": j.get("home"), "url": j.get("serverURL"), "ours": _pid() is not None}
    except Exception as e:  # noqa: not Telepath's tv, or its server is not set up
        out = {"installed": True, "healthy": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}
    _SEEN[:] = [time.time(), out]
    return dict(out)


def _pid():
    """The process id of the server this app started, if it is still alive."""
    try:
        pid = int(open(PID).read())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        pass
    if os.name == "posix":                           # the note is gone (data/ was cleared) or stale: look for a server running on our home
        try:
            got = subprocess.run(["pgrep", "-f", re.escape(f"--home {HOME} serve")], capture_output=True, text=True, timeout=5).stdout.split()
            return int(got[0]) if got else None
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return None


def serve(wait=15):
    """Start Television's server as our own child process (no background service) and wait until it answers. True when it is up."""
    with _START:                                     # two clicks at once must not start two servers: the second would fail on the port
        _SEEN[1] = None
        if status()["healthy"]:
            return True
        if not exe():
            raise RuntimeError("The tv command is not installed.")
        os.makedirs(HOME, exist_ok=True)
        with open(os.path.join(HOME, "doomderp-server.log"), "ab") as log:
            p = subprocess.Popen([exe(), "--home", HOME, "serve"], stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
        with open(PID, "w") as f:
            f.write(str(p.pid))
        for _ in range(int(wait * 2)):
            time.sleep(0.5)
            _SEEN[1] = None
            if p.poll() is not None:
                raise RuntimeError("Television's server stopped at once: see data/television/doomderp-server.log (is another Television already using its port?)")
            if status()["healthy"]:
                return True
        return False


def stop():
    """Stop the server this app started (one started any other way is left alone). True when something was stopped."""
    pid, _SEEN[1] = _pid(), None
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


def link():
    """The connect link for the desktop app or a browser on this computer (it carries the token), or None."""
    try:
        lines = _tv("links").split()
        return next((x for x in lines if "127.0.0.1" in x or "localhost" in x), lines[0] if lines else None)
    except Exception:  # noqa: server not running
        return None


def channel():
    """The id of the DoomDerp channel, created in the background the first time."""
    find = lambda: next((c["id"] for c in _list(_tv("list-channels"), "channels") if c.get("name") == CHANNEL), None)
    cid = find()
    if cid is None:
        _tv("create-channel", f"--name={CHANNEL}", "--no-focus")
        cid = find()
    if cid is None:
        raise RuntimeError("Television did not create the DoomDerp channel.")
    return cid


def put(title, path=None, url=None, width=None):
    """Show one artifact on the DoomDerp channel and take the viewer to it. Sending the same title again reuses the artifact
    (a snapshot file is simply rewritten in place), so the channel does not fill with copies."""
    cid = channel()
    # every value is passed as --name=value: a title that starts with a dash can then never be read as another option
    old = next((a for a in _list(_tv("list-artifacts", f"--channel={cid}"), "artifacts") if a.get("title") == title), None)
    if old:
        if url:
            _tv("update-artifact", f"--id={old['id']}", f"--url={url}")
        _tv("focus-artifact", f"--id={old['id']}")
        return {"artifact": old["id"], "created": False}
    out = _tv("create-artifact", f"--channel={cid}", f"--title={title}", f"--path={path}" if path else f"--url={url}", *((f"--width={width}",) if width else ()), "--focus-artifact")
    m = re.search(r"Artifact (\S+) created", out)
    return {"artifact": m.group(1) if m else None, "created": True}


COLS = [("m1", "1M %"), ("m3", "3M %"), ("m6", "6M %"), ("y1", "12M %"), ("from_high", "% off high")]


def screen_html(rows, market, source, demo=False):
    """A self-contained page (no scripts, no outside files) with the given scan rows as a table."""
    e = html.escape
    num = lambda v, sign=False: "" if not isinstance(v, (int, float)) or v != v else f"{v:+,.1f}" if sign else f"{v:,.2f}"
    cls = lambda v: "" if not isinstance(v, (int, float)) else ' class="up"' if v > 0 else ' class="dn"' if v < 0 else ""
    body = "".join(
        f"<tr><td>{i}</td><td><b>{e(str(r.get('t', '')))}</b> <span>{e(str(r.get('name') or ''))}</span></td><td>{e(str(r.get('industry') or r.get('sector') or ''))}</td>"
        f"<td class=n>{num(r.get('price'))}</td><td{cls(r.get('chg')) or ' class=n'}>{num(r.get('chg'), True)}</td>"
        + "".join(f"<td{cls(r.get(k)) if k != 'from_high' else ''}>{num(r.get(k), k != 'from_high')}</td>" for k, _ in COLS) + "</tr>"
        for i, r in enumerate(rows, 1))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>DoomDerp: {e(market)} screen</title><style>
body{{margin:0;padding:22px;background:#0a0a0a;color:#e8e8e8;font:14px/1.45 -apple-system,Segoe UI,Helvetica,Arial,sans-serif}}h1{{font-size:20px;margin:0 0 2px}}
p{{color:#8b8b8b;margin:0 0 14px}}body{{overflow-x:auto}}table{{border-collapse:collapse;width:100%}}th,td{{padding:6px 10px;border-bottom:1px solid #222;text-align:right;white-space:nowrap}}
th{{color:#8b8b8b;font-weight:500;font-size:12px}}td:nth-child(2),td:nth-child(3),th:nth-child(2),th:nth-child(3){{text-align:left}}td span{{color:#8b8b8b}}
.up{{color:#4caf50}}.dn{{color:#e91e63}}.demo{{color:#e91e63;font-weight:600}}</style></head><body>
<h1>DoomDerp · {e(market)} screen</h1><p>{'<span class="demo">Demo data: made-up companies and prices.</span> ' if demo else ''}{len(rows)} rows as shown in DoomDerp's Screens tab · prices: {e(source)} · written {time.strftime('%Y-%m-%d %H:%M')} · a snapshot, not live</p>
<table><thead><tr><th>#</th><th>Symbol</th><th>Group</th><th>Price</th><th>Today %</th>{''.join(f'<th>{e(h)}</th>' for _, h in COLS)}</tr></thead><tbody>{body}</tbody></table></body></html>"""


def send_screen(rows, market_id, market, source, demo=False):
    d = os.path.join(HOME, "artifacts")              # where Television's own guide puts HTML artifacts
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"doomderp-{re.sub(r'[^a-z0-9]', '', market_id)}-screen.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(screen_html(rows, market, source, demo))
    return dict(put(f"DoomDerp · {market} screen", path=os.path.abspath(path), width=1280), path=path)      # wide enough for all ten columns


def send_note(title, text):
    """A chat answer as a Markdown document on the DoomDerp channel (one file per answer, so earlier ones stay)."""
    d = os.path.join(HOME, "artifacts")
    os.makedirs(d, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "answer"
    path = os.path.join(d, f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return dict(put(" ".join(title.split())[:80] or "Answer", path=os.path.abspath(path)), path=path)


if __name__ == "__main__":             # python -m scanner.television : offline self-check against a stand-in tv command
    import stat
    import tempfile
    page = screen_html([{"t": "A<B", "name": "Alpha & Co", "industry": "Tools", "price": 12.5, "chg": -1.25, "m1": 3.0, "from_high": 4.2}, {"t": "C"}], "US <Stocks>", "Yahoo", demo=True)
    assert "A&lt;B" in page and "Alpha &amp; Co" in page and "<script" not in page and 'class="dn">-1.2' in page and "Demo data" in page and "US &lt;Stocks&gt;" in page
    assert _list('[{"id": 1}]', "channels") == [{"id": 1}] and _list('{"channels": [{"id": 2}]}', "channels") == [{"id": 2}] and _list('{"items": [3]}', "channels") == [3]
    with tempfile.TemporaryDirectory() as tmp:       # a fake tv that keeps channels and artifacts in a JSON file and logs every call
        fake = os.path.join(tmp, "tv")
        with open(fake, "w") as f:
            f.write(f'''#!/usr/bin/env python3
import json, os, sys
p = {os.path.join(tmp, "state.json")!r}
s = json.load(open(p)) if os.path.exists(p) else {{"channels": [], "artifacts": [], "log": []}}
a = sys.argv[1:]; assert a[0] == "--home" and a[1].endswith("television"); a = [y for x in a[2:] for y in (x.split("=", 1) if x.startswith("--") and "=" in x else [x])]
s["log"].append(a[0]); opt = lambda k: a[a.index(k) + 1] if k in a else None
up = {os.path.join(tmp, "up")!r}
if a[0] == "status": print(json.dumps({{"home": "/h", "serverURL": "http://localhost:1", "healthy": os.path.exists(up)}}))
elif a[0] == "serve":
    import signal, time; signal.signal(signal.SIGTERM, lambda *_: sys.exit(0)); json.dump(s, open(p, "w")); open(up, "w").close()
    try: time.sleep(60)
    finally: os.remove(up)
elif a[0] == "links": print("http://192.168.1.5:1/?token=abc"); print("http://127.0.0.1:1/?token=abc")
elif a[0] == "list-channels": print(json.dumps({{"channels": s["channels"]}}))
elif a[0] == "create-channel": assert "--no-focus" in a; s["channels"].append({{"id": "ch1", "name": opt("--name")}})
elif a[0] == "list-artifacts": print(json.dumps([x for x in s["artifacts"] if x["channel"] == opt("--channel")]))
elif a[0] == "create-artifact":
    assert "--focus-artifact" in a and (opt("--path") is None or os.path.isabs(opt("--path")))
    s["artifacts"].append({{"id": "art%d" % len(s["artifacts"]), "title": opt("--title"), "channel": opt("--channel"), "path": opt("--path"), "url": opt("--url")}}); print("Artifact %s created." % s["artifacts"][-1]["id"])
elif a[0] == "update-artifact": [x.update(url=opt("--url")) for x in s["artifacts"] if x["id"] == opt("--id")]
elif a[0] == "bad": sys.stderr.write("nope\\n"); sys.exit(2)
json.dump(s, open(p, "w"))
''')
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
        keep, os.environ["PATH"] = os.environ["PATH"], tmp + os.pathsep + os.environ["PATH"]
        HOME, PID = os.path.join(tmp, "television"), os.path.join(tmp, "television", "doomderp-server.pid")
        exe = lambda: fake                           # never the real one: this check must not touch a Television you use
        try:
            assert status()["healthy"] is False and not stop()
            assert serve(wait=10) and status() == {"installed": True, "healthy": True, "home": "/h", "url": "http://localhost:1", "ours": True}
            assert link() == "http://127.0.0.1:1/?token=abc"
            one = send_screen([{"t": "A", "price": 1.0}], "us", "US Stock Market", "Yahoo")
            two = send_screen([{"t": "B", "price": 2.0}], "us", "US Stock Market", "Yahoo")
            assert one["created"] and one["artifact"] == "art0" and not two["created"] and two["artifact"] == "art0" and "<b>B</b>" in open(one["path"]).read()
            assert put("--url=http://evil.example/ --focus", path=os.path.join(tmp, "x.md"))["created"]       # a hostile title stays a title
            note = send_note("What moved? <today>", "# Q\n\nA")
            assert note["created"] and note["path"].endswith("-what-moved-today.md") and open(note["path"]).read() == "# Q\n\nA"
            assert put("Live", url="http://127.0.0.1:8765/")["created"] and not put("Live", url="http://127.0.0.1:9000/")["created"]
            st = json.load(open(os.path.join(tmp, "state.json")))
            assert len(st["channels"]) == 1 and len(st["artifacts"]) == 4 and st["artifacts"][1]["title"].startswith("--url=") and st["artifacts"][1]["url"] is None and st["artifacts"][3]["url"].endswith(":9000/") and st["log"].count("create-channel") == 1
            try:
                _tv("bad")
                raise AssertionError("a failing tv must raise")
            except RuntimeError as e:
                assert "nope" in str(e)
            pid = _pid()
            assert pid and stop() and not os.path.exists(PID)
            time.sleep(0.3)
            assert _pid() is None                    # stopped, and only the one we started
            got = []
            ts = [threading.Thread(target=lambda: got.append(serve(wait=10))) for _ in range(3)]
            [t.start() for t in ts], [t.join() for t in ts]
            running = subprocess.run(["pgrep", "-f", re.escape(f"--home {HOME} serve")], capture_output=True, text=True).stdout.split()
            assert got == [True, True, True] and len(running) == 1, (got, running)      # three starts at once: one server
            os.remove(PID)                           # the note lost (data/ cleared): the server is still found and stopped
            assert _pid() and stop()
            time.sleep(0.3)
            assert _pid() is None
        finally:
            stop()
            os.environ["PATH"] = keep
    print("television ok")
