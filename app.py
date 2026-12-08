#!/usr/bin/env python3
"""DoomTerminal - local web app.

    python3 app.py            # opens http://127.0.0.1:8765 in your browser
    python3 app.py --check    # quick connectivity test (about 5 requests)

Only listens on 127.0.0.1 (your computer), never on your network. SCANNER_MOCK=1 runs on made-up data with no network.
"""
import json
import math
import os
import re
import sys
import threading
import time
import traceback
import webbrowser
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def quit_now(*_):
    """Ctrl+C: leave at once and quietly, wherever the program is (starting up, scanning, serving). Files are written to a
    .tmp copy and swapped in, so quitting cannot corrupt them."""
    print("\nBye.", flush=True)
    try:                                             # the Television server, if this app started it, goes down with the app
        sys.modules["scanner.television"].stop()
    except Exception:  # noqa: not loaded yet, or nothing to stop
        pass
    try:                                             # and the globe on the Flows tab
        sys.modules["scanner.globe"].stop()
    except Exception:  # noqa
        pass
    try:                                             # and the live node: with the app gone, nobody could approve or halt anything
        sys.modules["scanner.live"].stop_node()
    except Exception:  # noqa
        pass
    os._exit(0)


import signal  # noqa: E402
signal.signal(signal.SIGINT, quit_now)
try:                                                 # macOS allows only 256 open files by default: too few once OpenBB and the option chains are busy
    import resource
    _soft, _hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(4096, _hard) if _hard != resource.RLIM_INFINITY else 4096, _hard))
except Exception:  # noqa: Windows has no such limit to raise; a refusal is not fatal
    pass
try:                                                 # a python.org install on macOS has no root certificates until you run its "Install Certificates"
    import certifi                                   # command, and every HTTPS call then fails; certifi's bundle (it comes with requests) always works
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
except ImportError:
    pass
# The market picked in the Markets menu (scanner/markets.py): saved in the settings, read by the scanner modules as they are imported.
try:
    with open(os.path.join(HERE, "data", "settings.json")) as _f:
        MARKET = re.sub(r"[^a-z0-9_]", "", str(json.load(_f).get("market") or "us")) or "us"
except (OSError, ValueError, AttributeError):
    MARKET = "us"
os.environ["SCANNER_MARKET"] = MARKET
MDIR = os.path.join(HERE, "data", *(() if MARKET == "us" else (MARKET,)))      # the same folder scanner/engine.py uses
# First run of a market (no real prices yet, and "Load the real market" was never pressed): open on demo data so every tab works at once.
GO_LIVE = os.path.join(MDIR, ".real")
AUTO_DEMO = ("SCANNER_MOCK" not in os.environ and "--check" not in sys.argv and not os.path.exists(GO_LIVE) and MARKET != "bot"      # Bot has no prices of its own
             and not any(os.path.exists(os.path.join(MDIR, f)) for f in ("prices.pkl", "prices.pkl.import")))
if AUTO_DEMO:
    os.environ["SCANNER_MOCK"] = "1"              # read by scanner/sources.py when it is imported below

from scanner import assistant, bots, credit, doombt, events, filings, globe, lab, live, markets, metrics, obbdata, obbx, portfolio, research, series, sources, stage, television, value  # noqa: E402
from scanner import engine as eng  # noqa: E402
from scanner import insiders as insidersmod  # noqa: E402
from scanner import options as optmod  # noqa: E402
from scanner import telegram as tgmod  # noqa: E402
from scanner.ratelimit import PROFILES, RateLimited  # noqa: E402
from scanner.vault import Vault, slug  # noqa: E402

PORT = int(os.environ.get("PORT", "8765"))
STATIC = os.path.join(HERE, "static")
def apply_source(s):
    """Settings > Data source, applied once at start (OpenBB must first be imported in the main thread).
    Returns an error text when OpenBB is chosen but it or the provider is missing: the app then runs on Yahoo."""
    try:
        sources.use_openbb(s.get("openbb_provider") or "yfinance" if s.get("data_source") == "openbb" else None)
        if sources.OPENBB and s.get("fred_api_key"):        # Settings > Data source: the key for the Credit gauges, for this run only
            from openbb import obb
            obb.user.credentials.fred_api_key = s["fred_api_key"]
    except Exception as e:  # noqa: not installed, unknown provider, or OpenBB itself failing to load
        return str(e) or type(e).__name__


SOURCE_ERROR = apply_source(eng.load_settings())
if sources.OPENBB:
    obbx.warm()                                      # the OpenBB tab's command list, read in the background
filings.use(eng.load_settings().get("edgar_identity"), os.path.join(HERE, "data"))
if eng.load_settings().get("tv_autostart") and television.exe():
    threading.Thread(target=lambda: television.serve() if True else None, daemon=True).start()      # Settings > Television: start it with the app
if "--check" not in sys.argv:
    threading.Thread(target=series.watch, daemon=True).start()       # DoomBot > Flows: one line a day for every outside series (scanner/series.py)
    threading.Thread(target=lab.watch, daemon=True).start()          # DoomBot > Agent: recipes an AI agent drops into data/bot/lab/inbox/
signal.signal(signal.SIGINT, quit_now)               # again: OpenBB installs its own Ctrl+C handler when it loads
ENGINE = eng.Engine()
BOT = markets.CUR_ID == "bot"                        # DoomBot reads the other markets' caches: nothing to scan
if not ENGINE.results and not BOT:                   # prices on disk but no results: compute them, no full download; demo: make the demo market
    ENGINE.start("cached") if ENGINE.prices else sources.MOCK and ENGINE.start("full")
US, BENCH = markets.CUR_ID == "us", sources.BENCHMARKS[0]
VDIR = os.path.join(HERE, "vault" if US else "vault-" + markets.CUR_ID)      # Notes tab: a folder of Markdown notes, one per market
NEW_VAULT = not os.path.isdir(VDIR)
VAULT = Vault(VDIR)
if BOT:                                              # DoomBot's notes ship in docs/bot-notes/: copy in any that are missing
    SEED = os.path.join(HERE, "docs", "bot-notes")
    for root, _, files in os.walk(SEED):
        for f in files:
            rel = os.path.relpath(os.path.join(root, f), SEED)
            if f.endswith(".md") and not VAULT.exists(rel):
                with open(os.path.join(root, f), encoding="utf-8") as fh:
                    VAULT.write_note(rel, fh.read())
elif NEW_VAULT:                                      # another market's first start: two starter notes, like vault/ has
    VAULT.write_note("Welcome.md", f"# Welcome\n\nNotes for the {markets.CUR['name']} market live in this folder ({os.path.basename(VDIR)}/), apart from "
                                   "your other markets' notes. Link notes with [[double brackets]]; [[Watchlist]] feeds the watchlist panel.\n")
    VAULT.write_note("Watchlist.md", "# Watchlist\n\n" + "".join(f"- [[{s}]] {label}\n" for s, label in markets.CUR["bench"]))
P_PORTFOLIO = os.path.join(eng.DATA, "portfolio.json")
INSIDERS = obbdata.Insiders(eng.DATA, ENGINE.side_limiter, ENGINE.log)      # used when Settings > Data source is OpenBB
TABS = ("tv", "notes", "calendar", "insiders", "credit", "options", "portfolio", "obb")     # tabs Settings can hide
TYPES = {".woff2": "font/woff2", ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".svg": "image/svg+xml", ".ico": "image/x-icon"}
TICKER = re.compile(r"[^A-Z0-9.\-^=]")


def ticker(x):
    t = TICKER.sub("", str(x or "").upper())[:12]
    return t.replace(".", "-") if US else t          # Yahoo writes US share classes as BRK-B; elsewhere the dot matters (SHEL.L)


def closes(tickers):
    """{ticker: daily closes}, downloading any that are not cached (1 Yahoo request each)."""
    out = {}
    for t in dict.fromkeys(tickers):
        try:
            df = ENGINE.history(t)
        except RateLimited:
            df = None
        if df is not None:
            out[t] = df["Close"].dropna()
    return out


class Host:
    """What the Telegram blocks (scanner/telegram.py) can read."""
    engine, vault = ENGINE, VAULT

    @staticmethod
    def portfolio():
        items = portfolio.clean(eng._load_json(P_PORTFOLIO, []))
        return portfolio.analyse(items, closes([BENCH] + [p["und"] for p in items]), BENCH, markets.CUR.get("unit", "units"), "options" in markets.CUR["tabs"])

    @staticmethod
    def events(days=4):
        return events.calendar(date.today(), date.today() + timedelta(days=days), {})["events"]


TG = tgmod.Telegram(Host, eng.load_settings, eng.save_settings)


def scanner_context(question):
    """What the AI assistant gets when its Scanner switch is on: the market summary, the strongest symbols of the last scan,
    and the scan's figures for any symbol named in the question."""
    rows = {r["t"]: r for r in ENGINE.rows()}
    if not rows:
        return "The scanner has no scan yet."
    line = lambda r: (f"{r['t']} ({r.get('name') or ''}; {r.get('industry') or ''}) price {r.get('price')} day {r.get('chg')}% 1M {r.get('m1')}% 3M {r.get('m3')}% "
                      f"6M {r.get('m6')}% 12M {r.get('y1')}% | 1-99 ranks 3M {r.get('r_m3')} 6M {r.get('r_m6')} | {r.get('from_high')}% below 52-week high | "
                      f"{(r.get('st') or {}).get('name') or 'no stage'}")
    asked = [rows[w] for w in dict.fromkeys(re.findall(r"[A-Z^][A-Z0-9.=\-]{0,11}", str(question).upper())) if w in rows][:8]
    top = sorted((r for r in rows.values() if (r.get("dvol_m") or 0) >= 5 or not eng.STOCKS), key=lambda r: -((r.get("r_m3") or 0) + (r.get("r_m6") or 0)))[:12]
    return (f"Market: {markets.CUR['name']}. Scan of {(ENGINE.results or {}).get('generated')}, {len(rows)} symbols"
            + (" (DEMO DATA: made-up prices)" if sources.MOCK else "") + ".\n" + tgmod.b_market(Host).replace("*", "")
            + ("\n\nSymbols named in the question:\n" + "\n".join(map(line, asked)) if asked else "")
            + "\n\nStrongest by 3- and 6-month rank:\n" + "\n".join(map(line, top)))


def named_symbols(question, limit=3):
    """Scan rows the question is about: a ticker written in capitals or after a $, or a company called by the first word of its name."""
    rows, q = {r["t"]: r for r in ENGINE.rows()}, str(question)
    base = {t.split(".")[0]: t for t in rows}          # RELIANCE finds RELIANCE.NS
    out = [base.get(w, w) for w in re.findall(r"\$?\b[A-Z][A-Z0-9.\-=]{0,11}\b", q) for w in [w.lstrip("$")] if w in rows or w in base]
    words = set(re.findall(r"[a-z][a-z'&]{3,}", q.lower())) - {"stock", "stocks", "bank", "group", "india", "indian", "american", "national", "first", "united", "general", "international"}
    out += [t for t, r in rows.items() if re.split(r"[\s,.]+", str(r.get("name") or "").lower())[0] in words]
    return [rows[t] for t in dict.fromkeys(out)][:limit]


def visual_cards(question):
    """Television answers: cards drawn from the scanner for the symbols the question names, or the market's leaders when it names none."""
    asked = named_symbols(question)
    if not asked:
        top = sorted((r for r in ENGINE.rows() if (r.get("dvol_m") or 0) >= 5 or not eng.STOCKS), key=lambda r: -((r.get("r_m3") or 0) + (r.get("r_m6") or 0)))
        return [c for c in [television.market_card(top, markets.CUR["name"])] if c]
    if eng.STOCKS:
        try:
            ENGINE.load_fundamentals([r["t"] for r in asked], limit=3)     # fills r["fund"]; cached three days
        except Exception:  # noqa: rate limit or no connection: the card simply has no fundamentals
            pass
    cards = []
    for r in asked:
        df = ENGINE.prices.get(r["t"])
        c = df["Close"].dropna().iloc[-252:] if df is not None else []
        ins, note = None, ""
        if US and "insiders" in markets.CUR["tabs"]:
            if sources.MOCK:
                ins, note = [x for x in insidersmod.demo(ENGINE.rows(), 400, r["t"]).get("corp", []) if x[0] == r["t"]], "· example trades (demo)"
            elif sources.OPENBB or (filings.IDENTITY and filings.status()["installed"]):
                ins, note = [x for x in INSIDERS.get([], 400, r["t"]).get("corp", [])][:200], "· last 400 days, from SEC filings"
        cards.append(television.symbol_card(r, [float(x) for x in c], c.index[0].strftime("%Y-%m-%d") if len(c) else "", c.index[-1].strftime("%Y-%m-%d") if len(c) else "", ins, note))
    return cards


def public_settings():
    """Settings for the browser: secrets are reduced to "is one saved" and its last 4 characters."""
    s = eng.load_settings()
    s["profiles"] = {k: {"rate": v[0], "threads": v[1], "hourly_cap": v[2]} for k, v in PROFILES.items()}
    s["mock"], s["auto_demo"] = sources.MOCK, AUTO_DEMO
    s["markets"] = markets.public()
    s["source_error"] = SOURCE_ERROR
    s["edgar"] = filings.status()
    s["telegram"] = TG.info()
    s["tg_blocks"] = {k: v[0] for k, v in tgmod.BLOCKS.items()}
    s["ai_providers"] = {k: v[0] for k, v in assistant.PROVIDERS.items()}
    for k in eng.SECRETS:
        v = s.pop(k, "") or ""
        s[k + "_set"], s[k + "_hint"] = bool(v), ("…" + v[-4:]) if len(v) > 8 else ""
    return s


def restart(drop=()):
    """Start the app again in half a second (the reply goes out first), without the environment variables in `drop`."""
    if AUTO_DEMO:                                    # we switched the demo on ourselves: the next copy must decide again, not inherit it
        drop = tuple(drop) + ("SCANNER_MOCK",)
    env = {k: v for k, v in os.environ.items() if k not in drop}
    env["NO_BROWSER"] = "1"                            # the page is already open
    def again():
        # Sockets and cache files the libraries opened would otherwise pile up in the new copy, restart after restart. They are marked
        # to close at the switch, not closed here: macOS guards some descriptors its own libraries open (after any network call),
        # and closing one of those by hand kills the process on the spot ("Python quit unexpectedly").
        try:
            import fcntl
            for fd in range(3, 4096):
                try:
                    fcntl.fcntl(fd, fcntl.F_SETFD, fcntl.fcntl(fd, fcntl.F_GETFD) | fcntl.FD_CLOEXEC)
                except OSError:
                    pass
        except ImportError:                          # Windows has no fcntl, and no guarded descriptors either
            os.closerange(3, 4096)
        os.execve(sys.executable, [sys.executable, os.path.abspath(__file__)] + sys.argv[1:], env)
    threading.Timer(0.5, again).start()


def no_nan(x):
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: no_nan(v) for k, v in x.items()}
    return [no_nan(v) for v in x] if isinstance(x, (list, tuple)) else x


class Handler(BaseHTTPRequestHandler):
    server_version = "DoomTerminal/1.0"

    def log_message(self, fmt, *args):  # quiet
        pass

    def _send(self, code, body, ctype="application/json"):
        if not isinstance(body, (bytes, bytearray)):
            try:
                body = json.dumps(body, separators=(",", ":"), default=str, allow_nan=False).encode()
            except ValueError:                      # NaN or infinity somewhere: browsers refuse those in JSON, so send them as empty
                body = json.dumps(no_nan(body), separators=(",", ":"), default=str).encode()
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass                                    # the browser left before the reply: nothing to do

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if not 0 < n <= 5_000_000:                     # nothing this app is sent comes near 5 MB
            return {}
        try:
            d = json.loads(self.rfile.read(n))
            return d if isinstance(d, dict) else {}
        except (ValueError, RecursionError):       # not JSON, not text at all, or nested absurdly deep
            return {}

    def _local_only(self):
        """Refuse requests another website makes from your browser, and DNS-rebinding tricks (a foreign Host header)."""
        ok = (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
        origin = self.headers.get("Origin")
        # Sec-Fetch-Site: browsers say when another site's page is the one asking. Pages may load (Television shows this app in a frame);
        # the API may not be called from elsewhere, not even by a GET that sends no Origin header.
        foreign = self.headers.get("Sec-Fetch-Site") == "cross-site" and self.path.startswith("/api/")
        if self.headers.get("Host") not in ok or (origin and origin not in tuple("http://" + h for h in ok)) or foreign:
            self._send(403, {"error": "forbidden"})
            return False
        return True

    # -------------------------------------------------------------- #
    def do_GET(self):
        if not self._local_only():
            return
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html"):
                return self._static("index.html")
            if u.path in ("/notes", "/notes/"):
                return self._static("notes/index.html")
            if u.path.startswith("/static/"):
                return self._static(u.path[len("/static/"):])
            if u.path == "/api/market.js":                    # loaded by the page before app.js: which market this is
                return self._send(200, ("window.MKT=" + json.dumps(markets.public()) + ";").encode(), TYPES[".js"])
            if u.path == "/api/status":
                st = ENGINE.get_status()
                st["ui"] = int(max(os.path.getmtime(os.path.join(STATIC, f)) for f in ("app.js", "index.html")))  # page version
                return self._send(200, st)
            if u.path == "/api/results":
                return self._send(200, ENGINE.results or {"rows": [], "market": {}, "generated": None})
            if u.path == "/api/settings":
                return self._send(200, public_settings())
            if u.path == "/api/notes/graph":
                g = VAULT.graph()
                wl = set(tgmod.WATCH_LINE.findall(VAULT.read_rel("Watchlist.md") or ""))
                for n in g["nodes"]:
                    n["watch"] = n["label"] in wl
                return self._send(200, dict(g, obsidian="obsidian://open?path=" + quote(VAULT.path, safe=""),
                                            ai=bool(eng.load_settings().get("ai_api_key") or eng.load_settings().get("ai_base_url"))))
            if u.path == "/api/notes/watchlist":             # the left-hand watchlist panel (vault/Watchlist.md + the last scan)
                rows, out = {r["t"]: r for r in ENGINE.rows()}, []
                for line in (VAULT.read_rel("Watchlist.md") or "").splitlines():
                    m = tgmod.WATCH_LINE.search(line)
                    if m and line.lstrip().startswith("-"):
                        r = rows.get(m.group(1)) or {}
                        out.append({"t": m.group(1), "why": line.split("]]", 1)[1].strip(" -–:"), "in_scan": bool(r), "name": r.get("name"),
                                    "price": r.get("price"), "chg": r.get("chg"), "stage": (r.get("st") or {}).get("name"),
                                    "from_high": r.get("from_high"), "earn": (r.get("fund") or {}).get("next_earnings")})
                return self._send(200, {"items": out, "scan": (ENGINE.results or {}).get("generated")})
            if u.path == "/api/notes/note":
                n = VAULT.read(int(q["id"])) if str(q.get("id", "")).isdigit() else None
                return self._send(200 if n else 404, n or {"error": "no such note"})
            if u.path == "/api/insiders":                     # example data only (scanner/insiders.py)
                t = ticker(q.get("t")) if q.get("t") else None
                try:
                    days = max(7, min(400, int(q.get("days") or 90)))
                except ValueError:
                    days = 90
                via = "OpenBB" if sources.OPENBB else "edgartools" if US and filings.IDENTITY and filings.status()["installed"] else None
                if via and not sources.MOCK:                          # real company insiders: the watchlist plus the 25 strongest liquid stocks
                    top = sorted((r for r in ENGINE.rows() if (r.get("dvol_m") or 0) >= 5), key=lambda r: -((r.get("r_m3") or 0) + (r.get("r_m6") or 0)))[:25]
                    wl = tgmod.WATCH_LINE.findall(VAULT.read_rel("Watchlist.md") or "")
                    d = dict(INSIDERS.get(list(dict.fromkeys(wl + [r["t"] for r in top])), days, t), via=via)
                else:
                    d = insidersmod.demo(ENGINE.rows(), 400 if t else days, t)
                if t:
                    row = next((x for x in ENGINE.rows() if x.get("t") == t), None)
                    d.update(ticker=t, row={k: row.get(k) for k in ("t", "name", "sector", "industry", "price", "chg", "mcap_b")} if row else None)
                return self._send(200, d)
            if u.path == "/api/television":                   # Settings > Television: is the tv command there and its server up
                st = television.status()
                return self._send(200, dict(st, link=television.link() if st["healthy"] else None, autostart=bool(eng.load_settings().get("tv_autostart"))))
            if u.path == "/api/volmap":                       # Volatility tab: realised volatility of the most-traded symbols
                return self._send(200, {"rows": metrics.volmap(ENGINE.rows(), ENGINE.prices), "demo": sources.MOCK})
            if u.path == "/api/credit":                       # gauges: example data; ticker lookup: Yahoo statements
                if q.get("t"):
                    return self._send(200, credit.lookup(ticker(q["t"]), ENGINE.side_limiter(), None, ENGINE.log))
                if sources.OPENBB and not sources.MOCK:               # real gauges: FRED through OpenBB; on any problem, the example ones with the reason
                    try:
                        return self._send(200, obbdata.gauges(eng.DATA, ENGINE.side_limiter(), ENGINE.log))
                    except Exception as e:  # noqa: OpenBB missing a provider, no FRED key, network
                        return self._send(200, dict(credit.gauges(), error=f"{type(e).__name__}: {str(e)[:300]}"))
                return self._send(200, credit.gauges())
            if u.path == "/api/options":                      # Options tab: one ticker's chain for the position designer
                t = ticker(q.get("t"))
                row = next((x for x in ENGINE.rows() if x.get("t") == t), None) or {}
                want = [x for x in (q.get("exps") or "").split(",") if re.fullmatch(r"\d{4}-\d\d-\d\d", x)]
                return self._send(200, optmod.payload(t, ENGINE.side_limiter(), ENGINE.history(t), row.get("name"),
                                                      (row.get("fund") or {}).get("next_earnings"), want))
            if u.path == "/api/candles":                      # designer chart: [[date, open, high, low, close], ...]
                df = ENGINE.history(ticker(q.get("t")))
                d = df.dropna(subset=["Close"]).iloc[-66:] if df is not None else []
                return self._send(200, {"candles": [[i.strftime("%Y-%m-%d")] + [round(float(r[k]), 2) for k in ("Open", "High", "Low", "Close")]
                                                    for i, r in (d.iterrows() if len(d) else [])]})
            if u.path == "/api/portfolio":
                return self._send(200, Host.portfolio())
            if u.path == "/api/bot/info":                     # DoomBot (scanner/bots.py)
                return self._send(200, dict(bots.info(), doombt={"ranges": doombt.RANGES, "max_perms": doombt.MAX_PERMS}))
            if u.path == "/api/live":                         # DoomBot > Live trader (scanner/live.py)
                return self._send(200, live.view())
            if u.path == "/api/flows":                        # DoomBot > Flows: the outside series and the globe (scanner/series.py, scanner/globe.py)
                if q.get("headlines"):                        # the newest articles for one news search
                    try:
                        return self._send(200, series.headlines(q["headlines"]))
                    except ValueError as e:
                        return self._send(200, {"error": str(e)})
                return self._send(200, dict(series.view(), globe=globe.status()))
            if u.path == "/api/bot/lab":                      # DoomBot > Agent: the hypotheses tested so far, or one full result (scanner/lab.py)
                return self._send(200, (lab.run_of(q.get("id")) or {"error": "No such run."}) if q.get("id") else lab.status())
            if u.path == "/api/bot/doombt":                   # progress and result of a DoomBT run (scanner/doombt.py)
                return self._send(200, doombt.status())
            if u.path == "/api/obb/catalog":                  # OpenBB tab (scanner/obbx.py)
                if not sources.OPENBB:
                    return self._send(200, {"off": True})
                if obbx.STATE["error"]:
                    return self._send(200, {"error": "OpenBB's command list could not be read: " + obbx.STATE["error"]})
                return self._send(200, obbx.catalog(obbx.have_key) if obbx.ready() else {"loading": True})
            if u.path == "/api/obb/describe":
                if not (sources.OPENBB and obbx.ready() and q.get("path") in obbx.tree()):
                    return self._send(200, {"error": "Unknown OpenBB command."})
                return self._send(200, obbx.describe(q["path"]))
            return self._send(404, {"error": "not found"})
        except RateLimited as e:
            return self._send(200, {"error": str(e)})
        except Exception as e:  # noqa
            traceback.print_exc()
            return self._send(500, {"error": str(e)})

    def do_POST(self):
        if not self._local_only():
            return
        u = urlparse(self.path)
        b = self._body()
        for k in ("id", "mode", "profile", "ai_provider", "what", "kind", "action", "data_source"):      # these are compared and looked up as text
            if not isinstance(b.get(k), (str, type(None))):
                b.pop(k)
        if not isinstance(b.get("tickers"), (list, type(None))):
            b.pop("tickers")
        try:
            if u.path == "/api/scan":
                return self._send(200, {"started": ENGINE.start(b["mode"] if b.get("mode") in ("full", "quick") else "update")})
            if u.path == "/api/go_live":                       # the demo bar's "Load the real market": restart on real data
                os.makedirs(os.path.dirname(GO_LIVE), exist_ok=True)
                open(GO_LIVE, "w").close()
                restart(("SCANNER_MOCK",))
                return self._send(200, {"ok": True})
            if u.path == "/api/market":                        # the Markets menu: save the choice and restart on that market's data
                if b.get("id") not in markets.MARKETS:
                    return self._send(400, {"error": "Unknown market."})
                if ENGINE.status["running"]:
                    return self._send(200, {"error": "A scan is running: press Stop first, then switch market."})
                s = eng.load_settings()
                s["market"] = b["id"]
                eng.save_settings(s)
                restart(("SCANNER_MOCK",) if AUTO_DEMO else ())     # the other market decides for itself whether it starts on demo data
                return self._send(200, {"ok": True})
            if u.path == "/api/stop":
                ENGINE.stop()
                return self._send(200, {"ok": True})
            if u.path == "/api/settings":
                s = eng.load_settings()
                if b.get("profile") in PROFILES:
                    s["profile"] = b["profile"]
                for k in ("min_price", "min_mcap_m", "enrich_top"):
                    try:
                        if b.get(k) not in (None, "") and math.isfinite(float(b[k])):
                            s[k] = max(0.0, float(b[k]))
                    except (TypeError, ValueError):
                        pass                           # not a number: keep the saved value
                if b.get("data_source") in ("yahoo", "openbb"):
                    s["data_source"] = b["data_source"]
                if re.fullmatch(r"[a-z_]{2,30}", str(b.get("openbb_provider") or "")):
                    s["openbb_provider"] = b["openbb_provider"]
                if str(b.get("fred_api_key") or "").strip():           # blank = keep the saved key
                    s["fred_api_key"] = re.sub(r"[^A-Za-z0-9]", "", str(b["fred_api_key"]))[:64]
                if b.get("fred_clear"):
                    s["fred_api_key"] = ""
                if isinstance(b.get("edgar_identity"), str):           # plain text: a name and an e-mail address, or blank to switch SEC filings off
                    s["edgar_identity"] = re.sub(r"[^\w .@+\-']", "", b["edgar_identity"]).strip()[:120]
                    filings.use(s["edgar_identity"], os.path.join(HERE, "data"))
                if isinstance(b.get("tabs_off"), list):
                    s["tabs_off"] = [t for t in b["tabs_off"] if t in TABS]
                if b.get("ai_provider") in assistant.PROVIDERS:
                    s["ai_provider"] = b["ai_provider"]
                if str(b.get("ai_api_key") or "").strip():               # blank = keep the saved key
                    s["ai_api_key"] = str(b["ai_api_key"]).strip()[:400]
                if b.get("ai_clear"):
                    s["ai_api_key"] = ""
                if re.fullmatch(r"[A-Za-z0-9._:/-]{2,100}", str(b.get("ai_model") or "")):
                    s["ai_model"] = b["ai_model"]
                if "ai_base_url" in b and re.fullmatch(r"(https?://[A-Za-z0-9._:/-]{4,200})?", str(b["ai_base_url"] or "").strip()):
                    s["ai_base_url"] = str(b["ai_base_url"] or "").strip()
                if "tg_schedules" in b:
                    s["tg_schedules"] = tgmod.clean_schedules(b["tg_schedules"])
                if "tg_commands" in b:
                    s["tg_commands"] = tgmod.clean_commands(b["tg_commands"])
                if re.fullmatch(r"[A-Za-z_]+(/[A-Za-z_+-]+){0,2}", str(b.get("tg_timezone") or "")):
                    s["tg_timezone"] = b["tg_timezone"]
                eng.save_settings(s)
                if "data_source" in b:                         # the source is applied at start: restart (the page waits and reloads its settings)
                    if ENGINE.status["running"]:
                        return self._send(200, dict(public_settings(), source_error="Saved, but a scan is running: press Stop, then Save again to switch."))
                    restart()
                    return self._send(200, {"restarting": True})
                return self._send(200, public_settings())
            if u.path == "/api/telegram":                      # Settings > Telegram: connect a bot, test it, preview, disconnect
                try:
                    if b.get("off"):
                        TG.off()
                    elif b.get("preview") is not None:         # what a message would say, without sending it
                        return self._send(200, {"text": tgmod.compose(Host, b["preview"].get("blocks"), b["preview"].get("text"))})
                    elif b.get("send") is not None:
                        if not TG.paired():
                            raise ValueError("Pair your phone first: send the 6-digit code to your bot.")
                        TG.send(tgmod.compose(Host, b["send"].get("blocks"), b["send"].get("text")))
                    elif str(b.get("token") or "").strip():
                        TG.set_token(str(b["token"]))
                    return self._send(200, TG.info())
                except (ValueError, RuntimeError, AttributeError) as e:
                    return self._send(200, dict(TG.info(), error=str(e)))
            if u.path == "/api/notes/new":
                title, folder = slug(str(b.get("title") or "").strip(), 80), slug(str(b.get("folder") or "Inbox"), 30) or "Inbox"
                if not title:
                    return self._send(400, {"error": "A note needs a title."})
                rel = f"{folder}/{title}.md"
                if VAULT.exists(rel):
                    return self._send(409, {"error": f"{rel} already exists."})
                VAULT.write_note(rel, f"---\ntags: [{folder.lower()}]\ncreated: {datetime.now():%Y-%m-%d %H:%M}\n---\n# {title}\n\n{b.get('text') or ''}\n")
                return self._send(200, {"note": rel})
            if u.path == "/api/notes/ask":                     # Notes tab: an AI model answers from your notes, with your own API key
                s = eng.load_settings()
                try:
                    return self._send(200, assistant.ask(b.get("q"), VAULT, s, scanner_context(b.get("q")) if b.get("scanner") else "",
                                                         [(h.get("role"), h.get("text")) for h in (b.get("history") or []) if isinstance(h, dict)],
                                                         notes=b.get("notes", True) is not False, web=bool(b.get("web"))))
                except (ValueError, RuntimeError) as e:
                    return self._send(200, {"error": str(e)})
                except Exception as e:  # noqa: network down, timeout
                    return self._send(200, {"error": f"Could not reach the AI provider ({type(e).__name__})."})
            if u.path == "/api/research":
                return self._research(b)
            if u.path == "/api/events":
                return self._events(b)
            if u.path == "/api/stock":
                return self._stock(b)
            if u.path == "/api/fund":
                data, n = ENGINE.load_fundamentals([ticker(t) for t in (b.get("tickers") or [])][:150])
                return self._send(200, {"fund": data, "requests": n})
            if u.path == "/api/portfolio":
                eng._save_json(P_PORTFOLIO, portfolio.clean(b.get("positions")))
                return self._send(200, Host.portfolio())
            if u.path == "/api/television":                    # show the live app, or a snapshot of the rows on screen, on Television
                try:
                    if b.get("what") in ("start", "stop"):
                        ok = television.serve() if b["what"] == "start" else television.stop()
                        return self._send(200, {"ok": ok} if ok or b["what"] == "stop" else {"error": "Television's server did not answer within 15 seconds: see data/television/doomterminal-server.log"})
                    if b.get("what") == "autostart":
                        s = eng.load_settings()
                        s["tv_autostart"] = bool(b.get("on"))
                        eng.save_settings(s)
                        return self._send(200, {"ok": True})
                    if b.get("what") == "note":                    # the Television tab's chat box: an answer as a document
                        if not str(b.get("text") or "").strip():
                            return self._send(200, {"error": "Nothing to put on Television."})
                        title = str(b.get("title") or "Answer")[:120]
                        try:
                            cards = visual_cards(title)
                        except Exception:  # noqa: a chart that cannot be drawn must not lose the answer
                            traceback.print_exc()
                            cards = []
                        return self._send(200, television.send_answer(title, str(b["text"])[:200000], cards, markets.public()["source"], sources.MOCK))
                    if b.get("what") == "clear":
                        return self._send(200, television.clear())
                    if b.get("what") == "live":
                        return self._send(200, television.put(f"DoomTerminal · live ({markets.CUR['name']})", url=f"http://127.0.0.1:{PORT}/"))
                    by = {r["t"]: r for r in ENGINE.rows()}
                    rows = [by[t] for t in dict.fromkeys(ticker(x) for x in (b.get("tickers") or [])[:100]) if t in by]
                    if not rows:
                        return self._send(200, {"error": "There are no rows to send yet: run a scan first."})
                    return self._send(200, television.send_screen(rows, markets.CUR_ID, markets.CUR["name"], markets.public()["source"], sources.MOCK))
                except Exception as e:  # noqa: tv missing, its server down, or a refusal: show what it said
                    return self._send(200, {"error": f"Television: {' '.join(str(e).split())[:300]}"})
            if u.path == "/api/obb/run":                       # OpenBB tab: run one listed command with the typed parameters
                if not (sources.OPENBB and obbx.ready()):
                    return self._send(200, {"error": "OpenBB is not ready."})
                try:
                    return self._send(200, obbx.run(str(b.get("path")), b.get("params"), ENGINE.side_limiter()))
                except Exception as e:  # noqa: a missing key, a wrong parameter, the source refusing or being down: show what it said
                    return self._send(200, {"error": f"{type(e).__name__}: {' '.join(str(e).split())[:600]}"})
            if u.path in ("/api/value", "/api/value/backtest") and "value" not in markets.CUR["tabs"]:
                return self._send(200, {"error": "This market has no Value tab."})
            if u.path in ("/api/value", "/api/value/backtest"):     # Value tab (scanner/value.py)
                ts = list(dict.fromkeys(filter(None, (ticker(t) for t in (b.get("tickers") or [])[:40])))) or value.SAMPLE.get(MARKET, [])
                if u.path == "/api/value":
                    fund, rows, sec, sec_error = ENGINE.load_fundamentals(ts, limit=40)[0], {r["t"]: r for r in ENGINE.rows()}, {}, None
                    if filings.IDENTITY and US and not sources.MOCK:       # US market: the ratios that company filings can give replace Yahoo's
                        for t in ts:
                            try:
                                sec[t] = filings.value_metrics(t, (rows.get(t) or {}).get("price"))
                            except Exception as e:  # noqa: not installed, unknown to the SEC, no connection: Yahoo's numbers stay
                                sec_error = f"{t}: {type(e).__name__}: {str(e)[:160]}"
                        fund = {t: dict(fund.get(t) or {}, **sec.get(t, {})) for t in ts}
                    return self._send(200, dict(value.payload(ts, rows, fund), sample=value.SAMPLE.get(MARKET, []), sec=sorted(t for t in sec if sec[t]), sec_error=sec_error))
                if ENGINE.status["running"]:
                    return self._send(200, {"error": "A scan is running: press Stop first."})
                bots.handoff(MARKET, ts)                       # DoomBot picks the portfolio up and backtests it as a basket
                s = eng.load_settings()
                s["market"] = "bot"
                eng.save_settings(s)
                restart(("SCANNER_MOCK",) if AUTO_DEMO else ())
                return self._send(200, {"ok": True})
            if u.path == "/api/live":                          # Live trader: every action here is a press of a button on the page
                try:
                    what = b.get("what")
                    if what == "settings":
                        live.config(b.get("settings"))
                    elif what == "propose":
                        live.propose()
                    elif what in ("approve", "reject"):
                        live.decide(b.get("id"), what == "approve")
                    elif what in ("halt", "release"):
                        live.halt(what == "halt")
                    elif what == "flatten":
                        live.flatten()
                    elif what == "start":
                        live.start_node()
                    elif what == "stop":
                        live.stop_node()
                    elif what == "wallet_new":                 # browser wallet: returns the message for the wallet to sign
                        return self._send(200, {"ok": True, "message": live.wallet_new(b.get("owner"))})
                    elif what == "wallet_done":
                        live.wallet_done(b.get("signature"), b.get("chain"))
                    elif what == "wallet_forget":
                        live.wallet_forget()
                    else:
                        return self._send(200, {"error": "Unknown action."})
                    return self._send(200, {"ok": True})
                except ValueError as e:
                    return self._send(200, {"error": str(e)})
            if u.path == "/api/flows":                         # Flows tab: every action is a press of a button on the page
                try:
                    what = b.get("what")
                    if what == "refresh":
                        if not series.spawn(True):
                            return self._send(200, {"error": "Demo mode has no feeds to ask." if sources.MOCK else "The feeds are being read right now."})
                    elif what == "globe_start":
                        globe.start(PORT)
                    elif what == "globe_stop":
                        globe.stop()
                    else:
                        series.configure(what, b)
                    return self._send(200, {"ok": True})
                except ValueError as e:
                    return self._send(200, {"error": str(e)})
            if u.path.startswith("/api/bot/"):                 # DoomBot: screen, backtest, DoomBT
                mids = [str(m) for m in (b.get("markets") or []) if isinstance(m, str)][:12]
                try:
                    if u.path == "/api/bot/screen":
                        return self._send(200, bots.screen(str(b.get("kind")), mids, b.get("params")))
                    if u.path == "/api/bot/history":           # a longer price history for the ticked markets' bot symbols, in the background
                        p = bots.clean("zscore", b.get("params"))
                        ok = bots.download_history(mids, p["n"], max(3, min(25, int(float(b.get("years") or 10)))), ENGINE.side_limiter(), ENGINE.log)
                        return self._send(200, dict(bots.info()["history"], started=ok))
                    if u.path == "/api/bot/replay":            # Backtest, stage 3: the rule traded order by order in NautilusTrader
                        return self._send(200, bots.replay(str(b.get("kind")), mids, b.get("params")))
                    if u.path == "/api/bot/lab":               # queue a recipe or a final test, as an agent's file in the inbox would
                        lab.submit({"final": b["final"]} if isinstance(b.get("final"), str) else b.get("recipe"))
                        return self._send(200, lab.status())
                    if u.path == "/api/bot/doombt":            # the four-step overfitting test, in the background
                        if b.get("stop"):
                            doombt.JOB["stop"] = True
                        elif not doombt.start(str(b.get("kind")), mids, b.get("params"), b.get("sweep"), b.get("train"), b.get("step"), b.get("perms")):
                            return self._send(200, dict(doombt.status(), error="A DoomBT run is already going. Wait for it, or stop it."))
                        return self._send(200, doombt.status())
                    if u.path == "/api/bot/compare":           # how alike the rules are, and what a mix of them would have done
                        return self._send(200, bots.compare(mids, b.get("params")))
                    if u.path == "/api/bot/backtest":
                        return self._send(200, bots.backtest(str(b.get("kind")), mids, b.get("params")))
                except ValueError as e:
                    return self._send(200, {"error": str(e)})
            return self._send(404, {"error": "not found"})
        except RateLimited as e:
            return self._send(200, {"error": str(e)})
        except Exception as e:  # noqa
            traceback.print_exc()
            return self._send(500, {"error": str(e)})

    def _stock(self, b):
        """Chart + metrics for any ticker, including ones outside the scan (1 request if not cached).
        stage=true adds the 50 / 100 / 150 / 200-day SMAs (the Stage Analysis view); otherwise plain candles."""
        t = ticker(b.get("t"))
        if not t:
            return self._send(400, {"error": "no ticker"})
        df = ENGINE.history(t)
        if df is None:
            return self._send(200, {"error": f"No price history for {t}"})
        row = next((r for r in ENGINE.rows() if r["t"] == t), None) or dict(metrics.compute_row(df) or {}, t=t, outside_scan=True)
        if "fund" not in row and b.get("fund", True):
            row["fund"] = ENGINE.load_fundamentals([t])[0].get(t)
        return self._send(200, {"row": row, "chart": stage.chart(df) if b.get("stage") else metrics.chart_payload(df)})

    def _events(self, b):
        """Calendar tab: official macro dates + mega-cap earnings (Yahoo, cached 24h)."""
        days = max(14, min(int(b.get("days") or 120), 450))
        err, earn, errs = None, {}, []
        try:
            if b.get("fetch_earnings", True) and US:      # the earnings list is the largest US companies
                earn, errs = events.megacap_earnings(ENGINE.side_limiter(), eng.DATA, refresh=bool(b.get("refresh")))
        except RateLimited as e:
            err = str(e)
        d = events.calendar(date.today() - timedelta(days=7), date.today() + timedelta(days=days), earn)
        d.update(earn_errors=errs[:5], error=err)
        return self._send(200, d)

    def _research(self, b):
        """Search tab: full research on any ticker (cached 12h on disk)."""
        t = ticker(b.get("ticker"))
        if not t:
            return self._send(400, {"error": "enter a ticker"})
        cdir = os.path.join(eng.DATA, "research")
        os.makedirs(cdir, exist_ok=True)
        cpath = os.path.join(cdir, f"{t}.json")
        df = ENGINE.history(t, 70)
        if not eng.STOCKS:                                   # no company behind a coin, a future or a currency pair: prices only
            if df is None:
                return self._send(200, {"ticker": t, "error": f"No price history for {t} from {markets.CUR.get('source')}.", "links": {}})
            known = next((r for r in ENGINE.rows() if r["t"] == t), {})
            return self._send(200, {"ticker": t, "basic": True, "generated": datetime.now().isoformat(timespec="seconds"), "name": known.get("name"),
                                    "group": known.get("sector"), "row": metrics.compute_row(df), "stage": stage.analyse(df)})
        if not b.get("refresh") and os.path.exists(cpath) and time.time() - os.path.getmtime(cpath) < 12 * 3600:
            with open(cpath) as f:
                d = json.load(f)
            d["cached"] = True
        else:
            try:
                d = research.research(t, ENGINE.side_limiter(), df)
            except RateLimited as e:
                return self._send(200, {"ticker": t, "error": str(e), "links": research.build_links(t)})
            except Exception as e:  # noqa
                traceback.print_exc()
                return self._send(200, {"ticker": t, "error": f"{type(e).__name__}: {e}", "links": research.build_links(t)})
            with open(cpath, "w") as f:
                json.dump(d, f, default=str)
            ENGINE.log(f"Research {t}: {len(d.get('errors', []))} source warnings")
        d["stage"] = stage.analyse(df) if df is not None else None          # from today's prices, not the cached day's
        return self._send(200, d)

    def _static(self, name):
        path = os.path.normpath(os.path.join(STATIC, name))
        if not path.startswith(STATIC + os.sep) or not os.path.isfile(path):
            return self._send(404, {"error": "not found"})
        with open(path, "rb") as f:
            return self._send(200, f.read(), TYPES.get(os.path.splitext(path)[1], "application/octet-stream"))


def self_check():
    """python3 app.py --check : quick connectivity test (about 5 requests)."""
    from scanner.ratelimit import RateLimiter
    lim = RateLimiter(per_sec=1.0)
    print("1) Stock list (Nasdaq screener)...", flush=True)
    try:
        print(f"   OK - {len(sources.load_universe(lim, log=lambda m: print('   ', m)))} stocks")
    except Exception as e:  # noqa
        print("   FAILED:", e)
    print("2) Yahoo daily prices for SPY, NVDA, ^VIX...", flush=True)
    for name in ("SPY", "NVDA", "^VIX"):
        df = sources.fetch_history(name, lim)
        print(f"   {name}: {'OK - ' + str(len(df)) + ' bars, last ' + str(df.index[-1].date()) if df is not None else 'FAILED'}")
    print("3) Yahoo option expirations for SPY...", flush=True)
    print(f"   {len(sources.fetch_expirations('SPY', lim))} expirations")


def main():
    if "--check" in sys.argv:
        return self_check()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}"
    print(f"\n  DoomTerminal running at {url}\n  (Ctrl+C to quit)\n", flush=True)
    if os.environ.get("NO_BROWSER") != "1":
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        quit_now()


if __name__ == "__main__":
    main()
