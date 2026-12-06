"""Screening maths: one row of plain price / volume figures per stock, then universe-wide percentile ranks."""
import math

import numpy as np
import pandas as pd

from . import stage as stagemod

RANK_KEYS = ("m1", "m3", "m6", "y1", "mom", "dvol_m")       # each gets a 1-99 rank: r_m1, r_m3, ...


def _r(x, d=2):
    try:
        x = float(x)
        return None if math.isnan(x) or math.isinf(x) else round(x, d)
    except (TypeError, ValueError):
        return None


def mom_12_1(c):
    """12-1 momentum: the return from 12 months ago (252 bars) to 1 month ago (21 bars), skipping the latest month."""
    i = len(c) - 1
    if i < 252 or not c[i - 252] > 0:
        return None
    return float(c[i - 21] / c[i - 252] - 1)


def compute_row(df):
    """A dict of metrics for one stock, or None when there is too little history."""
    if df is None or len(df) < 30:
        return None
    h, l, c, v = (df[k].values.astype(float) for k in ("High", "Low", "Close", "Volume"))
    n, px = len(c), c[-1]
    if not px > 0:
        return None
    ret = lambda k: (c[-1] / c[-1 - k] - 1) * 100 if n > k and c[-1 - k] > 0 else None
    k20, k252 = min(20, n), min(252, n)
    prev20 = v[-21:-1] if n > 21 else v[:-1]
    high52, low52 = float(np.max(h[-k252:])), float(np.min(l[-k252:]))
    sma = lambda k: float(np.mean(c[-k:])) if n >= k else None
    mom = mom_12_1(c)
    try:
        st = stagemod.analyse(df)
    except Exception:  # noqa
        st = None
    return {
        "price": _r(px), "chg": _r(ret(1)), "w1": _r(ret(5), 1), "m1": _r(ret(21), 1), "m3": _r(ret(63), 1),
        "m6": _r(ret(126), 1), "y1": _r(ret(252), 1), "mom": _r(mom and mom * 100, 1),
        "avg_vol": _r(np.mean(v[-k20:]), 0), "dvol_m": _r(np.mean(c[-k20:] * v[-k20:]) / 1e6),
        "relvol": _r(v[-1] / np.mean(prev20)) if len(prev20) and np.mean(prev20) > 0 else None,
        "high52": _r(high52), "low52": _r(low52), "from_high": _r((1 - px / high52) * 100, 1),
        "above_low": _r((px / low52 - 1) * 100, 1) if low52 > 0 else None,
        "nh52": bool(h[-1] >= high52 * 0.999), "nl52": bool(l[-1] <= low52 * 1.001),
        # only used for the Market tab's breadth figures
        "a20": None if sma(20) is None else bool(px > sma(20)), "a50": None if sma(50) is None else bool(px > sma(50)),
        "a200": None if sma(200) is None else bool(px > sma(200)),
        "st": st, "bars": n, "last": df.index[-1].strftime("%Y-%m-%d"),
    }


def rank_universe(rows):
    """Add 1-99 percentile ranks (r_<key>) against every stock in the scan."""
    for key in RANK_KEYS:
        vals = pd.Series([r.get(key) if r.get(key) is not None else np.nan for r in rows], dtype=float).rank(pct=True).values
        for r, p in zip(rows, vals):
            r["r_" + key] = None if np.isnan(p) else int(round(p * 98 + 1))
    return rows


def index_summary(df):
    """Trend state of one index ETF against its 10 / 21 / 50 / 200-day SMAs."""
    if df is None or len(df) < 60:
        return None
    c = df["Close"].values.astype(float)
    ma = lambda k: pd.Series(c).rolling(k, min_periods=1).mean().values
    e10, e21, e50 = ma(10), ma(21), ma(50)
    s200 = float(np.mean(c[-200:])) if len(c) >= 200 else None
    p = c[-1]
    stack = "bull" if p > e10[-1] > e21[-1] > e50[-1] else "bear" if p < e10[-1] < e21[-1] < e50[-1] else "mixed"
    return {"price": _r(p), "chg": _r((p / c[-2] - 1) * 100), "m1": _r((p / c[-22] - 1) * 100, 1),
            "e10": _r(e10[-1]), "e21": _r(e21[-1]), "e50": _r(e50[-1]), "s200": _r(s200),
            "d10": _r((p / e10[-1] - 1) * 100), "d21": _r((p / e21[-1] - 1) * 100), "d50": _r((p / e50[-1] - 1) * 100),
            "d200": _r((p / s200 - 1) * 100) if s200 else None, "stack": stack,
            "from_high": _r((1 - p / np.max(df["High"].values[-252:])) * 100, 1), "asof": str(df.index[-1])[:10]}


def vix_summary(df):
    """The VIX today against its own last year."""
    if df is None or len(df) < 30:
        return None
    c = df["Close"].dropna().values.astype(float)[-252:]
    v = c[-1]
    return {"last": _r(v), "prev": _r(c[-2]), "chg": _r(v - c[-2]), "pctile": _r((c < v).mean() * 100, 0),
            "sma20": _r(np.mean(c[-20:])), "hi": _r(c.max()), "lo": _r(c.min()),
            "band": "stressed" if v >= 30 else "elevated" if v >= 20 else "calm",
            "d": [x.strftime("%Y-%m-%d") for x in df.index[-len(c):]], "c": [_r(x) for x in c], "asof": str(df.index[-1])[:10]}


def market_summary(bench, rows):
    out = {"indexes": {s: x for s, x in ((s, index_summary(df)) for s, df in bench.items()) if x}}
    share = lambda k: _r(100 * sum(1 for r in rows if r.get(k)) / max(1, sum(1 for r in rows if r.get(k) is not None)), 1)
    out["breadth"] = {"count": len(rows), "pct20": share("a20"), "pct50": share("a50"), "pct200": share("a200")}
    return out


def chart_payload(df, bars=320):
    """Daily candles and volume. No overlays: the Stage Analysis view has its own chart (stage.chart)."""
    sl = slice(max(0, len(df) - bars), len(df))
    L = lambda a: [None if not np.isfinite(x) else round(float(x), 4) for x in np.asarray(a, float)[sl]]
    return {"d": [x.strftime("%Y-%m-%d") for x in df.index[sl]], "o": L(df["Open"].values), "h": L(df["High"].values),
            "l": L(df["Low"].values), "c": L(df["Close"].values), "v": [int(x) for x in np.nan_to_num(df["Volume"].values[sl])]}
