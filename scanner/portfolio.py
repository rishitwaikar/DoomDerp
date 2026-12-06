"""Portfolio tab: the positions you type in, as one number - how many SPY shares the whole thing behaves like
(beta-weighted delta) - and ways to hedge it. Nothing connects to a broker and nothing places an order.

In another market (scanner/markets.py) the benchmark is that market's first one instead of SPY, e.g. BTC for crypto,
and there are no option positions or option hedges.
shortcut: values are summed in each instrument's own quote currency (USD/JPY in yen), convert to one currency when that matters.

Beta of each underlying is measured against SPY over the last year of daily closes. Option deltas come from
Black-Scholes with volatility estimated from the stock's own last 20 sessions (x 1.1), so treat them as estimates
and check real quotes in the Options tab before acting.
"""
import math
from datetime import date

from . import markets

RATE = 0.04
ETF_BETA = {"SPY": 1.0, "VOO": 1.0, "IVV": 1.0, "QQQ": 1.2, "IWM": 1.2, "DIA": 0.9, "SH": -1.0, "PSQ": -1.2,
            "SQQQ": -3.6, "TQQQ": 3.6, "SPXU": -3.0, "UPRO": 3.0, "TLT": -0.2, "GLD": 0.1}


def _N(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs(cp, s, k, t, v, r=RATE):
    """(price, delta, theta per day) for one option; cp is "C" or "P"."""
    if t <= 0 or not v or v <= 0 or not s or not k:
        intrinsic = max(0.0, s - k) if cp == "C" else max(0.0, k - s)
        return intrinsic, (1.0 if (cp == "C" and s > k) else -1.0 if (cp == "P" and s < k) else 0.0), 0.0
    sq = v * math.sqrt(t)
    d1 = (math.log(s / k) + (r + v * v / 2) * t) / sq
    d2 = d1 - sq
    pdf = math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi)
    if cp == "C":
        return (s * _N(d1) - k * math.exp(-r * t) * _N(d2), _N(d1),
                (-s * pdf * v / (2 * math.sqrt(t)) - r * k * math.exp(-r * t) * _N(d2)) / 365)
    return (k * math.exp(-r * t) * _N(-d2) - s * _N(-d1), _N(d1) - 1,
            (-s * pdf * v / (2 * math.sqrt(t)) + r * k * math.exp(-r * t) * _N(-d2)) / 365)


def strike_for_delta(cp, s, t, v, delta, r=RATE):
    """Strike whose |delta| equals `delta` (bisection)."""
    lo, hi = s * 0.3, s * 2.5
    for _ in range(80):
        mid = (lo + hi) / 2
        d = abs(bs(cp, s, mid, t, v, r)[1])
        if cp == "C":
            lo, hi = (mid, hi) if d > delta else (lo, mid)
        else:
            lo, hi = (lo, mid) if d > delta else (mid, hi)
    return (lo + hi) / 2


def _q(x):
    """A quantity of the benchmark: 1 decimal from 100 up, 4 significant digits below (0.3712 BTC)."""
    return round(x, 1) if abs(x) >= 100 else float(f"{x:.4g}")


def beta(close, spy_close, t="", fixed=True):
    if fixed and t in ETF_BETA:
        return ETF_BETA[t]
    if close is None or spy_close is None or len(close) < 60:
        return 1.0
    j = close.index.intersection(spy_close.index)[-markets.YEAR:]
    if len(j) < 60:
        return 1.0
    ra, rm = close.loc[j].pct_change().dropna(), spy_close.loc[j].pct_change().dropna()
    var = float(rm.var())
    return round(max(-3.0, min(3.0, float(ra.cov(rm)) / var)), 2) if var else 1.0


def hv20(close):
    if close is None or len(close) < 22:
        return None
    return float(close.pct_change().iloc[-20:].std() * math.sqrt(markets.YEAR))


def _money(x, sign=False):
    s = f"${abs(x):,.0f}"
    return (("-" if x < 0 else "+") + s) if sign else ("-" + s if x < 0 else s)


def clean(items):
    """Validate positions typed in the browser: [{"und", "kind": stock|call|put, "qty", "side": long|short,
    "avg" (entry price), "opened" (entry date), "strike", "exp"}]. A negative qty also means short."""
    out = []
    for p in [x for x in (items if isinstance(items, list) else []) if isinstance(x, dict)][:200]:
        try:
            und = "".join(ch for ch in str(p.get("und", "")).upper() if ch.isalnum() or ch in ".-^=")[:12]
            kind = p.get("kind") if p.get("kind") in ("stock", "call", "put") else "stock"
            qty = float(p.get("qty") or 0)
            if not und or not qty or not math.isfinite(qty) or abs(qty) > 1e9:      # beyond a billion units the sums overflow
                continue
            if p.get("side") in ("long", "short"):       # the editor sends a positive quantity plus a side
                qty = -abs(qty) if p["side"] == "short" else abs(qty)
            row = {"und": und, "kind": kind, "qty": qty}
            if p.get("avg") not in (None, ""):           # entry price per share (or per option share), optional
                avg = float(p["avg"])
                if 0 < avg < 1e9:
                    row["avg"] = avg
            if p.get("opened"):                          # entry date, optional
                row["opened"] = date.fromisoformat(str(p["opened"])).isoformat()
            if kind != "stock":
                row["strike"] = float(p["strike"])
                row["exp"] = date.fromisoformat(str(p["exp"])).isoformat()
                if not row["strike"] > 0:
                    continue
            out.append(row)
        except (KeyError, TypeError, ValueError):
            continue
    return out


def analyse(items, closes, bench="SPY", unit="shares", options=True):
    """items: clean() output. closes: {ticker: pandas Series of daily closes}, must include the benchmark.
    bench / unit / options: the market's benchmark, what one of it is called, and whether it has options (US stocks: SPY, shares, yes)."""
    spy_c = closes.get(bench)
    if spy_c is None or not len(spy_c):
        return {"error": f"No {bench} prices yet: run a scan first.", "positions": []}
    if not options:
        items = [p for p in items if p["kind"] == "stock"]
    spy, today, pos = float(spy_c.iloc[-1]), date.today(), []
    for p in items:
        c = closes.get(p["und"])
        if c is None or not len(c):
            pos.append(dict(p, error="no price history"))
            continue
        S, b = float(c.iloc[-1]), beta(c, spy_c, p["und"], bench == "SPY")
        row = dict(p, price=float(f"{S:.6g}"), beta=b)
        if p["kind"] == "stock":
            delta_sh, theta, value = p["qty"], 0.0, p["qty"] * S
            row["label"] = p["und"]
        else:
            cp, dte = "C" if p["kind"] == "call" else "P", (date.fromisoformat(p["exp"]) - today).days
            iv = (hv20(c) or 0.35) * 1.1
            px, d, th = bs(cp, S, p["strike"], max(dte, 0.5) / 365, iv)
            delta_sh, theta, value = p["qty"] * 100 * d, p["qty"] * 100 * th, p["qty"] * 100 * px
            row.update(dte=dte, iv=round(iv * 100, 1), delta=round(d, 3), est=round(px, 2),
                       label=f"{p['und']} {p['exp'][5:]} {p['strike']:g}{cp}")
        row.update(delta_sh=round(delta_sh, 1), theta=round(theta, 2), value=round(value),
                   bwd=_q(delta_sh * S * b / spy))                      # in SPY shares (or units of the benchmark)
        if "avg" in p:                               # open profit or loss against your entry price
            now = S if p["kind"] == "stock" else row["est"]
            row["pl"] = round((now - p["avg"]) * p["qty"] * (1 if p["kind"] == "stock" else 100))
            row["pl_pct"] = round((now / p["avg"] - 1) * 100 * (1 if p["qty"] > 0 else -1), 1)
        if "opened" in p:
            row["days_held"] = (today - date.fromisoformat(p["opened"])).days
        pos.append(row)
    good = [p for p in pos if "bwd" in p]
    tot = {"bench": bench, "unit": unit, "bwd": _q(sum(p["bwd"] for p in good)), "theta": round(sum(p["theta"] for p in good), 2),
           "value": round(sum(p["value"] for p in good)), "gross": round(sum(abs(p["value"]) for p in good)) or 1, "spy": float(f"{spy:.6g}")}
    tot["bwd_dollars"] = round(tot["bwd"] * spy)
    tot["pl"] = sum(p["pl"] for p in good if "pl" in p) if any("pl" in p for p in good) else None
    # what a market move would do, from the beta-weighted delta (a straight line: ignores gamma, so options curve away from it)
    whatif = [{"move": m, "pl": round(tot["bwd_dollars"] * m / 100)} for m in (-10, -5, -2, 2, 5)]
    return {"positions": pos, "totals": tot, "whatif": whatif,
            "hedges": hedge_plan(good, tot, (hv20(spy_c) or 0.16) * 1.15) if options else simple_hedge(good, tot)}


def simple_hedge(pos, tot):
    """Hedge ideas for a market without options: offset part of the exposure with the benchmark itself."""
    bwd, b, u, expo = tot["bwd"], tot["bench"], tot["unit"], tot["bwd"] * tot["spy"]
    if abs(expo) < max(1.0, 0.02 * tot["gross"]):
        return [{"side": "neutral", "title": "Already close to market-neutral",
                 "detail": f"The portfolio behaves like {bwd:+g} {u} of {b}; a hedge would add risk rather than remove it."}]
    ideas = [{"side": "bearish" if expo > 0 else "bullish", "title": f"{'Short' if expo > 0 else 'Buy'} {_q(abs(bwd) / 2):g} {u} of {b}",
              "detail": f"Halves the exposure to {b} ({_money(abs(expo))} now). It costs whatever your venue charges to hold the position, and it loses when {b} "
                        f"{'rises' if expo > 0 else 'falls'}."}]
    big = max(pos, key=lambda p: abs(p["value"]), default=None)
    if big and len(pos) > 1:
        ideas.append({"side": "neutral", "title": f"Or trim {big['und']}",
                      "detail": f"Your largest position ({_money(abs(big['value']))}): cutting it is the simplest way to lower the exposure."})
    return ideas


def hedge_plan(pos, tot, spy_iv):
    """Portfolio-level hedge ideas sized to the beta-weighted delta. Prices are Black-Scholes estimates."""
    ideas = []
    bwd, spy, nl = tot["bwd"], tot["spy"], tot["gross"]
    expo, t = bwd * spy, 45 / 365
    if abs(expo) < max(1000.0, 0.02 * nl):
        return [{"side": "neutral", "title": "Already close to market-neutral",
                 "detail": f"The portfolio behaves like {bwd:+.0f} SPY shares; an index hedge would add risk rather than remove it."}]
    if expo > 0:
        k = round(strike_for_delta("P", spy, t, spy_iv, 0.30))
        price = bs("P", spy, k, t, spy_iv)[0]
        n = max(1, round(bwd / 30))
        ideas.append({"side": "bearish", "title": f"Buy {n} SPY {k} put{'s' if n > 1 else ''} (~45 days, 30Δ)",
                      "detail": f"Offsets about {n * 30} SPY shares of the {bwd:.0f} you're long. Cost ≈ {_money(price * 100 * n)} "
                                f"({price * 100 * n / nl * 100:.1f}% of the positions' value). Full protection below {k}, loses the premium if the market holds."
                                + (" Only one contract is possible and it covers more than your exposure." if bwd < 20 else ""),
                      "cost": round(price * 100 * n)})
        k2 = round(strike_for_delta("P", spy, t, spy_iv, 0.15))
        net = price - bs("P", spy, k2, t, spy_iv)[0]
        ideas.append({"side": "options", "title": f"Put spread: buy SPY {k} put, sell {k2} put ×{n}",
                      "detail": f"Cheaper: ≈ {_money(net * 100 * n)} instead of {_money(price * 100 * n)}. Pays up to "
                                f"{_money((k - k2 - net) * 100 * n)} if SPY drops to {k2}; no extra protection below that.",
                      "cost": round(net * 100 * n)})
        ideas.append({"side": "bearish", "title": f"Short {round(bwd / 2)} SPY shares, or buy ≈ {_money(expo * 0.5)} of an inverse S&P 500 ETF",
                      "detail": "Halves market exposure with no expiry or options needed. An inverse ETF costs a little each day it's held; both lose when the market rises."})
        big = max((p for p in pos if p["kind"] == "stock" and p["qty"] >= 100), key=lambda p: p["value"], default=None)
        if big:
            ideas.append({"side": "options", "title": f"Collar on {big['und']}: buy {round(big['price'] * 0.92)} put, sell {round(big['price'] * 1.08)} call (~45 days)",
                          "detail": f"Your largest stock position ({_money(big['value'])}). The call premium pays for most of the put: "
                                    "downside below the put is covered, upside above the call is given up."})
    else:
        k = round(strike_for_delta("C", spy, t, spy_iv, 0.30))
        price = bs("C", spy, k, t, spy_iv)[0]
        n = max(1, round(-bwd / 30))
        ideas.append({"side": "bullish", "title": f"Buy {n} SPY {k} call{'s' if n > 1 else ''} (~45 days, 30Δ)",
                      "detail": f"You're net short {abs(bwd):.0f} SPY shares; this caps losses in a rally. Cost ≈ {_money(price * 100 * n)}.",
                      "cost": round(price * 100 * n)})
        ideas.append({"side": "neutral", "title": "Or reduce the shorts",
                      "detail": "Covering part of the short positions is the simplest way to cut rally risk."})
    return ideas


if __name__ == "__main__":             # python -m scanner.portfolio : offline self-check
    import numpy as np
    import pandas as pd
    idx = pd.bdate_range("2024-01-01", periods=300)
    rnd = np.random.default_rng(1).normal(0, 0.01, 300)
    spy = pd.Series(500 * np.exp(np.cumsum(rnd)), index=idx)
    twice = pd.Series(100 * np.exp(np.cumsum(2 * rnd)), index=idx)          # moves 2x the market
    assert abs(beta(twice, spy) - 2.0) < 0.05
    c, dc, _ = bs("C", 100, 100, 0.5, 0.3)
    p, dp, _ = bs("P", 100, 100, 0.5, 0.3)
    assert abs((c - p) - (100 - 100 * math.exp(-RATE * 0.5))) < 1e-9 and abs(dc - dp - 1) < 1e-9          # put-call parity
    assert abs(abs(bs("P", 500, strike_for_delta("P", 500, 0.12, 0.2, 0.3), 0.12, 0.2)[1]) - 0.3) < 1e-3
    r = analyse(clean([{"und": "spy", "kind": "stock", "qty": 100}, {"und": "XX", "kind": "stock", "qty": "50"},
                       {"und": "SPY", "kind": "put", "qty": -1, "strike": 480, "exp": "2099-01-15"}, {"und": "", "qty": 5}]),
                {"SPY": spy, "XX": twice})
    assert len(r["positions"]) == 3 and r["positions"][0]["bwd"] == 100.0 and r["totals"]["bwd"] > 100, r["totals"]
    assert r["hedges"][0]["side"] == "bearish" and r["whatif"][0]["pl"] < 0
    c2 = clean([{"und": "XX", "kind": "stock", "qty": 10, "side": "short", "avg": "50", "opened": "2020-01-02"}, {"und": "XX", "qty": 5, "avg": -1}])
    assert c2[0]["qty"] == -10 and c2[0]["avg"] == 50.0 and c2[0]["opened"] == "2020-01-02" and "avg" not in c2[1]
    r2 = analyse(c2[:1], {"SPY": spy, "XX": twice})["positions"][0]
    last = float(twice.iloc[-1])
    assert r2["pl"] == round((last - 50) * -10) and (r2["pl_pct"] > 0) == (last < 50) and r2["days_held"] > 2000, r2      # a short gains when the price falls
    btc = pd.Series(60000 * np.exp(np.cumsum(rnd)), index=idx)
    r3 = analyse(clean([{"und": "ETHUSDT", "kind": "stock", "qty": 10}, {"und": "ETHUSDT", "kind": "call", "qty": 1, "strike": 100, "exp": "2099-01-15"}]),
                 {"BTCUSDT": btc, "ETHUSDT": twice}, bench="BTCUSDT", unit="units", options=False)
    assert len(r3["positions"]) == 1 and 0 < r3["totals"]["bwd"] < 1 and r3["totals"]["unit"] == "units", r3["totals"]      # 10 x ~$100 x beta 2 = a fraction of one BTC
    assert r3["hedges"][0]["title"].startswith("Short ") and "BTCUSDT" in r3["hedges"][0]["title"], r3["hedges"]
    assert clean([{"und": "eurusd=x", "qty": 1}])[0]["und"] == "EURUSD=X"
    print("portfolio ok:", r["totals"])
