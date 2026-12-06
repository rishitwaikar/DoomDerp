"""Credit tab (hidden by default, Settings > Tabs).

1. Market gauges: EXAMPLE figures (gauges()) unless Settings > Data source is OpenBB: then live_gauges() builds them
   from FRED series fetched by scanner/obbdata.py.
2. Ticker lookup: one company's textbook credit ratios from its latest annual statements on Yahoo: interest cover,
   net debt / EBITDA, debt / operating cash flow, current ratio, debt / equity, Altman Z-score, earnings yield.

Not advice.
"""
import math
import random

import pandas as pd

from . import sources
from .ratelimit import looks_rate_limited

def _n(v, nd=2):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if (math.isnan(v) or math.isinf(v)) else round(v, nd)


def gauges():
    """EXAMPLE figures, not live data: what the gauges look like. Wire in your own source of credit spreads and
    real yields to make them real."""
    return {"demo": True, "y10": None, "gauges": [
        {"key": "credit", "name": "Corporate credit", "what": "Baa corporate yield minus 10-year Treasury", "unit": "pts", "value": 1.75,
         "asof": "example", "pct": 22, "since": "1986", "label": "Fair to rich", "note": "Investors are paid little for default risk",
         "extra": [{"name": "High-yield spread", "value": 3.10, "pct": 12}, {"name": "Investment-grade spread", "value": 0.85}]},
        {"key": "bonds", "name": "Government bonds", "what": "10-year real yield (inflation-protected Treasury)", "unit": "%", "value": 1.90,
         "asof": "example", "pct": 78, "since": "2003", "label": "Fair to cheap", "note": "Higher than 78% of days since 2003",
         "extra": [{"name": "10-year Treasury", "value": 4.20}]}]}


def _pct(s):
    """Share of the series' history below its latest value, 0-100."""
    return int(round(float((s < s.iloc[-1]).mean()) * 100))


def live_gauges(s):
    """The two gauges from FRED series {id: pandas Series}: BAA10Y (Baa corporate yield minus the 10-year Treasury),
    BAMLH0A0HYM2 / BAMLC0A0CM (high-yield and investment-grade spreads), DFII10 (10-year real yield), DGS10."""
    last, asof = lambda k: _n(s[k].iloc[-1]) if k in s and len(s[k]) else None, lambda k: str(s[k].index[-1])[:10]
    band = lambda p: "Rich" if p < 20 else "Fair to rich" if p < 40 else "Fair" if p < 60 else "Fair to cheap" if p < 80 else "Cheap"
    out = []
    if last("BAA10Y") is not None:
        p = _pct(s["BAA10Y"])
        out.append({"key": "credit", "name": "Corporate credit", "what": "Baa corporate yield minus 10-year Treasury", "unit": "pts", "value": last("BAA10Y"),
                    "asof": asof("BAA10Y"), "pct": p, "since": str(s["BAA10Y"].index[0].year), "label": band(p),
                    "note": "Investors are paid little for default risk" if p < 40 else "Investors are paid well for default risk" if p >= 60 else "Spreads are near their usual level",
                    "extra": [{"name": n, "value": last(k), "pct": _pct(s[k])} for n, k in (("High-yield spread", "BAMLH0A0HYM2"), ("Investment-grade spread", "BAMLC0A0CM")) if last(k) is not None]})
    if last("DFII10") is not None:
        p = _pct(s["DFII10"])
        out.append({"key": "bonds", "name": "Government bonds", "what": "10-year real yield (inflation-protected Treasury)", "unit": "%", "value": last("DFII10"),
                    "asof": asof("DFII10"), "pct": p, "since": str(s["DFII10"].index[0].year), "label": band(p), "note": f"Higher than {p}% of days since {s['DFII10'].index[0].year}",
                    "extra": [{"name": "10-year Treasury", "value": last("DGS10")}] if last("DGS10") is not None else []})
    return {"demo": False, "source": "FRED through OpenBB", "y10": last("DGS10"), "gauges": out}


# ---------------------------------------------------------------------------- one company (Yahoo annual statements)
def ratios(f, mcap=None):
    """Credit ratios from a dict of latest annual figures (missing ones = None). Pure arithmetic, tested below."""
    g = f.get
    debt, cash, ebit = g("debt") or 0.0, g("cash") or 0.0, g("ebit")
    nd = debt - cash
    ebitda = None if ebit is None else ebit + (g("da") or 0.0)
    o = {"debt": debt, "cash": cash, "net_debt": nd, "ebit": ebit, "ebitda": ebitda}
    o["cover"] = ebit / g("interest") if ebit is not None and (g("interest") or 0) > 0 else None        # None = no interest expense reported
    o["lev"] = 0.0 if nd <= 0 else (nd / ebitda if ebitda and ebitda > 0 else None)
    o["debt_ocf"] = debt / g("ocf") if (g("ocf") or 0) > 0 and debt > 0 else (0.0 if debt == 0 else None)
    o["current"] = g("ca") / g("cl") if g("ca") is not None and (g("cl") or 0) > 0 else None
    o["debt_equity"] = debt / g("equity") if (g("equity") or 0) > 0 else None
    ta, tl = g("assets"), g("liab")
    o["z"] = None                                    # Altman (1968), for manufacturers; banks and insurers are not comparable
    if ta and tl and mcap and ebit is not None and g("ca") is not None and g("cl") is not None and g("rev"):
        o["z"] = 1.2 * (f["ca"] - f["cl"]) / ta + 1.4 * (g("re") or 0) / ta + 3.3 * ebit / ta + 0.6 * mcap / tl + f["rev"] / ta
    o["ey"] = g("ni") / mcap * 100 if mcap and g("ni") is not None else None
    return {k: _n(v, 2) for k, v in o.items()}


ROWS = {"debt": ("Total Debt",), "cash": ("Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"),
        "ca": ("Current Assets",), "cl": ("Current Liabilities",), "re": ("Retained Earnings",), "assets": ("Total Assets",),
        "liab": ("Total Liabilities Net Minority Interest",), "equity": ("Stockholders Equity",),
        "ebit": ("EBIT", "Operating Income"), "interest": ("Interest Expense",), "rev": ("Total Revenue",), "ni": ("Net Income",),
        "da": ("Reconciled Depreciation", "Depreciation And Amortization"), "ocf": ("Operating Cash Flow",)}


def lookup(t, limiter, y10=None, log=print):
    """One company's figures from Yahoo (3-4 requests)."""
    if sources.MOCK:
        r = random.Random(t)
        f = {"debt": r.uniform(0, 5e9), "cash": r.uniform(1e8, 3e9), "ca": 4e9, "cl": 2e9, "re": 3e9, "assets": 1.2e10, "liab": 6e9,
             "equity": 6e9, "ebit": r.uniform(-2e8, 2e9), "interest": 1.5e8, "rev": 9e9, "ni": 8e8, "da": 4e8, "ocf": 1.3e9}
        return {"ticker": t, "name": t + " (demo)", "fy": "demo", "mcap": 2e10, "y10": y10, **ratios(f, 2e10)}
    import yfinance as yf
    tk, f, fy = yf.Ticker(t), {}, None
    try:
        for stmt in ("balance_sheet", "income_stmt", "cashflow"):
            limiter.acquire()
            df = getattr(tk, stmt)
            limiter.success()
            if df is None or df.empty:
                continue
            fy = fy or str(df.columns[0])[:10]
            for key, names in ROWS.items():
                for nm in names:
                    if key not in f and nm in df.index and pd.notna(df.loc[nm].iloc[0]):
                        f[key] = abs(float(df.loc[nm].iloc[0])) if key == "interest" else float(df.loc[nm].iloc[0])
        limiter.acquire()
        info = tk.info or {}
        limiter.success()
    except Exception as e:  # noqa
        if looks_rate_limited(e):
            limiter.throttled()
        return {"ticker": t, "error": f"Yahoo: {str(e)[:160]}"}
    if not f:
        return {"ticker": t, "error": f"Yahoo has no annual statements for {t}."}
    mcap = info.get("marketCap")
    return {"ticker": t, "name": info.get("longName") or info.get("shortName"), "sector": info.get("sector"), "fy": fy,
            "mcap": mcap, "y10": y10, **ratios(f, mcap)}


if __name__ == "__main__":             # python -m scanner.credit : offline self-check
    r = ratios({"debt": 400, "cash": 100, "ebit": 100, "da": 50, "interest": 20, "ocf": 200, "ca": 300, "cl": 150, "equity": 500,
                "assets": 1000, "liab": 500, "re": 200, "rev": 800, "ni": 60}, mcap=1500)
    assert r["cover"] == 5.0 and r["lev"] == 2.0 and r["debt_ocf"] == 2.0 and r["current"] == 2.0 and r["debt_equity"] == 0.8 and r["ey"] == 4.0, r
    assert r["z"] == round(1.2 * .15 + 1.4 * .2 + 3.3 * .1 + 0.6 * 3 + .8, 2), r["z"]
    assert ratios({"debt": 0, "cash": 50})["lev"] == 0.0 and ratios({})["cover"] is None
    idx = pd.date_range("2000-01-03", periods=100, freq="B")
    g = live_gauges({"BAA10Y": pd.Series(range(100), index=idx) / 50.0, "DFII10": pd.Series([2.0] * 99 + [0.5], index=idx), "DGS10": pd.Series(4.0, index=idx)})
    assert [x["key"] for x in g["gauges"]] == ["credit", "bonds"] and g["gauges"][0]["pct"] == 99 and g["gauges"][0]["label"] == "Cheap", g["gauges"][0]
    assert g["gauges"][1]["pct"] == 0 and g["gauges"][1]["label"] == "Rich" and g["gauges"][0]["extra"] == [] and g["y10"] == 4.0 and not g["demo"]
    assert live_gauges({})["gauges"] == []
    print("credit ok:", r)
