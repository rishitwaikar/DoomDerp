"""Insiders tab (hidden by default, Settings > Tabs).

By default it shows EXAMPLE DATA: demo() makes up insider and Congress trades so the tab shows what it would look
like; no person, filing or amount there is real, and nothing is downloaded. With Settings > Data source = OpenBB the
company rows are real: scanner/obbdata.py fetches them and from_records() below turns them into this shape:

    corp rows:     [ticker, filed, traded, owner, title, "P" | "S", shares, price, value, shares_after, source]
    congress rows: [ticker, filed, traded, member, district, "P" | "S", amount_low, amount_high, owner, asset, doc_id]

(In the US, company insiders and members of Congress both have to disclose their trades publicly.)
"""
import random
from datetime import date, timedelta

TITLES = ["CEO", "CFO", "Director", "COO", "10% owner", "General Counsel"]
RANGES = [(1001, 15000), (15001, 50000), (50001, 100000), (100001, 250000), (250001, 500000)]


def from_records(records, ticker, source="OpenBB"):
    """OpenBB insider-trading records (dicts) as corp rows. Only open-market purchases and sales are kept:
    awards, option exercises, gifts and tax withholding say little about what an insider thinks of the price."""
    out = []
    for r in records or []:
        kind, ad = str(r.get("transaction_type") or "").strip().lower(), str(r.get("acquisition_or_disposition") or "").strip().upper()[:1]
        # the SEC route writes it out ("Open market or private purchase of non-derivative or derivative security"); others use one letter
        buy, sell = kind.startswith("p") or "purchase" in kind, kind.startswith("s") or "sale" in kind
        side = "P" if buy and ad != "D" else "S" if sell and not buy and ad != "A" else None
        sh, px = r.get("securities_transacted"), r.get("transaction_price")
        if not side or not sh or not r.get("filing_date"):
            continue
        title = r.get("owner_title") or ("Director" if r.get("director") else "10% owner" if r.get("ten_percent_owner") else "Officer" if r.get("officer") else "")
        out.append([ticker, str(r["filing_date"])[:10], str(r.get("transaction_date") or r["filing_date"])[:10], str(r.get("owner_name") or "").title(), str(title),
                    side, float(sh), float(px) if px else None, round(float(sh) * float(px)) if px else None, r.get("securities_owned"), source])
    return out


def payload(corp, days, status):
    """The tab's payload from real corp rows (no Congress feed)."""
    cut = (date.today() - timedelta(days=int(days))).isoformat()
    return {"demo": False, "corp": sorted((r for r in corp if r[1] >= cut), key=lambda r: r[1], reverse=True), "congress": [],
            "names": {}, "info": {}, "meta": {}, "status": status}


def demo(rows, days=90, ticker=None):
    """Made-up trades for the stocks in the last scan (or a few placeholder tickers), the same every day."""
    tick = [(r["t"], r.get("price") or 50.0) for r in rows if (r.get("dvol_m") or 0) >= 5][:400] or [(f"DEMO{i}", 20.0 + 7 * i) for i in range(1, 41)]
    rnd, today = random.Random(date.today().toordinal() // 7), date.today()
    corp, cong = [], []
    for k in range(260):
        t, px = rnd.choice(tick[:60] if k % 3 == 0 else tick)          # every third trade lands in a small set, so cluster buys appear
        filed = today - timedelta(days=rnd.randint(0, 380))
        side, sh = ("P" if rnd.random() < 0.4 else "S"), rnd.choice([500, 1000, 2500, 5000, 10000, 40000])
        p = round(px * rnd.uniform(0.8, 1.1), 2)
        after = rnd.randint(sh, sh * 30)
        corp.append([t, filed.isoformat(), (filed - timedelta(days=rnd.randint(1, 2))).isoformat(), f"Example Insider {rnd.randint(1, 90)}",
                     rnd.choice(TITLES), side, sh, p, round(sh * p), after, "example"])
    for k in range(70):
        t, _ = rnd.choice(tick)
        filed = today - timedelta(days=rnd.randint(0, 380))
        lo, hi = rnd.choice(RANGES)
        cong.append([t, filed.isoformat(), (filed - timedelta(days=rnd.randint(5, 40))).isoformat(), f"Example Member {rnd.randint(1, 30)}",
                     f"XX{rnd.randint(1, 20):02d}", "P" if rnd.random() < 0.55 else "S", lo, hi, rnd.choice(["", "SP", "JT"]), "", None])
    cut = (today - timedelta(days=int(days))).isoformat()
    keep = lambda r: r[1] >= cut and (not ticker or r[0] == ticker)
    return {"demo": True, "corp": sorted(filter(keep, corp), key=lambda r: r[1], reverse=True),
            "congress": sorted(filter(keep, cong), key=lambda r: r[1], reverse=True), "names": {}, "info": {}, "meta": {}, "status": {}}


if __name__ == "__main__":             # python -m scanner.insiders : offline self-check
    sec = lambda kind, ad: {"transaction_type": kind, "acquisition_or_disposition": ad, "securities_transacted": 5, "transaction_price": 9, "filing_date": "2026-12-03"}
    got = from_records([sec("Open market or private sale of non-derivative or derivative security", "Disposition"), sec("Open market or private purchase of non-derivative or derivative security", "Acquisition"),
                        sec("Grant, award or other acquisition pursuant to Rule 16b-3(d)", "Acquisition"), sec("P-Purchase", "A"), sec("S-Sale", "D")], "X")
    assert [r[5] for r in got] == ["S", "P", "P", "S"], got          # the SEC's long wording and one-letter codes alike; awards are left out
    d = demo([], 90)
    assert d["demo"] and d["corp"] and all(len(r) == 11 for r in d["corp"] + d["congress"]) and all(r[5] in "PS" for r in d["corp"])
    assert all(r[0] == "DEMO3" for r in demo([], 400, "DEMO3")["corp"])
    recs = [{"transaction_type": "P-Purchase", "acquisition_or_disposition": "A", "securities_transacted": 100, "transaction_price": 12.5, "filing_date": "2099-01-05T00:00:00",
             "transaction_date": "2099-01-03", "owner_name": "DOE JANE", "director": True, "securities_owned": 900},
            {"transaction_type": "S-Sale", "acquisition_or_disposition": "D", "securities_transacted": 50, "transaction_price": 20, "filing_date": "2000-01-05", "owner_title": "CFO"},
            {"transaction_type": "A-Award", "acquisition_or_disposition": "A", "securities_transacted": 999, "transaction_price": 0, "filing_date": "2099-01-05"},
            {"transaction_type": "Sale", "securities_transacted": None, "filing_date": "2099-01-05"}]
    rows = from_records(recs, "XX")
    assert [r[5] for r in rows] == ["P", "S"] and rows[0][:5] == ["XX", "2099-01-05", "2099-01-03", "Doe Jane", "Director"] and rows[0][8] == 1250 and rows[1][4] == "CFO", rows
    pl = payload(rows, 90, {})
    assert len(pl["corp"]) == 1 and pl["congress"] == [] and not pl["demo"]          # the year-2000 sale is outside the window
    print("insiders ok:", len(d["corp"]), "example company trades,", len(d["congress"]), "example Congress trades")
