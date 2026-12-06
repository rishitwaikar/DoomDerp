"""Backtest tab: simple, generic strategies on Yahoo daily prices. Nothing here is tuned; they are templates to extend.

Prices are the scan's 2-year cache, or a longer download made from the tab (data/bt_prices.pkl, Yahoo, 1 request per stock).
Add a strategy: write a `score(ctx, i)` function that returns one number per stock on rebalance day i (higher = better,
NaN = not eligible) and register it in STRATEGIES.

Caveat shown in the tab: the stock list is today's, so companies that were delisted are missing (survivorship bias)
and results look better than they would have been.
"""
import math
import os
import pickle
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from . import sources
from .ratelimit import RateLimited

DEFAULTS = {"top": 20, "min_price": 5.0, "min_dvol_m": 5.0, "cost_bps": 10.0}


# ---------------------------------------------------------------- scores: one value per stock on day i
def s_high(ctx, i):
    """Within 5% of the 252-session closing high, strongest 6-month return first."""
    if i < 252:
        return None
    c = ctx["c"]
    near = c[i] >= 0.95 * np.nanmax(c[i - 251:i + 1], axis=0)
    return np.where(near, c[i] / c[i - 126] - 1, np.nan)


STRATEGIES = {
    "near_high": {"name": "Near 52-week highs", "score": s_high,
                  "desc": "Each month, hold the N stocks within 5% of their 52-week closing high with the best 6-month return."},
    "sma_trend": {"name": "S&P 500 above its 200-day SMA", "score": None,
                  "desc": "Hold SPY while it closed above its 200-day simple moving average the day before, otherwise cash."},
}


def stats(eq, per_year=252):
    """Summary of a daily equity curve (numpy array starting at 1.0)."""
    r = eq[1:] / eq[:-1] - 1
    years = len(r) / per_year
    dd = eq / np.maximum.accumulate(eq) - 1
    sd = r.std()
    return {"total": round((eq[-1] - 1) * 100, 1), "cagr": round((eq[-1] ** (1 / years) - 1) * 100, 1) if years > 0 and eq[-1] > 0 else None,
            "vol": round(sd * math.sqrt(per_year) * 100, 1), "sharpe": round(r.mean() / sd * math.sqrt(per_year), 2) if sd > 0 else None,
            "maxdd": round(dd.min() * 100, 1), "years": round(years, 2)}


def run(prices, sid, params=None):
    """Run strategy `sid` on {ticker: OHLCV DataFrame}. Returns curves, stats and the holdings at each rebalance."""
    s = STRATEGIES[sid]
    p = dict(DEFAULTS, **{k: float(v) for k, v in (params or {}).items() if k in DEFAULTS and v not in (None, "")})
    spy = prices.get("SPY")
    if spy is None or len(spy) < 300:
        raise ValueError("Not enough price history. Run a scan first, or download a longer history below.")
    idx = spy.index
    bench = spy["Close"].values.astype(float)
    if s["score"] is None:                                   # SPY / cash on the 200-day SMA
        sma = pd.Series(bench).rolling(200).mean().values
        start = 200
        ret = bench[start + 1:] / bench[start:-1] - 1
        inv = bench[start:-1] > sma[start:-1]                # yesterday's close decides today's position
        flips = np.r_[False, inv[1:] != inv[:-1]]
        eq = np.r_[1.0, np.cumprod(1 + np.where(inv, ret, 0.0) - flips * p["cost_bps"] / 1e4)]
        holds = [{"date": idx[start + 1 + k].strftime("%Y-%m-%d"), "tickers": ["SPY"] if inv[k] else ["cash"]}
                 for k in np.nonzero(np.r_[True, flips[1:]])[0]]
    else:
        tick = [t for t, df in prices.items() if t not in sources.BENCHMARKS and not t.startswith("^") and len(df) >= 260]
        c = pd.DataFrame({t: prices[t]["Close"] for t in tick}).reindex(idx).ffill(limit=5)
        dv = (c * pd.DataFrame({t: prices[t]["Volume"] for t in tick}).reindex(idx)).rolling(20).mean().values
        cols, c = list(c.columns), c.values.astype(float)
        ctx = {"c": c}
        month = idx.to_period("M")
        rebal = [i for i in range(len(idx) - 1) if month[i] != month[i + 1]]          # last session of each month
        eq, holds, cur, start = [1.0], [], [], None
        for a, b in zip(rebal, rebal[1:] + [len(idx) - 1]):
            with np.errstate(invalid="ignore", divide="ignore"):
                sc = s["score"](ctx, a)
            if sc is None:
                continue
            start = a if start is None else start
            with np.errstate(invalid="ignore"):
                ok = np.isfinite(sc) & (c[a] >= p["min_price"]) & (dv[a] >= p["min_dvol_m"] * 1e6)
            order = np.argsort(-np.where(ok, sc, -np.inf))[: int(p["top"])]
            pick = [j for j in order if ok[j]]
            turnover = len(set(pick) ^ set(cur)) / max(1, 2 * max(len(pick), len(cur)))
            cur = pick
            v0 = eq[-1] * (1 - turnover * 2 * p["cost_bps"] / 1e4)
            if pick:                                          # equal weight at the rebalance, then left alone until the next one
                rel = c[a + 1:b + 1][:, pick] / c[a][pick]
                rel = np.where(np.isfinite(rel), rel, 1.0)
                eq.extend((v0 * rel.mean(axis=1)).tolist())
            else:
                eq.extend([v0] * (b - a))
            holds.append({"date": idx[a].strftime("%Y-%m-%d"), "tickers": [cols[j] for j in pick]})
        if start is None or len(eq) < 30:
            raise ValueError("Not enough price history for this strategy (it needs more than a year before the first trade). "
                             "Download a longer history below.")
        eq = np.array(eq)
    b_eq = bench[start:] / bench[start]
    n = min(len(eq), len(b_eq))
    eq, b_eq, dates = eq[:n], b_eq[:n], idx[start:start + n]
    k = max(1, n // 500)                                     # thin the curve for the chart
    return {"sid": sid, "name": s["name"], "desc": s["desc"], "params": p,
            "from": dates[0].strftime("%Y-%m-%d"), "to": dates[-1].strftime("%Y-%m-%d"),
            "stats": stats(eq), "bench": stats(b_eq),
            "curve": {"d": [x.strftime("%Y-%m-%d") for x in dates[::k]], "eq": [round(float(x), 4) for x in eq[::k]],
                      "spy": [round(float(x), 4) for x in b_eq[::k]]},
            "holds": holds[-24:][::-1], "universe": 1 if s["score"] is None else len(cols)}


class Backtester:
    """Holds the optional long price history and its download job."""
    def __init__(self, engine, data_dir):
        self.engine, self.path = engine, os.path.join(data_dir, "bt_prices.pkl")
        self.dl = {"running": False, "done": 0, "total": 0, "error": None, "years": None}
        self._px, self._mt = None, None

    def prices(self):
        if os.path.exists(self.path):
            mt = os.path.getmtime(self.path)
            if mt != self._mt:
                with open(self.path, "rb") as f:             # our own cache file, written by _download below
                    self._px, self._mt = pickle.load(f), mt
            return self._px
        return self.engine.prices

    def info(self):
        px = self.prices()
        spy = px.get("SPY") if px else None
        return {"long": os.path.exists(self.path), "tickers": len(px or {}), "download": self.dl,
                "from": str(spy.index[0])[:10] if spy is not None and len(spy) else None,
                "to": str(spy.index[-1])[:10] if spy is not None and len(spy) else None}

    def run(self, sid, params):
        if sid not in STRATEGIES:
            raise ValueError("Unknown strategy.")
        return run(self.prices(), sid, params)

    def download(self, years=10):
        if self.dl["running"]:
            return False
        tick = sources.BENCHMARKS + [r["t"] for r in self.engine.rows() if (r.get("dvol_m") or 0) >= 1]
        if len(tick) < 10:
            self.dl["error"] = "Run a scan first: the download covers the stocks in it that trade $1M or more a day."
            return False
        self.dl = {"running": True, "done": 0, "total": len(tick), "error": None, "years": years}
        threading.Thread(target=self._download, args=(tick, years), daemon=True).start()
        return True

    def _download(self, tick, years):
        lim, out = self.engine.side_limiter(), {}
        try:
            with ThreadPoolExecutor(max_workers=3) as ex:
                for t, df in zip(tick, ex.map(lambda t: sources.fetch_history(t, lim, period=f"{years}y"), tick)):
                    if df is not None and len(df):
                        out[t] = df
                    self.dl["done"] += 1
            tmp = self.path + ".tmp"
            with open(tmp, "wb") as f:
                pickle.dump(out, f, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(tmp, self.path)
            self.engine.log(f"Backtest history: {len(out)} stocks, {years} years")
        except RateLimited as e:
            self.dl["error"] = str(e)
        except Exception as e:  # noqa
            self.dl["error"] = f"{type(e).__name__}: {e}"
        finally:
            self.dl["running"] = False


if __name__ == "__main__":             # python -m scanner.backtest : offline self-check on made-up prices
    idx = pd.bdate_range("2021-01-01", periods=900)
    mk = lambda drift: pd.DataFrame({"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 50 * np.exp(np.arange(900) * drift), "Volume": 1e6}, index=idx)
    px = {"SPY": mk(0.0003), "UP": mk(0.001), "FLAT": mk(0.0), "DOWN": mk(-0.001)}
    for d in px.values():
        d["High"], d["Low"], d["Open"] = d["Close"] * 1.01, d["Close"] * 0.99, d["Close"]
    r = run(px, "near_high", {"top": 3, "cost_bps": 0})
    assert r["holds"][0]["tickers"] == ["UP", "FLAT"] and r["stats"]["cagr"] > r["bench"]["cagr"], r["stats"]          # DOWN is far below its high
    t = run(px, "sma_trend", {})
    assert abs(t["stats"]["total"] - t["bench"]["total"]) < 1.0, (t["stats"], t["bench"])     # a steady uptrend: always invested
    e = stats(np.array([1.0, 1.1, 0.99, 1.2]))
    assert e["maxdd"] == -10.0 and e["total"] == 20.0, e
    print("backtest ok:", r["stats"])
