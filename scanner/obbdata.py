"""Credit and Insiders through OpenBB (optional: Settings > Data source = OpenBB, see scanner/sources.py use_openbb).

  Credit gauges   FRED series through OpenBB's fred provider. Needs a free FRED API key: paste it in Settings > Data source
                  (app.py hands it to OpenBB at start), or keep it in OpenBB's own ~/.openbb_platform/user_settings.json
  Insiders        company insiders' trades (Form 4) through OpenBB's sec provider, one symbol at a time. No key.
                  OpenBB has no feed of Congress members' trades, so that part of the tab stays empty.

Both OpenBB layouts are handled: version 5 (obb.fred.economy.fred_series, obb.sec.insider_trading) and version 4
(obb.economy.fred_series, obb.equity.ownership.insider_trading). Everything is cached in the market's data folder.
"""
import json
import os
import threading
import time

import pandas as pd

from . import credit, filings, insiders, sources

FRED = ("BAA10Y", "BAMLH0A0HYM2", "BAMLC0A0CM", "DFII10", "DGS10")      # the series credit.live_gauges() reads


def fred_series(sid):
    """One FRED series as a pandas Series of floats indexed by date (its whole history)."""
    from openbb import obb
    fn = obb.fred.economy.fred_series if hasattr(obb, "fred") else obb.economy.fred_series
    df = fn(sid, start_date="1980-01-01", provider="fred").to_df()
    if "date" in df.columns:
        df = df.set_index("date")
    col = sid if sid in df.columns else df.select_dtypes("number").columns[0]
    s = pd.to_numeric(df[col], errors="coerce").dropna()
    s.index = pd.to_datetime(s.index)
    return s


def gauges(data_dir, limiter, log=print):
    """The Credit tab's two gauges from FRED, cached 12 hours. Raises when OpenBB or the FRED key is missing."""
    path = os.path.join(data_dir, "credit_gauges.json")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < 12 * 3600:
        with open(path) as f:
            return json.load(f)
    series = {}
    for sid in FRED:
        limiter.acquire()
        series[sid] = fred_series(sid)
    out = credit.live_gauges(series)
    with open(path, "w") as f:
        json.dump(out, f)
    log(f"Credit gauges: {len(series)} FRED series through OpenBB")
    return out


def insider_records(sym, limit=200):
    """One company's insider transactions as a list of dicts (OpenBB's field names)."""
    from openbb import obb
    fn = obb.sec.insider_trading if hasattr(obb, "sec") else obb.equity.ownership.insider_trading
    return json.loads(fn(sym, limit=limit, provider="sec").to_df().reset_index().to_json(orient="records", date_format="iso"))


class Insiders:
    """Insider trades for a list of tickers, fetched in the background (the source is slow) and cached a day per ticker."""
    def __init__(self, data_dir, get_limiter, log=print):
        self.dir, self.get_limiter, self.log = os.path.join(data_dir, "insiders2"), get_limiter, log
        os.makedirs(self.dir, exist_ok=True)                 # "insiders2": the first cache filed every SEC trade under "neither buy nor sell"
        self.left, self.error, self.lock, self.failed = 0, None, threading.Lock(), {}     # failed: {ticker: when}, retried after an hour

    def _path(self, t):
        return os.path.join(self.dir, "".join(ch for ch in t if ch.isalnum() or ch in "-.") + ".json")

    def _cached(self, t, fresh=True):
        p = self._path(t)
        if os.path.exists(p) and (not fresh or time.time() - os.path.getmtime(p) < 24 * 3600):
            with open(p) as f:
                return json.load(f)
        return None

    def _fetch(self, t):
        for attempt in range(3):                     # the filings site drops the odd connection: try again before calling it a failure
            self.get_limiter().acquire()
            try:
                rows = (insiders.from_records(insider_records(t), t) if sources.OPENBB          # OpenBB's SEC route, else edgartools
                        else insiders.from_records(filings.insider_records(t), t, "edgartools"))
                break
            except Exception:  # noqa
                if attempt == 2:
                    raise
                time.sleep(2 + 3 * attempt)
        with open(self._path(t), "w") as f:
            json.dump(rows, f)
        return rows

    def _work(self, tickers):
        try:
            for t in tickers:
                try:
                    self._fetch(t)
                    self.error = None
                except Exception as e:  # noqa: one company without filings must not stop the rest
                    self.error, self.failed[t] = f"{t}: {type(e).__name__}: {str(e)[:160]}", time.time()
                self.left -= 1
        finally:
            self.left = 0
            self.log("Insiders: finished loading through OpenBB" + (f" (last problem: {self.error})" if self.error else ""))

    def get(self, tickers, days=90, ticker=None):
        """The Insiders tab's payload. `tickers`: what the overview covers; `ticker`: one stock, fetched now."""
        if ticker:
            rows = self._cached(ticker)
            err = None
            if rows is None:
                try:
                    rows = self._fetch(ticker)
                except Exception as e:  # noqa
                    rows, err = self._cached(ticker, fresh=False) or [], f"{type(e).__name__}: {str(e)[:200]}"
            return insiders.payload(rows, 400, {"error": err, "loading": 0})
        need = [t for t in tickers if self._cached(t) is None and time.time() - self.failed.get(t, 0) > 3600]
        with self.lock:
            if need and not self.left:
                self.left = len(need)
                threading.Thread(target=self._work, args=(need,), daemon=True).start()
        rows = [r for t in tickers for r in (self._cached(t, fresh=False) or [])]
        return insiders.payload(rows, days, {"error": self.error, "loading": self.left, "covered": len(tickers)})
