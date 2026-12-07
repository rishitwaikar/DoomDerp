"""Company financials as filed with the SEC, read through the open-source edgartools library.

edgartools (MIT, by Dwight Gunning, github.com/dgunning/edgartools) downloads from the SEC's EDGAR system on this computer, for the
person running the app, under the name and e-mail they type in Settings > Data source (the SEC asks every automated reader to
identify itself). DoomTerminal ships no SEC data and none of edgartools' code; run.py installs it from requirements-edgar.txt.

Used on the US market by the Search tab (8 to 12 quarters and 5 years instead of Yahoo's 5 quarters and 4 years) and by the
Value tab (P/E, price/book, margin and free-cash-flow yield worked out from the filings), and by the Insiders tab when OpenBB
is not the data source (open-market purchases and sales from each company's latest Form 4 filings).
"""
import os
import time
import warnings
from datetime import date

IDENTITY = ""                          # "Your Name you@example.com", from Settings; empty = this source is off
# what the Search tab shows -> the accounting concepts that carry it, most common first (companies change concept over the years)
CONCEPTS = {
    "rev": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueGoodsNet"],
    "eps_d": ["EarningsPerShareDiluted"], "eps_b": ["EarningsPerShareBasic"], "ni": ["NetIncomeLoss"], "gp": ["GrossProfit"], "oi": ["OperatingIncomeLoss"],
}


def status():
    try:
        from importlib.metadata import version
        return {"installed": True, "version": version("edgartools"), "on": bool(IDENTITY)}
    except Exception:  # noqa: not installed
        return {"installed": False, "on": False}


def use(identity, data_dir):
    """Settings: the reader's identity, and where edgartools may keep its own cache (inside data/, never in the home folder)."""
    global IDENTITY
    IDENTITY = " ".join(str(identity or "").split())[:120]
    os.environ.setdefault("EDGAR_LOCAL_DATA_DIR", os.path.join(data_dir, "edgar"))


def _series(facts, names):
    """({quarter end: value}, {year end: value}, {quarter ends worked out as year minus three quarters}) for the first concepts that have data."""
    q, a, spans = {}, {}, {}
    for n in names:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                df = facts.time_series(n, periods=80)
        except Exception:  # noqa: a concept this company never used
            continue
        for r in (df.to_dict("records") if df is not None and len(df) else []):
            end, days, v = str(r["period_end"])[:10], r.get("duration_days"), r.get("numeric_value")
            if v is None or v != v or not days:
                continue
            if 80 <= days <= 100:
                q.setdefault(end, float(v))
            elif 350 <= days <= 380 and end not in a:
                a[end], spans[end] = float(v), str(r["period_start"])[:10]
    derived = set()
    for end, total in a.items():       # fourth quarters are not filed on their own: the year minus its three filed quarters
        inside = [k for k in q if spans[end] <= k < end]
        if end not in q and len(inside) == 3:
            q[end] = total - sum(q[k] for k in inside)
            derived.add(end)
    return q, a, derived


def series_from_facts(facts):
    """edgartools EntityFacts -> (series for research._assemble, quarter ends whose EPS was derived)."""
    out, derived = {}, set()
    for key, names in CONCEPTS.items():
        q, a, d = _series(facts, names)
        out[key] = (q, a)
        if key == "eps_d":
            derived = d                # shortcut: a derived Q4 EPS ignores share-count changes within the year, exact only from the 10-K's own table
    return out, derived


def _instant(facts, names):
    """The latest balance-sheet figure (a value on a date, not over a period) for the first concept that has one."""
    for n in names:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                df = facts.time_series(n, periods=8)
        except Exception:  # noqa
            continue
        rows = [(str(r["period_end"])[:10], r["numeric_value"]) for r in (df.to_dict("records") if df is not None and len(df) else [])
                if not r.get("duration_days") and r.get("numeric_value") == r.get("numeric_value") and r.get("numeric_value") is not None]
        if rows:
            return float(max(rows)[1])
    return None


def value_from_facts(facts, price):
    """Value tab: the ratios that filings alone can give, from the last four filed quarters (cash flow: the last filed year).
    Returns only the keys it could work out: pe, pb, margin, fcf_yield (the same units as Yahoo's, see sources.fetch_info)."""
    s, _ = series_from_facts(facts)

    def ttm(q):
        k = sorted(q)[-4:]
        ok = len(k) == 4 and 250 <= (date.fromisoformat(k[-1]) - date.fromisoformat(k[0])).days <= 300        # four quarters in a row
        return sum(q[x] for x in k) if ok else None
    eps, rev, ni = ttm(s["eps_d"][0]), ttm(s["rev"][0]), ttm(s["ni"][0])
    sq, sa, sd = _series(facts, ["WeightedAverageNumberOfDilutedSharesOutstanding"])
    counts = {**sa, **{k: v for k, v in sq.items() if k not in sd}}          # not the "year minus three quarters" entries: that sum means nothing for a share count
    shares = counts[max(counts)] if counts else None
    equity = _instant(facts, ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"])
    ocf, capex = _series(facts, ["NetCashProvidedByUsedInOperatingActivities"])[1], _series(facts, ["PaymentsToAcquirePropertyPlantAndEquipment"])[1]
    cap = price * shares if price and shares else None
    out = {}
    if price and eps:
        out["pe"] = round(price / eps, 2)
    if cap and equity and equity > 0:
        out["pb"] = round(cap / equity, 2)
    if rev and ni is not None:
        out["margin"] = round(ni / rev * 100, 1)
    if cap and ocf and max(ocf) in capex:
        out["fcf_yield"] = round((ocf[max(ocf)] - capex[max(ocf)]) / cap * 100, 1)
    return out


_VALUE = {}                            # {ticker: (time, facts)}: half a day in memory, so reloading the Value tab costs no requests


def value_metrics(ticker, price):
    """value_from_facts for a US-listed ticker ({} when the SEC has nothing for it). About 2 requests, then cached."""
    hit = _VALUE.get(ticker)
    if not hit or time.time() - hit[0] > 12 * 3600:
        from edgar import Company, set_identity
        set_identity(IDENTITY)
        hit = _VALUE[ticker] = (time.time(), Company(ticker).get_facts())
    return value_from_facts(hit[1], price) if hit[1] is not None else {}


def form4_rows(form, filed):
    """One parsed Form 4 (edgartools) -> insider-trade records in the field names scanner/insiders.py reads.
    Only open-market purchases and sales: edgartools' market_trades are the rows coded P or S."""
    mt = getattr(form, "market_trades", None)
    out = []
    for r in (mt.to_dict("records") if mt is not None and len(mt) else []):
        buy = str(r.get("AcquiredDisposed") or "").upper().startswith("A")
        out.append({"filing_date": str(filed)[:10], "transaction_date": str(r.get("Date") or filed)[:10], "owner_name": form.insider_name, "owner_title": form.position,
                    "transaction_type": "P-Purchase" if buy else "S-Sale", "acquisition_or_disposition": "A" if buy else "D",
                    "securities_transacted": _num(r.get("Shares")), "transaction_price": _num(r.get("Price")), "securities_owned": _num(r.get("Remaining"))})
    return out


def _num(v):
    try:
        v = float(v)
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def insider_records(ticker, limit=10):
    """A company's latest `limit` Form 4 filings as insider-trade records. One request per filing, and edgartools looks up each
    reporting owner as well, so a ticker costs about 2 x limit requests (it keeps under the SEC's rate limit by itself)."""
    from edgar import Company, set_identity
    set_identity(IDENTITY)
    out = []
    for f in Company(ticker).get_filings(form="4").head(limit):
        try:
            out += form4_rows(f.obj(), f.filing_date)
        except Exception:  # noqa: one unreadable filing must not lose the rest
            continue
    return out


def filed_financials(ticker):
    """(series, derived, company name) for a US-listed ticker, or None when the SEC has no usable facts for it. About 2 requests."""
    from edgar import Company, set_identity
    set_identity(IDENTITY)
    co = Company(ticker)
    facts = co.get_facts()
    if facts is None:
        return None
    series, derived = series_from_facts(facts)
    if not series["rev"][0] and not series["eps_d"][0]:
        return None
    return series, derived, getattr(co, "name", None)


if __name__ == "__main__":             # python -m scanner.filings : offline self-check on a made-up company (skipped without edgartools)
    if not status()["installed"]:
        print("filings ok (edgartools not installed: nothing to check)")
        raise SystemExit
    from edgar.entity.parser import EntityFactsParser

    def fact(end, val, fy, fp, form, start):
        return {"end": end, "val": val, "accn": "0000000000-24-000001", "fy": fy, "fp": fp, "form": form, "filed": end, "start": start}
    rev = [fact("2023-12-30", 100, 2024, "Q1", "10-Q", "2023-10-01"), fact("2024-03-30", 90, 2024, "Q2", "10-Q", "2023-12-31"), fact("2024-03-30", 190, 2024, "Q2", "10-Q", "2023-10-01"),
           fact("2024-06-29", 85, 2024, "Q3", "10-Q", "2024-03-31"), fact("2024-09-28", 380, 2024, "FY", "10-K", "2023-10-01"), fact("2024-12-28", 120, 2025, "Q1", "10-Q", "2024-09-29")]
    js = {"cik": 1, "entityName": "Test Co", "facts": {"us-gaap": {
        "Revenues": {"label": "Revenue", "description": "", "units": {"USD": rev}},
        "EarningsPerShareDiluted": {"label": "EPS", "description": "", "units": {"USD/shares": [dict(f, val=f["val"] / 50) for f in rev]}}}}}
    s, d = series_from_facts(EntityFactsParser.parse_company_facts(js))
    q, a = s["rev"]
    assert a == {"2024-09-28": 380.0} and q["2024-03-30"] == 90.0, (q, a)          # the six-month figure sharing that end date is not a quarter
    assert q["2024-09-28"] == 105.0 and d == {"2024-09-28"} and len(q) == 5, (q, d)      # Q4 = 380 - 100 - 90 - 85
    assert abs(s["eps_d"][0]["2024-09-28"] - 2.1) < 1e-9 and s["gp"] == ({}, {})
    inst = [{"end": e, "val": v, "accn": "0000000000-24-000001", "fy": 2024, "fp": "Q1", "form": "10-Q", "filed": e} for e, v in (("2024-09-28", 1000), ("2024-12-28", 1100))]
    year = [fact("2024-09-28", 0, 2024, "FY", "10-K", "2023-10-01")]
    g = js["facts"]["us-gaap"]
    g["NetIncomeLoss"] = {"label": "NI", "description": "", "units": {"USD": [dict(f, val=f["val"] / 5) for f in rev]}}
    g["WeightedAverageNumberOfDilutedSharesOutstanding"] = {"label": "Shares", "description": "", "units": {"shares": [dict(f, val=10) for f in rev]}}
    g["StockholdersEquity"] = {"label": "Equity", "description": "", "units": {"USD": inst}}
    g["NetCashProvidedByUsedInOperatingActivities"] = {"label": "OCF", "description": "", "units": {"USD": [dict(year[0], val=90)]}}
    g["PaymentsToAcquirePropertyPlantAndEquipment"] = {"label": "Capex", "description": "", "units": {"USD": [dict(year[0], val=40)]}}
    v = value_from_facts(EntityFactsParser.parse_company_facts(js), 220.0)
    # last four quarters: revenue 90 + 85 + 105 + 120 = 400, EPS 8.0, net income 80; 10 shares at 220 = 2200 of market value; equity 1100
    assert v == {"pe": 27.5, "pb": 2.0, "margin": 20.0, "fcf_yield": round(50 / 2200 * 100, 1)}, v
    assert value_from_facts(EntityFactsParser.parse_company_facts({"cik": 1, "entityName": "T", "facts": {"us-gaap": {"Revenues": g["Revenues"]}}}), 10.0) == {}
    import pandas as pd

    class F4:
        insider_name, position = "DOE JANE", "CFO"
        market_trades = pd.DataFrame({"Date": ["2026-11-20", "2026-11-21"], "Shares": [1000, "300"], "Price": [50.5, None], "AcquiredDisposed": ["A", "D"], "Remaining": [21000, 20700], "Code": ["P", "S"]})
    rows = form4_rows(F4(), "2026-11-22")
    assert [(r["transaction_type"], r["securities_transacted"], r["transaction_price"], r["filing_date"]) for r in rows] == [("P-Purchase", 1000.0, 50.5, "2026-11-22"), ("S-Sale", 300.0, None, "2026-11-22")]
    from . import insiders
    assert [r[5] for r in insiders.from_records(rows, "X", "edgartools")] == ["P", "S"] and insiders.from_records(rows, "X", "edgartools")[0][-1] == "edgartools"
    assert form4_rows(type("Empty", (), {"market_trades": None})(), "2026-01-01") == []
    print("filings ok:", status()["version"])
