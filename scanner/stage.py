"""Stage analysis on DAILY bars.

The classic four-stage cycle (basing, advancing, topping, declining), read from the 150-day simple moving average
(about 30 weeks) and how the 50 / 100 / 150 / 200-day averages are stacked:

  Stage 1 · basing     the 150-day flattens after a decline; price swings around it
  Stage 2 · advancing  50 > 100 > 150 > 200 stacked, price above a 150-day that is not falling
  Stage 3 · topping    the 150-day flattens after an advance; price swings around it
  Stage 4 · declining  50 < 100 < 150 < 200 stacked, price below a 150-day that is not rising
  "2A"                 an advance that started within the last 40 sessions and is no more than 25% above the 150-day

"Rising" / "falling" = the 150-day moved more than 1% over 20 sessions. These thresholds are a plain approximation
of something chartists judge by eye: change them here to taste.
"""
import numpy as np
import pandas as pd

MA, SLOPE, FLAT = 150, 20, 0.01
EARLY_DAYS, MAX_EXT = 40, 25.0
WINDOWS = (50, 100, 150, 200)
MIN_BARS = MA + SLOPE + 1
NAMES = {"1": "Stage 1 · basing", "2A": "Stage 2A · early advance", "2": "Stage 2 · advancing",
         "3": "Stage 3 · topping", "4": "Stage 4 · declining"}
ORDER = {"2A": 0, "1": 1, "2": 2, "3": 3, "4": 4}


def smas(c):
    s = pd.Series(np.asarray(c, float))
    return {k: s.rolling(k).mean().values for k in WINDOWS}


def stages(c, h, l):
    """Stage code (0 = not enough history, else 1-4) for every bar."""
    c, h, l = (np.asarray(x, float) for x in (c, h, l))
    n = len(c)
    out = np.zeros(n, dtype=np.int8)
    if n < MIN_BARS:
        return out
    m = smas(c)
    m50, m100, m150, m200 = m[50], m[100], m[150], m[200]
    with np.errstate(invalid="ignore", divide="ignore"):
        slope = m150 / np.r_[np.full(SLOPE, np.nan), m150[:-SLOPE]] - 1
        prior = np.r_[np.full(SLOPE, np.nan), m150[:-SLOPE]] / np.r_[np.full(130, np.nan), m150[:-130]] - 1
        ok = ~np.isnan(slope)
        above = c > m150
        no200 = np.isnan(m200)                       # under 200 bars: the 150-day's slope decides alone
        two = (m50 > m100) & (m100 > m150) & above & ((((m150 > m200) | no200) & (slope >= -FLAT)) | (slope > FLAT))
        four = (m50 < m100) & (m100 < m150) & ~above & ((((m150 < m200) | no200) & (slope <= FLAT)) | (slope < -FLAT))
        one = (above & (slope < -FLAT)) | (prior < -0.05)          # rally above a falling average, or flat after a decline
        three = (~above & (slope > FLAT)) | (prior > 0.05)         # break below a rising average, or flat after an advance
    out[ok & three] = 3
    out[ok & one] = 1
    out[ok & four] = 4
    out[ok & two] = 2
    for i in np.nonzero(ok & (out == 0))[0]:         # flat with no clear prior trend: did the year's high come before its low?
        lo = max(0, i - 252)
        out[i] = 1 if int(np.argmax(h[lo:i + 1])) < int(np.argmin(l[lo:i + 1])) else 3
    return out


def analyse(df):
    """Today's stage of one stock from its daily OHLCV DataFrame, or None (needs ~8 months of bars)."""
    if df is None or len(df) < MIN_BARS:
        return None
    c, h, l = df["Close"].values.astype(float), df["High"].values.astype(float), df["Low"].values.astype(float)
    st = stages(c, h, l)
    now = int(st[-1])
    if not now:
        return None
    days = 1
    while days < len(st) and st[-1 - days] == now:
        days += 1
    m = smas(c)
    ma = float(m[150][-1])
    ext = (c[-1] / ma - 1) * 100
    label = "2A" if now == 2 and days <= EARLY_DAYS and ext <= MAX_EXT else str(now)
    res = float(np.max(h[-127:-1]))                  # six-month high before today: the top of the base
    r = lambda x, d=1: None if x is None or not np.isfinite(x) else round(float(x), d)
    return {"stage": label, "name": NAMES[label], "ord": ORDER[label], "days": int(days),
            "ma150": r(ma, 2), "ma_slope": r((ma / m[150][-1 - SLOPE] - 1) * 100), "ext": r(ext),
            "resistance": r(res, 2), "to_resistance": r((res / c[-1] - 1) * 100),
            "above": {f"s{k}": (bool(c[-1] > m[k][-1]) if np.isfinite(m[k][-1]) else None) for k in WINDOWS}}


def chart(df, bars=320):
    """Daily candles with the 50 / 100 / 150 / 200-day SMAs, for the stock panel in the Stage Analysis view."""
    c = df["Close"].values.astype(float)
    m = smas(c)
    sl = slice(max(0, len(c) - bars), len(c))
    L = lambda a: [None if not np.isfinite(x) else float(f"{float(x):.6g}") for x in np.asarray(a, float)[sl]]
    out = {"d": [x.strftime("%Y-%m-%d") for x in df.index[sl]], "o": L(df["Open"].values), "h": L(df["High"].values),
           "l": L(df["Low"].values), "c": L(c), "v": [int(x) for x in np.nan_to_num(df["Volume"].values[sl])],
           "ma": [[f"s{k}", f"{k}-day SMA"] for k in WINDOWS]}
    out.update({f"s{k}": L(m[k]) for k in WINDOWS})
    return out


if __name__ == "__main__":             # python -m scanner.stage : offline self-check
    up = np.linspace(20, 60, 400)
    assert stages(up, up * 1.01, up * 0.99)[-1] == 2
    dn = np.linspace(60, 20, 400)
    assert stages(dn, dn * 1.01, dn * 0.99)[-1] == 4
    base = np.r_[np.linspace(60, 20, 300), 20 + np.sin(np.arange(200) / 6)]
    assert stages(base, base * 1.01, base * 0.99)[-1] == 1
    top = np.r_[np.linspace(20, 60, 300), 60 + np.sin(np.arange(200) / 6)]
    assert stages(top, top * 1.01, top * 0.99)[-1] == 3
    idx = pd.bdate_range("2024-01-01", periods=400)
    a = analyse(pd.DataFrame({"Open": up, "High": up * 1.01, "Low": up * 0.99, "Close": up, "Volume": 1e6}, index=idx))
    assert a["stage"] == "2" and a["above"]["s200"] and a["days"] > EARLY_DAYS, a
    print("stage ok:", a["name"])
