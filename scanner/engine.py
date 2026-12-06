"""Scan pipeline: stock list -> Yahoo prices (cached, incremental) -> metrics -> fundamentals for the top names."""
import json
import os
import pickle
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta

import pandas as pd

from . import breadth, markets, metrics, sources
from . import telegram as tgmod
from .ratelimit import PROFILES, RateLimited, RateLimiter

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
SUB = () if markets.CUR_ID == "us" else (markets.CUR_ID,)                  # each market keeps its own files: data/, data/crypto/, ...
REAL_DATA = os.path.join(ROOT, *SUB)
DATA = os.path.join(ROOT, "demo", *SUB) if sources.MOCK else REAL_DATA     # demo files never mix with real ones
os.makedirs(DATA, exist_ok=True)
P_PRICES = os.path.join(DATA, "prices.pkl")
P_UNIVERSE = os.path.join(DATA, "universe.json")
P_RESULTS = os.path.join(DATA, "results.json")
P_ENRICH = os.path.join(DATA, "enrich.json")
P_SETTINGS = os.path.join(ROOT, "settings.json")       # one settings file for every market
VALUE_KEYS = ("pe", "fpe", "pb", "ev_ebitda", "div_yield", "de", "margin", "fcf_yield")          # the Value tab (scanner/value.py)
FUND_KEYS = ("eps_growth_q", "rev_growth_q", "float_m", "short_pct", "inst_pct", "roe", "next_earnings") + VALUE_KEYS
VIX = markets.CUR.get("vix")        # the volatility index on the Market tab; None for markets without one
STOCKS = bool(markets.CUR.get("stocks"))
QUICK_N = 200          # stocks in a Quick scan

DEFAULT_SETTINGS = {
    "market": "us",                # the Markets menu (scanner/markets.py)
    "profile": "balanced",
    "data_source": "yahoo",        # Settings > Price source: yahoo | openbb (optional package; scanner/sources.py use_openbb)
    "openbb_provider": "yfinance",
    "tv_autostart": False,         # Settings > Television: start its server together with this app
    "edgar_identity": "",          # "Your Name you@example.com": the SEC asks every automated reader for it (scanner/filings.py). Stays in data/settings.json
    "fred_api_key": "",            # your free FRED key for the Credit gauges (used through OpenBB); never sent back to the browser
    "min_price": 3.0,
    "min_mcap_m": 50.0,
    "enrich_top": 80,              # fundamentals for the best N names after each scan
    "tabs_off": ["insiders", "credit"],     # Settings > Tabs: hidden tabs (these two only show example data)
    "telegram": {},                # Settings > Telegram: {"token", "chat_id"}; never sent back to the browser
    "tg_schedules": tgmod.EXAMPLE_SCHEDULES,     # Settings > Telegram: [{"id", "name", "time" "HH:MM", "days", "blocks", "text", "on"}]; examples until you save your own
    "tg_commands": tgmod.EXAMPLE_COMMANDS,       # Settings > Telegram: [{"name", "blocks", "text"}]
    "tg_timezone": "America/New_York",
    "ai_provider": "anthropic",    # Settings > AI assistant: anthropic | openai | gemini (scanner/assistant.py)
    "ai_api_key": "",              # your own key for that provider; never sent back to the browser
    "ai_model": "claude-sonnet-5-5",
    "ai_base_url": "",             # openai only: another OpenAI-compatible service, e.g. https://openrouter.ai/api/v1
}
SECRETS = ("ai_api_key", "fred_api_key")


def _load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, separators=(",", ":"), default=str)
    os.replace(tmp, path)


def load_settings():
    s = json.loads(json.dumps(DEFAULT_SETTINGS))
    s.update({k: v for k, v in _load_json(P_SETTINGS, {}).items() if k in DEFAULT_SETTINGS})
    return s


def save_settings(s):
    _save_json(P_SETTINGS, s)
    try:
        os.chmod(P_SETTINGS, 0o600)     # holds your keys and bot token
    except OSError:
        pass


class Engine:
    def __init__(self):
        self.lock = threading.Lock()
        self.prices = {}
        if os.path.exists(P_PRICES + ".import"):     # a price cache from elsewhere ({ticker: daily OHLCV DataFrame}): dropped in, used from the next start
            os.replace(P_PRICES + ".import", P_PRICES)
            if os.path.exists(P_RESULTS):
                os.remove(P_RESULTS)                 # results of the old prices: app.py recomputes them at start
        if os.path.exists(P_PRICES):
            try:
                with open(P_PRICES, "rb") as f:       # our own cache file, written by _save_prices below
                    self.prices = pickle.load(f)
            except Exception:
                self.prices = {}
        self.results = _load_json(P_RESULTS, None)
        self.enrich = _load_json(P_ENRICH, {"info": {}})
        self.status = {"running": False, "phase": "idle", "done": 0, "total": 0, "eta": None,
                       "log": [], "requests": 0, "req_hour": 0, "paused": 0, "error": None}
        self.limiter = None

    def log(self, msg):
        line = f"{datetime.now().strftime('%H:%M:%S')}  {msg}"
        with self.lock:                           # shown in Settings > Log; the terminal stays quiet
            self.status["log"] = (self.status["log"] + [line])[-60:]

    def get_status(self):
        with self.lock:
            st = dict(self.status)
        if self.limiter:
            st.update(requests=self.limiter.total, req_hour=self.limiter.requests_last_hour(),
                      paused=round(self.limiter.paused_for()), rate=round(self.limiter.rate, 2))
        st["cached"] = len(self.prices)
        return st

    def rows(self):
        return (self.results or {}).get("rows", [])

    def new_limiter(self, profile):
        rate, workers, cap = PROFILES.get(profile, PROFILES["balanced"])
        if sources.MOCK:
            rate, cap = 400, None
        lim = RateLimiter(per_sec=rate, hourly_cap=cap)
        old = self.limiter
        if old is not None:
            # carry over the last hour of requests and any active cool-down, so back-to-back scans can't exceed the hourly cap
            lim._history = old._history
            lim._pause_until = old._pause_until
            lim.strikes = max(0, old.strikes - 1)
            if old.strikes:
                lim.rate = min(lim.rate, old.rate)
            lim.total = old.total
        lim.on_event = self.log
        return lim, workers

    def side_limiter(self):
        """Limiter for on-demand calls (research, calendar, options). Shares the same request budget as scans."""
        if self.limiter is None or (self.limiter.cancelled and not self.status["running"]):
            self.limiter, _ = self.new_limiter(load_settings().get("profile", "balanced"))
            self.limiter.cancelled = False
        return self.limiter

    def start(self, mode="update"):
        if self.status["running"]:
            return False
        threading.Thread(target=self._run, args=(mode,), daemon=True).start()
        return True

    def stop(self):
        if self.limiter:
            self.limiter.cancelled = True
        self.log("Stop requested - finishing in-flight requests and saving what we have...")

    def _set(self, **kw):
        with self.lock:
            self.status.update(kw)

    # ---------------------------------------------------------------- #
    def _run(self, mode):
        st = load_settings()
        self._set(running=True, phase="universe", done=0, total=0, eta=None, error=None, log=[], mode=mode)
        self.limiter, workers = self.new_limiter(st["profile"])
        self.log(f"Scan started ({mode}) - profile '{st['profile']}': {self.limiter.rate} req/s, {workers} threads, cap {self.limiter.hourly_cap}/h")
        try:
            universe = self._universe(st, force=(mode == "full"))
            if mode == "quick":                      # a short scan for trying things out: the largest companies only
                universe = sorted(universe, key=lambda u: -(u.get("mcap") or 0))[:QUICK_N]
            umap = {u["ticker"]: u for u in universe}
            skip = markets.index_only()
            tickers = [u["ticker"] for u in universe if u["ticker"] not in skip]
            # "cached": only the indexes and the VIX are fetched; every stock is recomputed from the price cache
            self._download(sources.BENCHMARKS + [VIX] * bool(VIX) + ([] if mode == "cached" else tickers), workers)
            if self.prices.get(sources.BENCHMARKS[0]) is None:
                raise RuntimeError(f"Couldn't download {sources.BENCHMARKS[0]} from {markets.public()['source']}. Check your internet connection"
                                   + (", the OpenBB provider name and its API key." if sources.OPENBB else "."))
            self._publish(tickers, umap, st, workers, mode)
            self.log(f"Done. {self.limiter.total} requests used.")
            self._set(phase="done")
        except RateLimited as e:
            msg = "Stopped. Downloaded prices are kept; the next run continues from the cache." if str(e) == "cancelled" else str(e)
            self._set(phase="stopped", error=msg)
            self.log(msg)
            self._save_prices()
        except Exception as e:  # noqa
            traceback.print_exc()
            self._set(phase="error", error=f"{type(e).__name__}: {e}")
            self.log(f"Error: {e}")
        finally:
            self._set(running=False, eta=None)

    def _publish(self, tickers, umap, st, workers, mode):
        self._set(phase="metrics")
        rows = []
        stale_cut = pd.Timestamp.today().normalize() - pd.Timedelta(days=10)
        for t in tickers:
            df = self.prices.get(t)
            if df is None or df.index[-1] < stale_cut:
                continue
            try:
                r = metrics.compute_row(df)
            except Exception as e:  # noqa
                self.log(f"metrics failed for {t}: {e}")
                continue
            if not r:
                continue
            u = umap.get(t, {})
            r.update({"t": t, "name": u.get("name", ""), "sector": u.get("sector", "Unknown"), "industry": u.get("industry", "Unknown"),
                      "mcap_b": round((u.get("mcap") or 0) / 1e9, 2) or None})
            rows.append(r)
        metrics.rank_universe(rows)
        self.log(f"Computed metrics for {len(rows)} stocks")
        self._enrich(rows, st, workers)
        market = metrics.market_summary({b: self.prices.get(b) for b in sources.BENCHMARKS}, rows)
        market["vix"] = metrics.vix_summary(self.prices.get(VIX))
        market["breadth_hist"] = breadth.compute(self.prices, [r["t"] for r in rows])
        self.results = {"rows": rows, "market": market, "generated": datetime.now().isoformat(timespec="seconds"),
                        "mode": mode, "requests": self.limiter.total}
        _save_json(P_RESULTS, self.results)

    def _universe(self, st, force=False):
        cached = _load_json(P_UNIVERSE, None)
        fresh = cached and (time.time() - cached.get("ts", 0) < 7 * 86400)
        if cached and fresh and not force and cached.get("mock") == sources.MOCK:
            self.log(f"Stock list: {len(cached['rows'])} stocks (cached)")
            return cached["rows"]
        if markets.CUR_ID == "us":
            rows = sources.load_universe(self.limiter, st["min_price"], st["min_mcap_m"], log=self.log)
        else:
            rows = markets.universe(self.limiter, st, self.log)
        _save_json(P_UNIVERSE, {"ts": time.time(), "rows": rows, "mock": sources.MOCK})
        return rows

    def _download(self, tickers, workers):
        today = pd.Timestamp.today().normalize()
        todo = list(dict.fromkeys(tickers))
        self._set(phase="prices", total=len(todo), done=0)
        self.log(f"Downloading prices for {len(todo)} tickers (only the missing days where cached)")
        t0, done = time.time(), 0

        def job(t):
            old = self.prices.get(t)
            if old is not None and len(old) >= 200 and (today - old.index[-1]).days <= 20:
                start = (old.index[-1] - timedelta(days=7)).strftime("%Y-%m-%d")
                new = sources.fetch_history(t, self.limiter, start=start)
                if new is None or new.empty:
                    return t, old
                overlap = old.index.intersection(new.index)
                if len(overlap):
                    a, b = old.loc[overlap[0], "Close"], new.loc[overlap[0], "Close"]
                    if a and abs(b / a - 1) > 0.02:          # split / dividend re-adjustment: take the whole history again
                        return t, sources.fetch_history(t, self.limiter, period="2y")
                merged = pd.concat([old[old.index < new.index[0]], new])
                return t, merged[~merged.index.duplicated(keep="last")].iloc[-560:]
            return t, sources.fetch_history(t, self.limiter, period="2y")

        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(job, t) for t in todo]
            try:
                for f in as_completed(futs):
                    try:
                        t, df = f.result()
                        if df is not None and not df.empty:
                            self.prices[t] = df
                    except RateLimited:
                        raise
                    except Exception:  # noqa: one bad ticker must not stop the scan
                        pass
                    done += 1
                    if done % 25 == 0 or done == len(todo):
                        self._set(done=done, eta=round((time.time() - t0) / done * (len(todo) - done)) or None)
                    if done % 500 == 0:
                        self._save_prices()
            except RateLimited:
                for f in futs:
                    f.cancel()
                raise
        self._save_prices()

    def _save_prices(self):
        tmp = P_PRICES + ".tmp"
        with open(tmp, "wb") as f:
            pickle.dump(self.prices, f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, P_PRICES)

    # ---------------------------------------------------------------- fundamentals (Yahoo, cached 3 days)
    def load_fundamentals(self, tickers, limit=150):
        """1 request per stock not cached in the last 3 days; merged into the cache and the current results."""
        if not STOCKS:
            return {}, 0
        now = time.time()
        info_c = self.enrich.setdefault("info", {})
        # "pe" missing: cached before the Value tab's ratios were collected, so fetch it again
        need = [t for t in dict.fromkeys(tickers) if t not in info_c or now - info_c[t]["ts"] > 3 * 86400 or "pe" not in info_c[t]["v"]][:limit]
        lim = self.side_limiter()
        for t in need:
            v = sources.fetch_info(t, lim)
            if v is not None:
                info_c[t] = {"ts": now, "v": v}
        if need:
            _save_json(P_ENRICH, self.enrich)
        out = {t: {k: info_c[t]["v"].get(k) for k in FUND_KEYS} for t in tickers if t in info_c}
        for r in self.rows():
            if r["t"] in out:
                r["fund"] = out[r["t"]]
        return out, len(need)

    def _enrich(self, rows, st, workers):
        if not STOCKS:
            return
        now = time.time()
        info_c = self.enrich.setdefault("info", {})
        liquid = [r for r in rows if (r.get("dvol_m") or 0) >= 1]
        best = sorted(liquid, key=lambda r: -((r.get("r_m3") or 0) + (r.get("r_m6") or 0)))[: int(st["enrich_top"])]
        need = [r["t"] for r in best if r["t"] not in info_c or now - info_c[r["t"]]["ts"] > 3 * 86400]
        if need:
            self._set(phase="enrich", total=len(need), done=0)
            self.log(f"Fundamentals for {len(need)} stocks")
            with ThreadPoolExecutor(max_workers=max(1, workers - 1)) as ex:
                futs = {ex.submit(sources.fetch_info, t, self.limiter): t for t in need}
                for i, f in enumerate(as_completed(futs), 1):
                    try:
                        val = f.result()
                        if val is not None:
                            info_c[futs[f]] = {"ts": now, "v": val}
                    except RateLimited:
                        raise
                    except Exception:  # noqa
                        pass
                    self._set(done=i)
            _save_json(P_ENRICH, self.enrich)
        for r in rows:
            fi = info_c.get(r["t"])
            if fi:
                v = fi["v"]
                r["fund"] = {k: v.get(k) for k in FUND_KEYS}
                if r.get("industry") in (None, "", "Unknown") and v.get("industry"):
                    r["industry"], r["sector"] = v.get("industry"), v.get("sector") or r.get("sector")

    def history(self, t, min_bars=30):
        """Cached daily bars for a ticker, downloading 2 years (1 request) if it is not in the last scan."""
        if not t:
            return None
        df = self.prices.get(t)
        if df is None or len(df) < min_bars:
            df = sources.fetch_history(t, self.side_limiter(), period="2y")
            if df is not None and len(df) >= min_bars:
                self.prices[t] = df              # kept in memory; saved with the next scan
        return df if df is not None and len(df) >= min_bars else None
