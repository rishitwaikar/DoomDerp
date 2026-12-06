"""Screening maths: one row of plain price / volume figures per stock, then universe-wide percentile ranks."""
import math

import numpy as np
import pandas as pd

from . import markets
from . import stage as stagemod

RANK_KEYS = ("m1", "m3", "m6", "y1", "mom", "dvol_m")       # each gets a 1-99 rank: r_m1, r_m3, ...


def _r(x, d=2):
    try:
        x = float(x)
        return None if math.isnan(x) or math.isinf(x) else round(x, d)
    except (TypeError, ValueError):
        return None


def _p(x):
    """A price: 2 decimals from 10 up, 6 significant digits below (currency pairs, small coins)."""
    try:
        return _r(x) if abs(float(x)) >= 10 else _r(float(f"{float(x):.6g}"), 12)
    except (TypeError, ValueError):
        return None


def mom_12_1(c):
    """12-1 momentum: the return from 12 months ago to 1 month ago, skipping the latest month (252 and 21 bars; 365 and 30 for crypto)."""
    i, y = len(c) - 1, markets.YEAR
    if i < y or not c[i - y] > 0:
        return None
    return float(c[i - round(y / 12)] / c[i - y] - 1)


def compute_row(df):
    """A dict of metrics for one stock, or None when there is too little history."""
    if df is None or len(df) < 30:
        return None
    h, l, c, v = (df[k].values.astype(float) for k in ("High", "Low", "Close", "Volume"))
    n, px = len(c), c[-1]
    if not px > 0:
        return None
    ret = lambda k: (c[-1] / c[-1 - k] - 1) * 100 if n > k and c[-1 - k] > 0 else None
    Y = markets.YEAR                      # bars in a year: 252, or 365 for a market that trades every day
    W1, M1, M3, M6 = round(Y / 52), round(Y / 12), round(Y / 4), Y // 2
    k20, k252 = min(20, n), min(Y, n)
    prev20 = v[-21:-1] if n > 21 else v[:-1]
    high52, low52 = float(np.max(h[-k252:])), float(np.min(l[-k252:]))
    sma = lambda k: float(np.mean(c[-k:])) if n >= k else None
    mom = mom_12_1(c)
    try:
        st = stagemod.analyse(df)
    except Exception:  # noqa
        st = None
    return {
        "price": _p(px), "chg": _r(ret(1)), "w1": _r(ret(W1), 1), "m1": _r(ret(M1), 1), "m3": _r(ret(M3), 1),
        "m6": _r(ret(M6), 1), "y1": _r(ret(Y), 1), "mom": _r(mom and mom * 100, 1),
        "avg_vol": _r(np.mean(v[-k20:]), 0), "dvol_m": _r(np.mean(c[-k20:] * v[-k20:]) / 1e6),
        "relvol": _r(v[-1] / np.mean(prev20)) if len(prev20) and np.mean(prev20) > 0 else None,
        "high52": _p(high52), "low52": _p(low52), "from_high": _r((1 - px / high52) * 100, 1),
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
    return {"price": _p(p), "chg": _r((p / c[-2] - 1) * 100), "m1": _r((p / c[-1 - round(markets.YEAR / 12)] - 1) * 100, 1),
            "e10": _p(e10[-1]), "e21": _p(e21[-1]), "e50": _p(e50[-1]), "s200": _p(s200),
            "d10": _r((p / e10[-1] - 1) * 100), "d21": _r((p / e21[-1] - 1) * 100), "d50": _r((p / e50[-1] - 1) * 100),
            "d200": _r((p / s200 - 1) * 100) if s200 else None, "stack": stack,
            "from_high": _r((1 - p / np.max(df["High"].values[-markets.YEAR:])) * 100, 1), "asof": str(df.index[-1])[:10]}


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
    L = lambda a: [None if not np.isfinite(x) else float(f"{float(x):.6g}") for x in np.asarray(a, float)[sl]]
    return {"d": [x.strftime("%Y-%m-%d") for x in df.index[sl]], "o": L(df["Open"].values), "h": L(df["High"].values),
            "l": L(df["Low"].values), "c": L(df["Close"].values), "v": [int(x) for x in np.nan_to_num(df["Volume"].values[sl])]}


def volmap(rows, prices, year=None, top=400):
    """Volatility tab: each of the `top` most-traded symbols with its realised volatility (% a year) over the last 20 and 60 bars."""
    year, out = year or markets.YEAR, []
    for r in sorted(rows, key=lambda r: -(r.get("dvol_m") or 0))[:top]:
        df = prices.get(r["t"])
        c = df["Close"].dropna().to_numpy()[-61:] if df is not None else []
        if len(c) < 22:
            continue
        ret = np.diff(np.log(c))
        rv = lambda n: round(float(np.std(ret[-n:], ddof=1) * math.sqrt(year) * 100), 1)
        out.append({"t": r["t"], "name": r.get("name") or "", "sector": r.get("sector") or r.get("industry") or "Other", "rv20": rv(20), "rv60": rv(60) if len(ret) >= 60 else None,
                    "chg": r.get("chg"), "dvol_m": r.get("dvol_m")})
    return out


if __name__ == "__main__":             # python -m scanner.metrics : offline self-check
    _c = pd.DataFrame({"Close": 100 * np.exp(np.cumsum(np.tile([0.01, -0.01], 40)))})
    _v = volmap([{"t": "A", "dvol_m": 5}, {"t": "B", "dvol_m": 9}, {"t": "SHORT", "dvol_m": 1}], {"A": _c, "B": _c * 2, "SHORT": _c.head(5)}, year=252)
    assert [x["t"] for x in _v] == ["B", "A"] and abs(_v[0]["rv20"] - 16.3) < 0.3 and _v[0]["rv20"] == _v[1]["rv20"], _v      # 1% a day is about 16% a year, whatever the price level
    print("metrics ok")
