#!/usr/bin/env python3
"""DoomDerp Stock Screener - local web app.

    python3 app.py            # opens http://127.0.0.1:8765 in your browser
    python3 app.py --check    # quick connectivity test (about 5 requests)

Only listens on 127.0.0.1 (your computer), never on your network. SCANNER_MOCK=1 runs on made-up data with no network.
"""
import json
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
# First run (no real prices yet, and "Load the real market" was never pressed): open on demo data so every tab works at once.
GO_LIVE = os.path.join(HERE, "data", ".real")
AUTO_DEMO = ("SCANNER_MOCK" not in os.environ and "--check" not in sys.argv and not os.path.exists(GO_LIVE)
             and not any(os.path.exists(os.path.join(HERE, "data", f)) for f in ("prices.pkl", "prices.pkl.import")))
if AUTO_DEMO:
    os.environ["SCANNER_MOCK"] = "1"              # read by scanner/sources.py when it is imported below

from scanner import assistant, credit, events, metrics, portfolio, research, sources, stage  # noqa: E402
from scanner import engine as eng  # noqa: E402
from scanner import insiders as insidersmod  # noqa: E402
from scanner import options as optmod  # noqa: E402
from scanner import telegram as tgmod  # noqa: E402
from scanner.backtest import DEFAULTS as BT_DEFAULTS, STRATEGIES as BT_STRATEGIES, Backtester  # noqa: E402
from scanner.ratelimit import PROFILES, RateLimited  # noqa: E402
from scanner.vault import Vault, slug  # noqa: E402

PORT = int(os.environ.get("PORT", "8765"))
STATIC = os.path.join(HERE, "static")
ENGINE = eng.Engine()
if not ENGINE.results:                               # prices on disk but no results: compute them, no full download; demo: make the demo market
    ENGINE.start("cached") if ENGINE.prices else sources.MOCK and ENGINE.start("full")
BACKTEST = Backtester(ENGINE, eng.DATA)
VAULT = Vault(os.path.join(HERE, "vault"))           # Notes tab: a folder of Markdown notes
P_PORTFOLIO = os.path.join(eng.DATA, "portfolio.json")
TABS = ("notes", "calendar", "insiders", "backtest", "credit", "options", "portfolio")     # tabs Settings can hide
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".svg": "image/svg+xml", ".ico": "image/x-icon"}
TICKER = re.compile(r"[^A-Z0-9.\-^]")


def ticker(x):
    return TICKER.sub("", str(x or "").upper()).replace(".", "-")[:12]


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
        return portfolio.analyse(items, closes(["SPY"] + [p["und"] for p in items]))

    @staticmethod
    def events(days=4):
        return events.calendar(date.today(), date.today() + timedelta(days=days), {})["events"]


TG = tgmod.Telegram(Host, eng.load_settings, eng.save_settings)


def public_settings():
    """Settings for the browser: secrets are reduced to "is one saved" and its last 4 characters."""
    s = eng.load_settings()
    s["profiles"] = {k: {"rate": v[0], "threads": v[1], "hourly_cap": v[2]} for k, v in PROFILES.items()}
    s["mock"], s["auto_demo"] = sources.MOCK, AUTO_DEMO
    s["telegram"] = TG.info()
    s["tg_blocks"] = {k: v[0] for k, v in tgmod.BLOCKS.items()}
    s["ai_providers"] = {k: v[0] for k, v in assistant.PROVIDERS.items()}
    for k in eng.SECRETS:
        v = s.pop(k, "") or ""
        s[k + "_set"], s[k + "_hint"] = bool(v), ("…" + v[-4:]) if len(v) > 8 else ""
    return s


class Handler(BaseHTTPRequestHandler):
    server_version = "StockScreener/1.0"

    def log_message(self, fmt, *args):  # quiet
        pass

    def _send(self, code, body, ctype="application/json"):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body, separators=(",", ":"), default=str).encode()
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
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            d = json.loads(self.rfile.read(n))
            return d if isinstance(d, dict) else {}
        except json.JSONDecodeError:
            return {}

    def _local_only(self):
        """Refuse requests another website makes from your browser, and DNS-rebinding tricks (a foreign Host header)."""
        ok = (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
        origin = self.headers.get("Origin")
        if self.headers.get("Host") not in ok or (origin and origin not in tuple("http://" + h for h in ok)):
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
                n = VAULT.read(int(q.get("id", -1)))
                return self._send(200 if n else 404, n or {"error": "no such note"})
            if u.path == "/api/backtest/info":
                return self._send(200, dict(BACKTEST.info(), defaults=BT_DEFAULTS,
                                            strategies=[{"id": k, "name": v["name"], "desc": v["desc"]} for k, v in BT_STRATEGIES.items()]))
            if u.path == "/api/insiders":                     # example data only (scanner/insiders.py)
                t = ticker(q.get("t")) if q.get("t") else None
                try:
                    days = max(7, min(400, int(q.get("days") or 90)))
                except ValueError:
                    days = 90
                d = insidersmod.demo(ENGINE.rows(), 400 if t else days, t)
                if t:
                    row = next((x for x in ENGINE.rows() if x.get("t") == t), None)
                    d.update(ticker=t, row={k: row.get(k) for k in ("t", "name", "sector", "industry", "price", "chg", "mcap_b")} if row else None)
                return self._send(200, d)
            if u.path == "/api/credit":                       # gauges: example data; ticker lookup: Yahoo statements
                if q.get("t"):
                    return self._send(200, credit.lookup(ticker(q["t"]), ENGINE.side_limiter(), None, ENGINE.log))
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
        try:
            if u.path == "/api/scan":
                return self._send(200, {"started": ENGINE.start(b["mode"] if b.get("mode") in ("full", "quick") else "update")})
            if u.path == "/api/go_live":                       # the demo bar's "Load the real market": restart on real data
                if not AUTO_DEMO:
                    return self._send(200, {"error": "Demo mode was switched on with SCANNER_MOCK=1: start the app without it."})
                os.makedirs(os.path.dirname(GO_LIVE), exist_ok=True)
                open(GO_LIVE, "w").close()
                env = {k: v for k, v in os.environ.items() if k != "SCANNER_MOCK"}
                env["NO_BROWSER"] = "1"                        # the page is already open
                threading.Timer(0.5, lambda: os.execve(sys.executable, [sys.executable, os.path.abspath(__file__)] + sys.argv[1:], env)).start()
                return self._send(200, {"ok": True})
            if u.path == "/api/stop":
                ENGINE.stop()
                return self._send(200, {"ok": True})
            if u.path == "/api/settings":
                s = eng.load_settings()
                if b.get("profile") in PROFILES:
                    s["profile"] = b["profile"]
                for k in ("min_price", "min_mcap_m", "enrich_top"):
                    if b.get(k) not in (None, ""):
                        s[k] = max(0.0, float(b[k]))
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
                    return self._send(200, assistant.ask(b.get("q"), VAULT, s, tgmod.b_market(Host) if b.get("market") else "",
                                                         [(h.get("role"), h.get("text")) for h in (b.get("history") or []) if isinstance(h, dict)]))
                except (ValueError, RuntimeError) as e:
                    return self._send(200, {"error": str(e)})
                except Exception as e:  # noqa: network down, timeout
                    return self._send(200, {"error": f"Could not reach the AI provider ({type(e).__name__})."})
            if u.path == "/api/backtest/run":
                try:
                    return self._send(200, BACKTEST.run(str(b.get("sid")), b.get("params") or {}))
                except ValueError as e:
                    return self._send(200, {"error": str(e)})
            if u.path == "/api/backtest/download":
                ok = BACKTEST.download(max(3, min(25, int(b.get("years") or 10))))
                return self._send(200, dict(BACKTEST.info(), started=ok))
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
            if b.get("fetch_earnings", True):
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
    print(f"\n  DoomDerp Stock Screener running at {url}\n  (Ctrl+C to quit)\n", flush=True)
    if os.environ.get("NO_BROWSER") != "1":
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nBye.", flush=True)
        # quit now: Python would otherwise wait for every background job to finish first.
        # The scan's files are written to a .tmp copy and swapped in, so quitting can't corrupt them.
        os._exit(0)


if __name__ == "__main__":
    main()
