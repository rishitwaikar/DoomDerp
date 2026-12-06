"""Options tab: one ticker's option chain from Yahoo, shaped for the position designer (static/options.js).

Implied volatility is worked out here from bid/ask mid prices (Black's formula on the forward that put-call
parity gives for each expiration), so it needs no Greeks feed and already accounts for dividends.
Yahoo's option quotes are delayed about 15 minutes, and stale outside market hours.
"""
import math
import threading
import time
from datetime import date

from . import sources

RATE = 0.04            # risk-free rate for the delta / IV maths
_CACHE, _LOCK = {}, threading.Lock()


def _N(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


# ---------------------------------------------------------------- option maths
def black(cp, f, k, t, v, df):
    """Call (cp=1) or put (cp=-1) price from the forward f."""
    if v <= 0 or t <= 0:
        return df * max(cp * (f - k), 0.0)
    sd = v * math.sqrt(t)
    d1 = (math.log(f / k) + sd * sd / 2) / sd
    return df * cp * (f * _N(cp * d1) - k * _N(cp * (d1 - sd)))


def black_iv(cp, price, f, k, t, df):
    if price is None or price <= df * max(cp * (f - k), 0.0) + 1e-4 or price >= df * (f if cp > 0 else k):
        return None
    lo, hi = 0.005, 6.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if black(cp, f, k, t, mid, df) > price:
            hi = mid
        else:
            lo = mid
    v = (lo + hi) / 2
    return v if 0.006 < v < 5.9 else None


def _interp(x, pts):
    """Straight-line value at x through sorted (x, y) points; None outside them."""
    pts = sorted(p for p in pts if p[1] is not None)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= x <= x1:
            return y0 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return None


# ---------------------------------------------------------------- Yahoo chain -> designer rows
def pick_exps(exps, want=()):
    """Which expirations to read (1 request each): the next four, anything asked for, and the ones nearest 1 to 12 months."""
    today = date.today()
    live = [{"exp": e, "dte": (date.fromisoformat(e) - today).days} for e in exps]
    live = [e for e in live if e["dte"] >= 2]
    chosen = live[:4] + [e for e in live[4:] if e["exp"] in want]
    for target in (30, 45, 60, 90, 120, 180, 270, 365):
        c = min(live, key=lambda e: abs(e["dte"] - target), default=None)
        if c and c not in chosen and abs(c["dte"] - target) <= target * 0.35:
            chosen.append(c)
    return sorted(chosen, key=lambda e: e["dte"])[:12]


def pick_strikes(ks, spot, dte, iv, n=31):
    w = min(0.7, max(0.06, 2.2 * (iv or 0.4) * math.sqrt(max(dte, 5) / 365)))
    band = [k for k in ks if spot * (1 - w) <= k[0] <= spot * (1 + w)]
    if len(band) < 5:
        band = sorted(ks, key=lambda k: abs(k[0] - spot))[:9]
    band.sort(key=lambda k: k[0])
    if len(band) > n:                                # keep every strike next to the money, then round-number strikes further out
        core = sorted(band, key=lambda k: abs(k[0] - spot))[:11]
        step = min(b[0] - a[0] for a, b in zip(band, band[1:]))
        for mult in (2, 4, 5, 10, 20, 40, 50, 100, 200):
            wide = [k for k in band if abs(k[0] / (step * mult) - round(k[0] / (step * mult))) < 1e-6]
            if len(wide) <= n - 11:
                break
        band = sorted({k[0]: k for k in core + wide}.values(), key=lambda k: k[0])
    return band



def _leg(q):
    b, a = q.get("bid"), q.get("ask")
    mid = (b + a) / 2 if b and a and b > 0 and a >= b else q.get("last")       # no two-sided quote (after hours): the last trade
    return {"bid": b, "ask": a, "mid": mid and round(mid, 3), "vol": q.get("vol"), "oi": q.get("oi"), "iv": None}


def build_exp(e, ks, spot):
    t = max(e["dte"], 0.5) / 365
    df = math.exp(-RATE * t)
    rows = [{"k": k, "c": _leg(c), "p": _leg(p)} for k, c, p in ks]
    both = [r for r in rows if r["c"]["mid"] and r["p"]["mid"]]
    if both:                                         # put-call parity at the strike where call and put cost the same
        r0 = min(both, key=lambda r: abs(r["c"]["mid"] - r["p"]["mid"]))
        fwd = r0["k"] + (r0["c"]["mid"] - r0["p"]["mid"]) / df
    else:
        fwd = spot * math.exp(RATE * t)
    for r in rows:
        for cp, key in ((1, "c"), (-1, "p")):
            v = black_iv(cp, r[key]["mid"], fwd, r["k"], t, df)
            r[key]["iv"] = v and round(v * 100, 2)
        v = (r["c"]["iv"] or r["p"]["iv"]) if r["k"] >= fwd else (r["p"]["iv"] or r["c"]["iv"])     # the out-of-the-money side
        r["iv"], r["d"] = v, None
        if v:
            sd = v / 100 * math.sqrt(t)
            r["d"] = round(_N((math.log(fwd / r["k"]) + sd * sd / 2) / sd), 4)                    # call delta
    atm = _interp(fwd, [(r["k"], r["iv"]) for r in rows])
    return {"exp": e["exp"], "dte": e["dte"], "fwd": round(fwd, 3), "atm": atm and round(atm, 2), "rows": rows}


def payload(t, limiter, df=None, name=None, earn=None, want=()):
    """Everything the designer needs for one ticker: spot, expirations, strikes with prices, IV and delta."""
    with _LOCK:
        hit = _CACHE.get(t)
        if hit and time.time() - hit[0] < 90 and all(w in hit[2] for w in want):
            return hit[1]
    out = {"t": t, "name": name, "demo": sources.MOCK, "notes": [], "at": time.strftime("%H:%M:%S"), "ivr": None,
           "earn": earn if earn and earn >= date.today().isoformat() else None}
    if df is None or not len(df):
        return dict(out, error=f"No price history for {t}.")
    spot = float(df["Close"].iloc[-1])
    hv = float(df["Close"].pct_change().iloc[-20:].std() * math.sqrt(252)) if len(df) > 21 else 0.4
    exps = []
    for e in pick_exps(sources.fetch_expirations(t, limiter), want):
        ks = sources.fetch_chain(t, e["exp"], limiter, spot)
        if len(ks) >= 5:
            exps.append(build_exp(e, pick_strikes(ks, spot, e["dte"], hv or 0.4), spot))
    near = min((e for e in exps if e["atm"]), key=lambda e: abs(e["dte"] - 30), default=None)
    out.update(spot=round(spot, 3), exps=exps, iv=near["atm"] if near else None)
    if not exps:
        why = sources.OPTION_ERRORS.get(t)
        out["notes"].append(f"No option chain came back for {t}." + (f" Reason: {why}." if why else " Yahoo lists no options for it.")
                            + ("" if sources.OPENBB or sources.MOCK else " With Settings > Data source set to OpenBB, the app also tries Cboe's delayed chain."))
    elif t in sources._OBB_CHAINS:
        out["notes"].append("Yahoo returned no chain, so these quotes are Cboe's delayed feed through OpenBB.")
    out["notes"].append("Yahoo option quotes are delayed about 15 minutes; outside market hours the last trade stands in for a missing bid/ask.")
    with _LOCK:
        _CACHE[t] = (time.time(), out, {e["exp"] for e in exps} | set(want))
    return out


if __name__ == "__main__":             # python -m scanner.options : offline self-check
    c = black(1, 100, 100, 0.25, 0.3, 1.0)
    assert abs(black_iv(1, c, 100, 100, 0.25, 1.0) - 0.3) < 1e-4
    assert abs(c - black(-1, 100, 100, 0.25, 0.3, 1.0)) < 1e-9          # at the forward a call and a put cost the same
    from datetime import timedelta
    x = (date.today() + timedelta(days=30)).isoformat()
    e = build_exp({"exp": x, "dte": 30}, sources._mock_chain("TEST", x, 100.0)[10:31], 100.0)
    assert 95 < e["fwd"] < 105 and 8 < e["atm"] < 90 and all(0 <= r["d"] <= 1 for r in e["rows"] if r["d"] is not None), e["fwd"]
    print("options ok: forward", e["fwd"], "atm iv", e["atm"])
