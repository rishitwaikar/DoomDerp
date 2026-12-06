"""Insiders tab: EXAMPLE DATA ONLY. The tab is hidden by default (Settings > Tabs).

This module makes up insider and Congress trades so the tab shows what it would look like; no person, filing or
amount here is real, and nothing is downloaded. To make it real, replace demo() with your own loader that returns
the same shape:

    corp rows:     [ticker, filed, traded, owner, title, "P" | "S", shares, price, value, shares_after, source]
    congress rows: [ticker, filed, traded, member, district, "P" | "S", amount_low, amount_high, owner, asset, doc_id]

(In the US, company insiders and members of Congress both have to disclose their trades publicly.)
"""
import random
from datetime import date, timedelta

TITLES = ["CEO", "CFO", "Director", "COO", "10% owner", "General Counsel"]
RANGES = [(1001, 15000), (15001, 50000), (50001, 100000), (100001, 250000), (250001, 500000)]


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
    d = demo([], 90)
    assert d["demo"] and d["corp"] and all(len(r) == 11 for r in d["corp"] + d["congress"]) and all(r[5] in "PS" for r in d["corp"])
    assert all(r[0] == "DEMO3" for r in demo([], 400, "DEMO3")["corp"])
    print("insiders ok:", len(d["corp"]), "example company trades,", len(d["congress"]), "example Congress trades")
