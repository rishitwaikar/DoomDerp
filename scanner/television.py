"""Television: put DoomTerminal's views on the agent-facing display by Telepath (github.com/telepath-computer/television, MIT).

Television is a separate program: a small server plus a viewer, driven by its `tv` command. This module only calls that command,
the way Television's own guide tells agents to: it keeps one channel called DoomTerminal and registers artifacts on it, either a
snapshot written as a self-contained HTML file or the live app by its local address.

Everything stays inside the DoomTerminal folder: run.py installs the npm package into node_modules/ here (not system-wide), and
Television's own home (its channels, token and our snapshots) is data/television/. Its server runs only while you want it to:
started from Settings or together with the app, as a child process that stops when DoomTerminal quits. Nothing is installed as a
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

CHANNEL = "DoomTerminal"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = os.path.join(ROOT, "data", "television")       # Television's home: token, channels, artifacts. Inside data/, so never committed
PID = os.path.join(HOME, "doomterminal-server.pid")      # the server this app started, so a restarted app can still stop it
_PUT = threading.Lock()                              # one registration at a time: two at once would both miss the other and add a copy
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
        with open(os.path.join(HOME, "doomterminal-server.log"), "ab") as log:
            p = subprocess.Popen([exe(), "--home", HOME, "serve"], stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
        with open(PID, "w") as f:
            f.write(str(p.pid))
        for _ in range(int(wait * 2)):
            time.sleep(0.5)
            _SEEN[1] = None
            if p.poll() is not None:
                raise RuntimeError("Television's server stopped at once: see data/television/doomterminal-server.log (is another Television already using its port?)")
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
    """The id of the DoomTerminal channel, created in the background the first time."""
    find = lambda: next((c["id"] for c in _list(_tv("list-channels"), "channels") if c.get("name") == CHANNEL), None)
    cid = find()
    if cid is None:
        _tv("create-channel", f"--name={CHANNEL}", "--no-focus")
        cid = find()
    if cid is None:
        raise RuntimeError("Television did not create the DoomTerminal channel.")
    return cid


def put(title, path=None, url=None, width=None):
    """Show one artifact on the DoomTerminal channel and take the viewer to it. Sending the same title again reuses the artifact
    (a snapshot file is simply rewritten in place), so the channel does not fill with copies."""
    title = "".join(ch for ch in str(title) if ch >= " ")[:120] or "Untitled"      # no control characters: a command line cannot carry them
    with _PUT:
        return _put(title, path, url, width)


def _put(title, path, url, width):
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


def clear():
    """Take every artifact off the DoomTerminal channel. Television only forgets them: the files stay in data/television/artifacts/."""
    cid = channel()
    arts = _list(_tv("list-artifacts", f"--channel={cid}"), "artifacts")
    for a in arts:
        _tv("delete-artifact", f"--id={a['id']}")
    return {"removed": len(arts)}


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
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>DoomTerminal: {e(market)} screen</title><style>
body{{margin:0;padding:22px;background:#0a0a0a;color:#e8e8e8;font:14px/1.45 -apple-system,Segoe UI,Helvetica,Arial,sans-serif}}h1{{font-size:20px;margin:0 0 2px}}
p{{color:#8b8b8b;margin:0 0 14px}}body{{overflow-x:auto}}table{{border-collapse:collapse;width:100%}}th,td{{padding:6px 10px;border-bottom:1px solid #222;text-align:right;white-space:nowrap}}
th{{color:#8b8b8b;font-weight:500;font-size:12px}}td:nth-child(2),td:nth-child(3),th:nth-child(2),th:nth-child(3){{text-align:left}}td span{{color:#8b8b8b}}
.up{{color:#4caf50}}.dn{{color:#e91e63}}.demo{{color:#e91e63;font-weight:600}}</style></head><body>
<h1>DoomTerminal · {e(market)} screen</h1><p>{'<span class="demo">Demo data: made-up companies and prices.</span> ' if demo else ''}{len(rows)} rows as shown in DoomTerminal's Screens tab · prices: {e(source)} · written {time.strftime('%Y-%m-%d %H:%M')} · a snapshot, not live</p>
<table><thead><tr><th>#</th><th>Symbol</th><th>Group</th><th>Price</th><th>Today %</th>{''.join(f'<th>{e(h)}</th>' for _, h in COLS)}</tr></thead><tbody>{body}</tbody></table></body></html>"""


def send_screen(rows, market_id, market, source, demo=False):
    d = os.path.join(HOME, "artifacts")              # where Television's own guide puts HTML artifacts
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"doomterminal-{re.sub(r'[^a-z0-9]', '', market_id)}-screen.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(screen_html(rows, market, source, demo))
    return dict(put(f"DoomTerminal · {market} screen", path=os.path.abspath(path), width=1280), path=path)      # wide enough for all ten columns


def send_note(title, text):
    """A chat answer as a Markdown document on the DoomTerminal channel (one file per answer, so earlier ones stay)."""
    d = os.path.join(HOME, "artifacts")
    os.makedirs(d, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "answer"
    path = os.path.join(d, f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return dict(put(" ".join(title.split())[:80] or "Answer", path=os.path.abspath(path)), path=path)


# ---------------------------------------------------------------- visual answers: text plus charts drawn from the scanner's own data
PAGE_CSS = """body{margin:0;padding:26px 30px;background:#0a0a0a;color:#e8e8e8;font:15px/1.55 -apple-system,Segoe UI,Helvetica,Arial,sans-serif}
h1{font-size:24px;margin:0 0 6px}h2{font-size:17px;margin:22px 0 8px}h3{font-size:15px;margin:16px 0 6px}p{margin:0 0 10px}a{color:#7fd6ff}
.muted{color:#8b8b8b}.demo{color:#e91e63;font-weight:600}.up{color:#4caf50}.dn{color:#e91e63}code{background:#1c1c1c;padding:1px 5px;border-radius:4px}
table{border-collapse:collapse;margin:8px 0 14px}th,td{padding:6px 12px;border-bottom:1px solid #242424;text-align:left;vertical-align:top}th{color:#8b8b8b;font-weight:500;font-size:13px}
.card{border:1px solid #242424;border-radius:12px;padding:16px 18px;margin:16px 0;background:#101010}.tiles{display:flex;flex-wrap:wrap;gap:10px;margin:10px 0}
.tile{min-width:108px;padding:9px 12px;border-radius:9px;background:#171717}.tile b{display:block;font-size:19px}.tile span{font-size:11px;color:#8b8b8b;text-transform:uppercase;letter-spacing:.04em}
.two{display:flex;flex-wrap:wrap;gap:18px}.two>div{flex:1;min-width:300px}svg{width:100%;height:auto;display:block}ul{margin:0 0 10px;padding-left:20px}"""


def _inline(s):
    """Bold, italics, code and http(s) links in text that is already escaped."""
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![\w*])\*([^*\s][^*]*?)\*(?!\w)", r"<i>\1</i>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    # [^\]\[]: a run of opening brackets must not make this rescan the rest of the line for each one
    return re.sub(r"\[([^\]\[]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" target="_blank" rel="noopener">\1</a>', s)


def md_html(text):
    """The subset of Markdown an answer uses (headings, paragraphs, lists, tables, bold, links) as HTML. Everything is escaped first."""
    out, mode = [], None
    def close():
        nonlocal mode
        if mode:
            out.append({"ul": "</ul>", "ol": "</ol>", "table": "</tbody></table>"}[mode])
            mode = None
    for raw in html.escape(str(text), quote=False).split("\n"):
        l = raw.strip()
        h, li, num = re.match(r"(#{1,3})\s+(.*)", l), re.match(r"[-*•]\s+(.*)", l), re.match(r"\d+[.)]\s+(.*)", l)
        if l.startswith("|") and l.endswith("|"):
            cells = [c.strip() for c in l[1:-1].split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                continue
            if mode != "table":
                close()
                out.append("<table><thead><tr>" + "".join(f"<th>{_inline(c)}</th>" for c in cells) + "</tr></thead><tbody>")
                mode = "table"
            else:
                out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in cells) + "</tr>")
        elif li or num:
            want = "ul" if li else "ol"
            if mode != want:
                close()
                out.append(f"<{want}>")
                mode = want
            out.append(f"<li>{_inline((li or num).group(1))}</li>")
        else:
            close()
            if h:
                n = len(h.group(1))
                out.append(f"<h{n}>{_inline(h.group(2))}</h{n}>")
            elif l:
                out.append(f"<p>{_inline(l)}</p>")
    close()
    return "\n".join(out)


def _fin(v):
    return isinstance(v, (int, float)) and v == v and abs(v) != float("inf")


def svg_line(values, first="", last="", w=860, h=230):
    """A price line with its low and high marked. `values` oldest first."""
    v = [float(x) for x in values if _fin(x)]
    if len(v) < 2:
        return ""
    lo, hi = min(v), max(v)
    span = (hi - lo) or 1.0
    X, Y = lambda i: 46 + i * (w - 60) / (len(v) - 1), lambda y: 14 + (hi - y) * (h - 44) / span
    pts = " ".join(f"{X(i):.1f},{Y(y):.1f}" for i, y in enumerate(v))
    col = "#4caf50" if v[-1] >= v[0] else "#e91e63"
    return (f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="price chart"><polygon points="46,{h - 30} {pts} {w - 14},{h - 30}" fill="{col}" opacity=".10"/>'
            f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="2"/><circle cx="{X(len(v) - 1):.1f}" cy="{Y(v[-1]):.1f}" r="3.5" fill="{col}"/>'
            f'<g fill="#8b8b8b" font-size="11"><text x="4" y="{Y(hi) + 4:.0f}">{hi:,.2f}</text><text x="4" y="{Y(lo) + 4:.0f}">{lo:,.2f}</text>'
            f'<text x="46" y="{h - 10}">{html.escape(str(first))}</text><text x="{w - 14}" y="{h - 10}" text-anchor="end">{html.escape(str(last))}</text></g></svg>')


def svg_bars(pairs, unit="%", w=420, h=200):
    """Vertical bars for [(label, value)], green above zero and red below."""
    p = [(str(k), float(v)) for k, v in pairs if _fin(v)]
    if not p:
        return ""
    top, bot = max(0.0, max(v for _, v in p)), min(0.0, min(v for _, v in p))
    span = (top - bot) or 1.0
    Y, bw = lambda y: 22 + (top - y) * (h - 62) / span, (w - 20) / len(p)
    out = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="bar chart"><line x1="6" x2="{w - 6}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" stroke="#333"/>']
    for i, (k, v) in enumerate(p):
        x, y0, y1 = 10 + i * bw + bw * 0.18, Y(max(v, 0)), Y(min(v, 0))
        out.append(f'<rect x="{x:.1f}" y="{y0:.1f}" width="{bw * 0.64:.1f}" height="{max(1.5, y1 - y0):.1f}" rx="3" fill="{"#4caf50" if v >= 0 else "#e91e63"}"/>'
                   f'<text x="{x + bw * 0.32:.1f}" y="{(y0 - 5 if v >= 0 else y1 + 14):.1f}" text-anchor="middle" font-size="12" fill="#e8e8e8">{v:+,.1f}{html.escape(unit)}</text>'
                   f'<text x="{x + bw * 0.32:.1f}" y="{h - 8}" text-anchor="middle" font-size="11" fill="#8b8b8b">{html.escape(k[:14])}</text>')
    return "".join(out) + "</svg>"


def tiles(pairs):
    """[(label, text, colour class or "")] as a row of tiles; empty values are left out."""
    e = html.escape
    return '<div class="tiles">' + "".join(f'<div class="tile"><span>{e(str(k))}</span><b class="{c}">{e(str(v))}</b></div>' for k, v, c in pairs if v not in (None, "", "–")) + "</div>"


def symbol_card(row, closes=(), first="", last="", insiders=None, insider_note=""):
    """One symbol as a card: price line, return bars, scanner metrics, fundamentals, and insider buying against selling.
    Everything comes from the scan (row, closes) and its caches; `insiders` are rows in scanner/insiders.py's shape."""
    e, f = html.escape, row.get("fund") or {}
    pc = lambda v, d=1: f"{v:+,.{d}f}%" if _fin(v) else None
    nm = lambda v, d=1, suf="": f"{v:,.{d}f}{suf}" if _fin(v) else None
    cl = lambda v: "up" if _fin(v) and v > 0 else "dn" if _fin(v) and v < 0 else ""
    out = [f'<div class="card"><h2 style="margin-top:0">{e(str(row.get("t", "")))} <span class="muted">{e(str(row.get("name") or ""))}{" · " + e(str(row.get("industry") or row.get("sector"))) if row.get("industry") or row.get("sector") else ""}</span></h2>']
    out.append(tiles([("Price", nm(row.get("price"), 2), ""), ("Today", pc(row.get("chg")), cl(row.get("chg"))), ("Below 52-week high", nm(row.get("from_high"), 1, "%"), ""),
                      ("3M rank (1-99)", row.get("r_m3"), ""), ("6M rank (1-99)", row.get("r_m6"), ""), ("Stage", (row.get("st") or {}).get("name"), ""),
                      ("Volume vs usual", nm(row.get("relvol"), 1, "×"), "")]))
    line, bars = svg_line(closes, first, last), svg_bars([("1 week", row.get("w1")), ("1 month", row.get("m1")), ("3 months", row.get("m3")), ("6 months", row.get("m6")), ("12 months", row.get("y1"))])
    if line or bars:
        out.append(f'<div class="two"><div style="flex:2"><h3>Price, last {len(closes)} sessions</h3>{line}</div><div><h3>Return</h3>{bars}</div></div>')
    fund = tiles([("P/E", nm(f.get("pe")), ""), ("Forward P/E", nm(f.get("fpe")), ""), ("Price / book", nm(f.get("pb")), ""), ("Profit margin", nm(f.get("margin"), 1, "%"), ""),
                  ("Return on equity", nm(f.get("roe"), 0, "%"), ""), ("EPS growth (qtr, y/y)", pc(f.get("eps_growth_q"), 0), cl(f.get("eps_growth_q"))),
                  ("Revenue growth (qtr, y/y)", pc(f.get("rev_growth_q"), 0), cl(f.get("rev_growth_q"))), ("Short % of float", nm(f.get("short_pct"), 1, "%"), ""),
                  ("Institutions own", nm(f.get("inst_pct"), 0, "%"), ""), ("Next earnings", f.get("next_earnings"), "")])
    if 'class="tile"' in fund:
        out.append("<h3>Fundamentals</h3>" + fund)
    if insiders:
        buy = sum(r[8] or 0 for r in insiders if r[5] == "P")
        sell = sum(r[8] or 0 for r in insiders if r[5] == "S")
        rows = "".join(f'<tr><td>{e(str(r[1]))}</td><td>{e(str(r[3]))} <span class="muted">{e(str(r[4] or ""))}</span></td><td class="{"up" if r[5] == "P" else "dn"}">{"Bought" if r[5] == "P" else "Sold"}</td>'
                       f'<td>{(r[6] or 0):,.0f}</td><td>{("$%s" % format(r[8], ",.0f")) if r[8] else ""}</td></tr>' for r in sorted(insiders, key=lambda r: r[1], reverse=True)[:6])
        out.append(f'<h3>Insiders, open-market trades <span class="muted">{e(insider_note)}</span></h3><div class="two"><div>{svg_bars([("Bought", buy / 1e6), ("Sold", -sell / 1e6)], "M", 300, 170)}</div>'
                   f'<div style="flex:2"><table><thead><tr><th>Filed</th><th>Who</th><th></th><th>Shares</th><th>Value</th></tr></thead><tbody>{rows}</tbody></table></div></div>')
    return "".join(out) + "</div>"


def market_card(rows, market):
    """No symbol was named: the scan's strongest symbols as bars."""
    top = [r for r in rows if _fin(r.get("m3"))][:10]
    if not top:
        return ""
    return (f'<div class="card"><h2 style="margin-top:0">{html.escape(market)} <span class="muted">· strongest by 3- and 6-month rank in the last scan</span></h2>'
            + svg_bars([(str(r["t"]).split(".")[0], r["m3"]) for r in top], "%", 860, 230) + '<p class="muted">Three-month return of each.</p></div>')


def answer_html(title, text, cards=(), source="", demo=False):
    e = html.escape
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(title)}</title><style>{PAGE_CSS}</style></head><body><h1>{e(title)}</h1>'
            f'<p class="muted">{"<span class=demo>Demo data: the charts below are made-up companies and prices.</span> " if demo else ""}DoomTerminal · {time.strftime("%Y-%m-%d %H:%M")}'
            f'{" · charts and figures from the scanner (" + e(source) + ")" if cards else ""}</p>{"".join(cards)}{md_html(text)}</body></html>')


def send_answer(title, text, cards=(), source="", demo=False):
    """A chat answer as a page on the DoomTerminal channel: the scanner's charts first, then the text. One file per answer."""
    d = os.path.join(HOME, "artifacts")
    os.makedirs(d, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "answer"
    path = os.path.join(d, f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(answer_html(title, text, cards, source, demo))
    return dict(put(" ".join(title.split())[:80] or "Answer", path=os.path.abspath(path), width=1100), path=path)


if __name__ == "__main__":             # python -m scanner.television : offline self-check against a stand-in tv command
    import stat
    import tempfile
    page = screen_html([{"t": "A<B", "name": "Alpha & Co", "industry": "Tools", "price": 12.5, "chg": -1.25, "m1": 3.0, "from_high": 4.2}, {"t": "C"}], "US <Stocks>", "Yahoo", demo=True)
    assert "A&lt;B" in page and "Alpha &amp; Co" in page and "<script" not in page and 'class="dn">-1.2' in page and "Demo data" in page and "US &lt;Stocks&gt;" in page
    m = md_html("# T <x>\n\nA **b** and [l](https://a.b/c) and [bad](javascript:alert(1))\n\n- one\n- two\n\n| h1 | h2 |\n|---|---|\n| a | *b* |\n\n1. first")
    assert "<h1>T &lt;x&gt;</h1>" in m and "<b>b</b>" in m and '<a href="https://a.b/c"' in m and "javascript:alert" in m and 'href="javascript' not in m
    assert "<ul>\n<li>one</li>\n<li>two</li>\n</ul>" in m and "<th>h1</th>" in m and "<td><i>b</i></td>" in m and "<ol>\n<li>first</li>\n</ol>" in m and "<script" not in md_html("<script>x</script>")
    t0 = time.time()
    md_html("[" * 30000 + "](" * 3000 + "*" * 30000 + "`" * 9999)
    assert time.time() - t0 < 1.5, "a hostile line must not stall the page"
    assert svg_line([1, 2]) and not svg_line([1]) and "polyline" in svg_line([3, float("nan"), 1, 2], "a<b", "c") and "a&lt;b" in svg_line([3, 1, 2], "a<b", "c")
    assert svg_bars([("a", 5), ("b", -3), ("c", None)]).count("<rect") == 2 and not svg_bars([("a", None)])
    card = symbol_card({"t": "N<V", "name": "Nv & Co", "price": 138.81, "chg": -7.8, "m1": -27.0, "m3": 5.0, "from_high": 30.2, "r_m3": 40, "st": {"name": "Stage 4"},
                        "fund": {"pe": 31.2, "margin": 55.0, "rev_growth_q": 103.0, "next_earnings": "2027-02-20"}}, [150, 151, 138.81], "2026-01-02", "2026-12-04",
                       [["NV", "2026-12-01", "2026-11-30", "Doe <J>", "CFO", "S", 1000, 150.0, 150000, None, "x"], ["NV", "2026-11-01", "2026-10-30", "Roe", "Dir", "P", 10, 190.0, 1900, None, "x"]], "last 90 days")
    assert "N&lt;V" in card and "Nv &amp; Co" in card and "Doe &lt;J&gt;" in card and "-7.8%" in card and "Stage 4" in card and "31.2" in card and "+103%" in card and card.count("<svg") == 3 and "<script" not in card
    bare = symbol_card({"t": "X", "price": 1.0})
    assert "Fundamentals" not in bare and "Insiders" not in bare and "<svg" not in bare        # nothing known: nothing drawn, nothing invented
    pg = answer_html("Why <now>?", "Because **x**.", [card], "Yahoo", demo=True)
    assert pg.index("N&lt;V") < pg.index("Because <b>x</b>") and "Demo data" in pg and "Why &lt;now&gt;?" in pg and market_card([{"t": "A.NS", "m3": 5.0}, {"t": "B"}], "M & Co").count("<rect") == 1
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
elif a[0] == "delete-artifact": s["artifacts"] = [x for x in s["artifacts"] if x["id"] != opt("--id")]
elif a[0] == "update-artifact": [x.update(url=opt("--url")) for x in s["artifacts"] if x["id"] == opt("--id")]
elif a[0] == "bad": sys.stderr.write("nope\\n"); sys.exit(2)
json.dump(s, open(p, "w"))
''')
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
        keep, os.environ["PATH"] = os.environ["PATH"], tmp + os.pathsep + os.environ["PATH"]
        HOME, PID = os.path.join(tmp, "television"), os.path.join(tmp, "television", "doomterminal-server.pid")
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
            assert clear() == {"removed": 4} and clear() == {"removed": 0} and send_note("After", "x")["created"]
            assert put("nul\x00 and\ttab", path=os.path.join(tmp, "x.md"))["created"]        # control characters are dropped, not fatal
            both = []
            two = [threading.Thread(target=lambda: both.append(put("Same title", path=os.path.join(tmp, "x.md"))["created"])) for _ in range(4)]
            [t.start() for t in two], [t.join() for t in two]
            assert sorted(both) == [False, False, False, True], both                       # four at once: one artifact
            ans = send_answer("Why? <b>", "text", ["<div class=card>c</div>"], "Yahoo")
            assert ans["created"] and ans["path"].endswith("-why-b.html") and "<div class=card>c</div>" in open(ans["path"]).read()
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
