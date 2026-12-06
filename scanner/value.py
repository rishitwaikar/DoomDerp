"""Value tab: a list of stocks measured against six plain, widely used cheapness and safety checks.

The numbers come from the same Yahoo fundamentals the scan already caches (scanner/sources.py fetch_info); nothing here downloads.
The sample portfolios are examples of large, long-listed companies so the tab has something to show. They are not recommendations.
"""
import statistics

SAMPLE = {
    "us": ["BRK-B", "JNJ", "KO", "PG", "CVX", "XOM", "VZ", "PFE", "CSCO", "BAC"],
    "uk": ["SHEL.L", "BP.L", "HSBA.L", "LLOY.L", "BATS.L", "IMB.L", "LGEN.L", "AV.L", "TSCO.L", "VOD.L", "RIO.L", "NG.L"],
    "india": ["ITC.NS", "COALINDIA.NS", "ONGC.NS", "NTPC.NS", "POWERGRID.NS", "SBIN.NS", "BPCL.NS", "IOC.NS", "GAIL.NS", "HINDALCO.NS", "TATASTEEL.NS", "BANKBARODA.NS"],
}
# (fundamentals key, what passing means, test). Change a threshold here and the tab follows.
CHECKS = [
    ("pe", "P/E below 15", lambda v: 0 < v < 15),
    ("pb", "Price/book below 1.5", lambda v: 0 < v < 1.5),
    ("ev_ebitda", "EV/EBITDA below 10", lambda v: 0 < v < 10),
    ("div_yield", "Dividend yield above 2%", lambda v: v > 2),
    ("fcf_yield", "Free-cash-flow yield above 5%", lambda v: v > 5),
    ("de", "Debt/equity below 100%", lambda v: 0 <= v < 100),
]
COLS = ("pe", "fpe", "pb", "ev_ebitda", "div_yield", "fcf_yield", "de", "margin", "roe")


def score(f):
    """(checks passed, checks that had a number, [labels passed]). A missing number neither passes nor fails."""
    known = [(label, test(f[k])) for k, label, test in CHECKS if isinstance(f.get(k), (int, float)) and f[k] == f[k]]
    return sum(ok for _, ok in known), len(known), [label for label, ok in known if ok]


def payload(tickers, scan_rows, fund):
    """tickers in order; scan_rows {ticker: scan row}; fund {ticker: fundamentals}. Returns the table and the portfolio's medians."""
    rows = []
    for t in tickers:
        f, r = fund.get(t) or {}, scan_rows.get(t) or {}
        ok, known, passed = score(f)
        rows.append(dict({k: f.get(k) for k in COLS}, t=t, name=r.get("name") or "", price=r.get("price"), y1=r.get("y1"), passed=ok, known=known, why=passed, missing=not f))
    med = lambda k: (lambda v: round(statistics.median(v), 2) if v else None)([x[k] for x in rows if isinstance(x.get(k), (int, float))])
    return {"rows": rows, "median": {k: med(k) for k in COLS + ("passed",)}, "checks": [label for _, label, _ in CHECKS]}


if __name__ == "__main__":             # python -m scanner.value : offline self-check
    cheap = {"pe": 9, "pb": 1.1, "ev_ebitda": 6, "div_yield": 4.5, "fcf_yield": 8, "de": 40}
    assert score(cheap)[:2] == (6, 6) and score({"pe": 40, "pb": None})[:2] == (0, 1) and score({})[:2] == (0, 0)
    assert score({"pe": -5})[0] == 0                      # a loss-making company has a negative P/E: not cheap
    p = payload(["A", "B", "C"], {"A": {"name": "Alpha", "price": 10}}, {"A": cheap, "B": {"pe": 30, "div_yield": 0}})
    assert [x["passed"] for x in p["rows"]] == [6, 0, 0] and p["rows"][2]["missing"] and p["median"]["pe"] == 19.5 and p["rows"][0]["name"] == "Alpha"
    assert all(len(v) >= 8 for v in SAMPLE.values())
    print("value ok")
