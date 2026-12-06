"""Single-stock research for the Search tab, from Yahoo Finance.

  financials   quarterly / annual income statement (about 5 quarters and 4 years)
  estimates    beat/miss history, forward EPS & revenue estimates, estimate revisions
  catalysts    headlines, tagged (earnings beat, guidance, FDA, contract, ...)
  ownership    short float, days to cover, float, institutions, insiders
  analysts     upgrades/downgrades incl. price-target raises

About 12-15 rate-limited requests per search; results cached for 12 hours.

On the US market, with edgartools installed and an SEC identity saved in Settings > Data source, the financials come from the
company's own filings instead (scanner/filings.py): 8 to 12 quarters and 5 years.
"""
import html
import json
import math
import os
import re
import time
from datetime import date, datetime, timedelta

import pandas as pd
import requests

from . import filings, markets
from .ratelimit import RateLimited, RateLimiter, looks_rate_limited

MOCK = os.environ.get("SCANNER_MOCK") == "1"
if not MOCK:
    import yfinance as yf



def _num(x):
    try:
        if x is None:
            return None
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def _pct(a, b):
    """growth of a over b in %, sensible with negative bases."""
    if a is None or b is None or b == 0:
        return None
    return (a - b) / abs(b) * 100


def _jsonable(v):
    if isinstance(v, (pd.Timestamp, datetime, date)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if hasattr(v, "item"):
        try:
            return _jsonable(v.item())
        except Exception:  # noqa
            pass
    return v


def _df_records(df, index_name="index"):
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return []
    out = []
    for idx, row in df.iterrows():
        rec = {index_name: _jsonable(idx)}
        for k, v in row.items():
            rec[str(k)] = _jsonable(v)
        out.append(rec)
    return out


def _assemble(series, derived_eps, source, currency=None, name=None):
    def yoy(qmap, end):
        e = datetime.strptime(end, "%Y-%m-%d")
        best = None
        for k in qmap:
            dk = (e - datetime.strptime(k, "%Y-%m-%d")).days
            if 345 <= dk <= 385:
                best = k
        return qmap.get(best) if best else None

    rq, ra = series.get("rev", ({}, {}))
    ends = sorted(set(rq) | set(series.get("eps_d", ({}, {}))[0]), reverse=True)[:12]
    quarters = []
    for e in ends:
        rev = rq.get(e)
        epsd = series["eps_d"][0].get(e) if "eps_d" in series else None
        epsb = series["eps_b"][0].get(e) if "eps_b" in series else None
        ni = series["ni"][0].get(e) if "ni" in series else None
        gp = series["gp"][0].get(e) if "gp" in series else None
        oi = series["oi"][0].get(e) if "oi" in series else None
        quarters.append({
            "end": e, "revenue": rev, "rev_yoy": _pct(rev, yoy(rq, e)),
            "eps_diluted": round(epsd, 4) if epsd is not None else None,
            "eps_yoy": _pct(epsd, yoy(series["eps_d"][0], e)) if "eps_d" in series else None,
            "eps_prior": yoy(series["eps_d"][0], e) if "eps_d" in series else None,
            "eps_basic": epsb, "net_income": ni, "ni_yoy": _pct(ni, yoy(series["ni"][0], e)) if "ni" in series else None,
            "gross_margin": gp / rev * 100 if gp is not None and rev else None,
            "op_margin": oi / rev * 100 if oi is not None and rev else None,
            "eps_derived": e in derived_eps,
        })
    a_ends = sorted(set(ra), reverse=True)[:5]
    annual = []
    for i, e in enumerate(a_ends):
        prev = a_ends[i + 1] if i + 1 < len(a_ends) else None
        rev, epsd = ra.get(e), series["eps_d"][1].get(e) if "eps_d" in series else None
        annual.append({"end": e, "revenue": rev, "rev_yoy": _pct(rev, ra.get(prev)) if prev else None,
                       "eps_diluted": epsd,
                       "eps_yoy": _pct(epsd, series["eps_d"][1].get(prev)) if prev and "eps_d" in series else None,
                       "net_income": series["ni"][1].get(e) if "ni" in series else None})
    return {"source": source, "currency": currency, "name": name, "quarters": quarters, "annual": annual}


# ====================================================================== #
#  Yahoo (yfinance) - every call goes through the shared limiter
# ====================================================================== #
def _yget(limiter, fn, errors, label):
    for _ in range(3):
        limiter.acquire()
        try:
            v = fn()
            limiter.success()
            return v
        except RateLimited:
            raise
        except Exception as e:  # noqa
            if looks_rate_limited(e):
                limiter.throttled()
                continue
            errors.append(f"{label}: {str(e)[:120]}")
            return None
    return None


def yahoo_statements(t, limiter, errors):
    """Fallback financials from Yahoo's income statements (about 5 quarters, 4 years)."""
    qdf = _yget(limiter, lambda: t.quarterly_income_stmt, errors, "quarterly statement")
    adf = _yget(limiter, lambda: t.income_stmt, errors, "annual statement")

    def grab(df, names):
        if df is None or df.empty:
            return {}
        for n in names:
            if n in df.index:
                s = df.loc[n]
                return {pd.Timestamp(c).strftime("%Y-%m-%d"): _num(v) for c, v in s.items() if _num(v) is not None}
        return {}
    series = {}
    for key, names in (("rev", ["Total Revenue", "Operating Revenue"]), ("eps_d", ["Diluted EPS"]),
                       ("eps_b", ["Basic EPS"]), ("ni", ["Net Income", "Net Income Common Stockholders"]),
                       ("gp", ["Gross Profit"]), ("oi", ["Operating Income"])):
        series[key] = (grab(qdf, names), grab(adf, names))
    if not series["rev"][0] and not series["eps_d"][0]:
        return None
    return _assemble(series, set(), source="Yahoo Finance income statement")


def _fill_adjusted_eps(fin, ed, history=None):
    """Attach Yahoo's reported (usually ADJUSTED) EPS to every quarter, plus the same quarter a year
    earlier, so the table can show real numbers even when the statement source is short.
    Also adds quarters that have been reported but aren't in the statements yet (Yahoo statements lag).
    Returns True if anything was filled."""
    reps = []
    if ed is not None and isinstance(ed, pd.DataFrame) and not ed.empty and "Reported EPS" in ed.columns:
        for idx, row in ed.iterrows():
            v = _num(row.get("Reported EPS"))
            if v is not None:
                ts = pd.Timestamp(idx)
                reps.append((ts.tz_localize(None) if ts.tzinfo else ts, v))

    def reported_for(qend):
        # the report published 10-100 days after a quarter ends belongs to that quarter
        hits = [v for d, v in reps if qend + pd.Timedelta(days=10) <= d <= qend + pd.Timedelta(days=100)]
        return hits[0] if hits else None
    hist = {str(h.get("quarter")): _num(h.get("epsActual")) for h in (history or []) if h.get("quarter")}
    filled = False
    qs = fin.setdefault("quarters", [])
    newest = max((q["end"] for q in qs), default="")
    for qend, eps in sorted(hist.items()):
        if eps is not None and qend > newest and not any(q["end"] == qend for q in qs):
            qs.append({"end": qend, "revenue": None, "rev_yoy": None, "eps_diluted": None, "eps_yoy": None,
                       "eps_basic": None, "from_report": True})
            filled = True
    qs.sort(key=lambda q: q["end"], reverse=True)
    for q in qs:
        end = pd.Timestamp(q["end"])
        now = hist.get(q["end"]) if hist.get(q["end"]) is not None else reported_for(end)
        ago = reported_for(end - pd.Timedelta(days=364))
        if ago is None:
            # earnings_history uses the exact quarter-end date
            ago = next((v for k, v in hist.items() if v is not None and
                        330 <= (end - pd.Timestamp(k)).days <= 400), None)
        if now is not None:
            q["eps_adj"] = now
            filled = True
        if ago is not None:
            q["eps_adj_prior"] = ago
            if now is not None:
                q["eps_adj_yoy"] = _pct(now, ago)
    return filled


def yahoo_bundle(ticker, limiter):
    errors = []
    t = yf.Ticker(ticker)
    info = _yget(limiter, lambda: t.info, errors, "quote/info") or {}
    out = {"errors": errors}
    out["profile"] = {k: info.get(k) for k in (
        "longName", "shortName", "sector", "industry", "marketCap", "currentPrice", "regularMarketPrice",
        "fiftyTwoWeekHigh", "fiftyTwoWeekLow", "averageVolume", "floatShares", "sharesOutstanding",
        "sharesShort", "sharesShortPriorMonth", "shortRatio", "shortPercentOfFloat", "dateShortInterest",
        "heldPercentInstitutions", "heldPercentInsiders", "recommendationKey", "recommendationMean",
        "numberOfAnalystOpinions", "targetMeanPrice", "targetHighPrice", "targetLowPrice",
        "earningsQuarterlyGrowth", "revenueGrowth", "grossMargins", "operatingMargins",
        "firstTradeDateEpochUtc", "website", "longBusinessSummary", "exchange")}
    ets = info.get("earningsTimestampStart") or info.get("earningsTimestamp")
    out["profile"]["next_earnings"] = datetime.fromtimestamp(ets).strftime("%Y-%m-%d") if ets else None

    out["earnings_history"] = _df_records(_yget(limiter, lambda: t.earnings_history, errors, "earnings history"), "quarter")
    out["earnings_estimate"] = _df_records(_yget(limiter, lambda: t.earnings_estimate, errors, "EPS estimates"), "period")
    def cached(fn, label):          # these reuse the earnings-trend response already fetched above
        try:
            return fn() if out["earnings_estimate"] else None
        except Exception as e:  # noqa
            errors.append(f"{label}: {str(e)[:100]}")
            return None
    out["revenue_estimate"] = _df_records(cached(lambda: t.revenue_estimate, "revenue estimates"), "period")
    out["eps_trend"] = _df_records(cached(lambda: t.eps_trend, "EPS trend"), "period")
    out["eps_revisions"] = _df_records(cached(lambda: t.eps_revisions, "EPS revisions"), "period")
    out["price_targets"] = {k: _jsonable(v) for k, v in
                            (_yget(limiter, lambda: t.analyst_price_targets, errors, "price targets") or {}).items()}
    ud = _yget(limiter, lambda: t.upgrades_downgrades, errors, "upgrades/downgrades")
    if isinstance(ud, pd.DataFrame) and not ud.empty:
        ud = ud.sort_index(ascending=False)
        ud = ud[ud.index >= pd.Timestamp.today() - pd.Timedelta(days=365)]
    out["upgrades"] = _df_records(ud, "date")[:60]
    out["institutions"] = _df_records(_yget(limiter, lambda: t.institutional_holders, errors, "institutional holders"), "i")[:10]
    out["insiders"] = _df_records(_yget(limiter, lambda: t.insider_transactions, errors, "insider transactions"), "i")[:15]
    news = _yget(limiter, lambda: t.get_news(count=20), errors, "news") or []
    out["news"] = [_norm_news(n) for n in news if _norm_news(n)]
    out["_ticker"] = t
    return out


def _norm_news(n):
    """yfinance news comes in two shapes depending on version; normalise to {title,url,source,date}."""
    try:
        c = n.get("content") or {}
        if c:
            url = (c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url")
            return {"title": c.get("title"), "url": url, "source": (c.get("provider") or {}).get("displayName"),
                    "date": (c.get("pubDate") or "")[:10], "summary": (c.get("summary") or "")[:300]}
        if n.get("title"):
            ts = n.get("providerPublishTime")
            return {"title": n["title"], "url": n.get("link"), "source": n.get("publisher"),
                    "date": datetime.fromtimestamp(ts).strftime("%Y-%m-%d") if ts else "", "summary": ""}
    except Exception:  # noqa
        return None
    return None




TAGS = [
    ("earnings beat", r"\bbeat|tops|surpass|exceed|record (revenue|quarter|sales)|blowout|strong (results|quarter)"),
    ("guidance raised", r"rais(es|ed|ing) (its )?(full[- ]year |fy|annual )?(guidance|outlook|forecast)|boosts? (guidance|outlook)|hikes? (guidance|outlook)"),
    ("earnings", r"earnings|results|quarter|q[1-4]\b|revenue"),
    ("FDA / trial", r"\bfda\b|approval|phase [123]|clinical|trial|breakthrough designation|pdufa"),
    ("contract / deal", r"contract|award|order|agreement|partnership|collaborat|deal with|selected by"),
    ("M&A", r"acquir|merger|to buy|buyout|takeover|tender offer"),
    ("analyst", r"upgrade|price target|initiat|outperform|overweight|buy rating"),
    ("product", r"launch|unveil|new product|introduc"),
    ("negative", r"downgrade|offering|dilut|miss(es|ed)?\b|cuts? (guidance|outlook)|lawsuit|investigation|probe|recall|delist|short report|halt"),
]


def tag_headline(title):
    t = (title or "").lower()
    return [name for name, rx in TAGS if re.search(rx, t)]


def build_links(ticker, exchange=None):
    t, tl = ticker.upper(), ticker.lower()
    dot = t.replace("-", ".")
    ex = {"NMS": "NASDAQ", "NGM": "NASDAQ", "NCM": "NASDAQ", "NASDAQ": "NASDAQ", "NYQ": "NYSE", "NYSE": "NYSE",
          "ASE": "NYSEAMERICAN", "PCX": "NYSEARCA"}.get((exchange or "").upper())
    g = lambda q: "https://www.google.com/search?q=" + requests.utils.quote(q)
    return {
        "financials": [("stockanalysis.com: quarterly income statement", f"https://stockanalysis.com/stocks/{tl}/financials/?p=quarterly"),
                       ("stockanalysis.com: annual", f"https://stockanalysis.com/stocks/{tl}/financials/"),
                       ("Yahoo: financials", f"https://finance.yahoo.com/quote/{t}/financials/")],
        "estimates": [("Earnings Whispers: EPS details", f"https://www.earningswhispers.com/epsdetails/{tl}"),
                      ("Yahoo: analysis (estimates, revisions)", f"https://finance.yahoo.com/quote/{t}/analysis/"),
                      ("Nasdaq: earnings & surprise history", f"https://www.nasdaq.com/market-activity/stocks/{tl}/earnings"),
                      ("Zacks: estimates", f"https://www.zacks.com/stock/quote/{dot}/detailed-earning-estimates")],
        "catalysts": [("Yahoo: news & press releases", f"https://finance.yahoo.com/quote/{t}/press-releases/"),
                      ("Google News", g(f"{t} stock news") + "&tbm=nws"),
                      ("Business Wire / GlobeNewswire search", g(f"{t} site:businesswire.com OR site:globenewswire.com OR site:prnewswire.com"))],
        "ownership": [("Nasdaq: short interest history", f"https://www.nasdaq.com/market-activity/stocks/{tl}/short-interest"),
                      ("Nasdaq: institutional holdings", f"https://www.nasdaq.com/market-activity/stocks/{tl}/institutional-holdings"),
                      ("OpenInsider: insider buys/sells", f"http://openinsider.com/screener?s={dot}"),
                      ("Yahoo: holders", f"https://finance.yahoo.com/quote/{t}/holders/")],
        "analysts": [("MarketBeat: price targets & ratings",
                      f"https://www.marketbeat.com/stocks/{ex}/{dot}/price-target/" if ex else g(f"marketbeat {t} price target")),
                     ("Yahoo: upgrades & downgrades", f"https://finance.yahoo.com/quote/{t}/analysis/"),
                     ("Benzinga: analyst ratings", f"https://www.benzinga.com/quote/{dot}/analyst-ratings")],
        "chart": [("TradingView", f"https://www.tradingview.com/chart/?symbol={dot}")],
    }


# ====================================================================== #
#  Orchestration
# ====================================================================== #
def research(ticker, limiter, prices_df=None, ipo_year=None):
    ticker = ticker.upper().strip()
    if MOCK:
        return _mock(ticker, prices_df, ipo_year)
    res = {"ticker": ticker, "generated": datetime.now().isoformat(timespec="seconds"), "errors": [],
           "ipo_year": ipo_year}

    fin = None
    if filings.IDENTITY and markets.CUR_ID == "us":      # 1) as filed with the SEC, through edgartools: more quarters than Yahoo carries
        try:
            got = filings.filed_financials(ticker)
            if got and len(got[0]["rev"][0]) >= 4:
                fin = _assemble(got[0], got[1], source="SEC filings via edgartools", name=got[2])
        except Exception as e:  # noqa: not installed, a ticker the SEC does not know, no connection: Yahoo below
            res["errors"].append(f"SEC filings (edgartools): {type(e).__name__}: {str(e)[:160]}")

    # 2) Yahoo bundle
    yb = yahoo_bundle(ticker, limiter)
    res["errors"] += yb.pop("errors", [])
    t = yb.pop("_ticker")
    if fin is None:
        fin = yahoo_statements(t, limiter, res["errors"])
    if fin:
        # adjusted EPS (what analysts compare against) for every quarter, from Yahoo's earnings reports
        ed = _yget(limiter, lambda: t.get_earnings_dates(limit=28), res["errors"], "earnings dates")
        if _fill_adjusted_eps(fin, ed, yb["earnings_history"]):
            fin["source"] += " · adjusted EPS: Yahoo earnings reports"
    res["financials"] = fin or {"quarters": [], "annual": [], "source": None}
    res["profile"] = yb["profile"]

    # 3) estimates
    hist = yb["earnings_history"]
    rev30 = {"up": None, "down": None}
    for r in yb["eps_revisions"]:
        if r.get("period") in ("0q", "+1q"):
            for k, v in r.items():
                kl = k.lower()
                if "up" in kl and "30" in kl:
                    rev30["up"] = (rev30["up"] or 0) + (_num(v) or 0)
                if "down" in kl and "30" in kl:
                    rev30["down"] = (rev30["down"] or 0) + (_num(v) or 0)
    res["estimates"] = {"history": hist, "eps": yb["earnings_estimate"], "revenue": yb["revenue_estimate"],
                        "trend": yb["eps_trend"], "revisions": yb["eps_revisions"],
                        "revisions_up_30d": rev30["up"], "revisions_down_30d": rev30["down"],
                        "next_earnings": yb["profile"].get("next_earnings")}

    # 4) price context: the gap after the last earnings report
    res["price"] = _price_context(prices_df, hist)

    # 6) analysts: upgrades + price-target raises (since the last earnings date)
    last_earn = res["price"].get("last_earnings_date")
    ups = yb["upgrades"]
    raises = [u for u in ups if str(u.get("priceTargetAction", "")).lower().startswith("rais")]
    since = [u for u in raises if last_earn and str(u.get("date", "")) >= last_earn]
    res["analysts"] = {"actions": ups, "price_targets": yb["price_targets"],
                       "pt_raises_90d": sum(1 for u in raises if str(u.get("date", "")) >=
                                            (date.today() - timedelta(days=90)).isoformat()),
                       "pt_raises_since_earnings": len(since) if last_earn else None,
                       "upgrades_90d": sum(1 for u in ups if str(u.get("Action", "")).lower() == "up" and
                                           str(u.get("date", "")) >= (date.today() - timedelta(days=90)).isoformat())}

    # 7) ownership / short
    p = yb["profile"]
    res["ownership"] = {"short_pct_float": p.get("shortPercentOfFloat"), "short_ratio": p.get("shortRatio"),
                        "shares_short": p.get("sharesShort"), "shares_short_prior": p.get("sharesShortPriorMonth"),
                        "float": p.get("floatShares"), "shares_out": p.get("sharesOutstanding"),
                        "inst_pct": p.get("heldPercentInstitutions"), "insider_pct": p.get("heldPercentInsiders"),
                        "institutions": yb["institutions"], "insiders": yb["insiders"]}

    # 8) catalysts: merged, tagged headlines
    seen, news = set(), []
    for n in yb["news"]:
        key = re.sub(r"\W+", "", (n.get("title") or "").lower())[:80]
        if not key or key in seen:
            continue
        seen.add(key)
        n["tags"] = tag_headline(n["title"])
        news.append(n)
    res["catalysts"] = news[:40]
    res["links"] = build_links(ticker, yb["profile"].get("exchange"))
    res["sources"] = {
        "financials": res["financials"].get("source"),
        "estimates": "Yahoo Finance (earnings history, estimates, revisions)" if (hist or yb["earnings_estimate"]) else None,
        "catalysts": "Yahoo Finance news" if yb["news"] else None,
        "ownership": "Yahoo Finance (short interest, holders, insiders)",
        "analysts": "Yahoo Finance upgrades/downgrades" if ups else None,
        "price": "Daily prices from Yahoo (your scan cache, or fetched for this search)" if res["price"] else None,
    }
    return res


def _price_context(df, hist):
    out = {}
    if df is None or len(df) < 70:
        return out
    c, o = df["Close"].values, df["Open"].values
    out["price"] = round(float(c[-1]), 2)
    # last earnings date from Yahoo history (quarter end) -> the first big gap within 60 days after it
    last_q = None
    for h in hist or []:
        q = h.get("quarter")
        if q:
            last_q = q if (last_q is None or q > last_q) else last_q
    idx = df.index
    start = 0
    if last_q:
        try:
            qd = pd.Timestamp(last_q)
            start = max(1, int(idx.searchsorted(qd)))
        except Exception:  # noqa
            start = 0
    best = None
    for j in range(max(1, start), min(len(c), start + 70 if start else len(c))):
        g = (o[j] / c[j - 1] - 1) * 100
        if best is None or abs(g) > abs(best[1]):
            best = (j, g)
    if best and abs(best[1]) >= 3:
        j, g = best
        out["last_gap"] = round(float(g), 1)
        out["last_gap_date"] = idx[j].strftime("%Y-%m-%d")
        out["last_earnings_date"] = out["last_gap_date"] if start else None
        out["since_gap"] = round(float((c[-1] / c[j] - 1) * 100), 1)
    return out


# ====================================================================== #
#  Mock (SCANNER_MOCK=1)
# ====================================================================== #
def _mock(ticker, df, ipo_year):
    import random
    rnd = random.Random(ticker)
    qs, base_rev, base_eps = [], rnd.uniform(50e6, 2e9), rnd.uniform(0.05, 2)
    end = date.today().replace(day=1) - timedelta(days=10)
    g = [rnd.uniform(-0.05, 0.25) for _ in range(16)]
    revs, epss = [], []
    r, e = base_rev, base_eps
    for i in range(16):
        r *= 1 + g[i]
        e *= 1 + g[i] * 2.2
        revs.append(r)
        epss.append(e)
    quarters = []
    for i in range(12):
        k = 15 - i
        qend = (end - timedelta(days=91 * i)).isoformat()
        quarters.append({"end": qend, "revenue": revs[k], "rev_yoy": _pct(revs[k], revs[k - 4]),
                         "eps_diluted": round(epss[k], 2), "eps_yoy": _pct(epss[k], epss[k - 4]),
                         "eps_basic": round(epss[k] * 1.03, 2), "net_income": revs[k] * 0.12,
                         "ni_yoy": _pct(revs[k], revs[k - 4]), "gross_margin": rnd.uniform(35, 70),
                         "op_margin": rnd.uniform(5, 30), "eps_derived": i % 4 == 0})
    annual = [{"end": (end - timedelta(days=365 * i)).isoformat(), "revenue": sum(revs[12 - 4 * i:16 - 4 * i]),
               "rev_yoy": rnd.uniform(5, 60), "eps_diluted": round(sum(epss[12 - 4 * i:16 - 4 * i]), 2),
               "eps_yoy": rnd.uniform(-10, 120), "net_income": None} for i in range(3)]
    res = {"ticker": ticker, "generated": datetime.now().isoformat(timespec="seconds"), "errors": [],
           "ipo_year": ipo_year or rnd.randint(2010, 2024),
           "financials": {"source": "DEMO DATA", "currency": "USD", "quarters": quarters, "annual": annual},
           "profile": {"longName": f"{ticker} Holdings", "sector": "Technology", "industry": "Software",
                       "marketCap": rnd.uniform(3e8, 4e10), "shortRatio": round(rnd.uniform(1, 9), 1),
                       "shortPercentOfFloat": rnd.uniform(0.01, 0.25), "floatShares": rnd.uniform(2e7, 5e8),
                       "heldPercentInstitutions": rnd.uniform(0.2, 0.9), "heldPercentInsiders": rnd.uniform(0, 0.2),
                       "targetMeanPrice": 120, "recommendationKey": "buy", "next_earnings": "2026-11-05",
                       "longBusinessSummary": "Demo company description."},
           "estimates": {"history": [{"quarter": quarters[3 - i]["end"], "epsEstimate": quarters[3 - i]["eps_diluted"] * 0.9,
                                      "epsActual": quarters[3 - i]["eps_diluted"], "surprisePercent": rnd.uniform(-0.05, 0.3)}
                                     for i in range(4)],
                         "eps": [{"period": p, "avg": rnd.uniform(0.2, 3), "low": 0.1, "high": 3.5,
                                  "yearAgoEps": rnd.uniform(0.1, 2), "numberOfAnalysts": rnd.randint(3, 25),
                                  "growth": rnd.uniform(-0.1, 1.5)} for p in ("0q", "+1q", "0y", "+1y")],
                         "revenue": [{"period": p, "avg": rnd.uniform(1e8, 3e9), "growth": rnd.uniform(0, 0.8),
                                      "numberOfAnalysts": rnd.randint(3, 25)} for p in ("0q", "+1q", "0y", "+1y")],
                         "trend": [{"period": "0q", "current": 1.1, "7daysAgo": 1.05, "30daysAgo": 0.98, "90daysAgo": 0.9}],
                         "revisions": [], "revisions_up_30d": rnd.randint(0, 8), "revisions_down_30d": rnd.randint(0, 3),
                         "next_earnings": "2026-11-05"},
           "price": _price_context(df, []) if df is not None else {}}
    acts = []
    for i in range(8):
        d = (date.today() - timedelta(days=rnd.randint(1, 120))).isoformat()
        cur = rnd.uniform(50, 200)
        acts.append({"date": d, "Firm": rnd.choice(["Needham", "Piper Sandler", "Morgan Stanley", "Jefferies", "BofA"]),
                     "ToGrade": rnd.choice(["Buy", "Overweight", "Outperform", "Neutral"]), "FromGrade": "Neutral",
                     "Action": rnd.choice(["up", "main", "reit", "init"]),
                     "priceTargetAction": rnd.choice(["Raises", "Raises", "Maintains", "Lowers"]),
                     "currentPriceTarget": round(cur, 0), "priorPriceTarget": round(cur * 0.85, 0)})
    acts.sort(key=lambda a: a["date"], reverse=True)
    res["analysts"] = {"actions": acts, "price_targets": {"mean": 120, "high": 160, "low": 80, "current": 100},
                       "pt_raises_90d": sum(1 for a in acts if a["priceTargetAction"] == "Raises"),
                       "pt_raises_since_earnings": rnd.randint(0, 5), "upgrades_90d": 2}
    res["ownership"] = {"short_pct_float": res["profile"]["shortPercentOfFloat"], "short_ratio": res["profile"]["shortRatio"],
                        "shares_short": 4e6, "shares_short_prior": 3.5e6, "float": res["profile"]["floatShares"],
                        "shares_out": 1.1e8, "inst_pct": res["profile"]["heldPercentInstitutions"],
                        "insider_pct": res["profile"]["heldPercentInsiders"],
                        "institutions": [{"Holder": h, "pctHeld": rnd.uniform(0.01, 0.09), "Shares": rnd.randint(1_000_000, 9_000_000),
                                          "pctChange": rnd.uniform(-0.2, 0.4), "Date Reported": "2026-06-30"}
                                         for h in ("Vanguard", "BlackRock", "Fidelity", "State Street")],
                        "insiders": [{"Insider": "CEO", "Transaction": "Sale", "Shares": 10000, "Value": 1.2e6,
                                      "Start Date": "2026-09-01"}]}
    heads = ["{t} beats Q3 estimates, raises full-year guidance", "{t} awarded $250M defense contract",
             "Analyst upgrades {t} to Buy, raises price target", "{t} announces $300M stock offering",
             "{t} unveils new AI platform"]
    res["catalysts"] = [{"title": h.format(t=ticker), "url": None, "source": "Demo", "date": (date.today() - timedelta(days=i * 6)).isoformat(),
                         "tags": tag_headline(h.format(t=ticker))} for i, h in enumerate(heads)]
    res["links"] = build_links(ticker, "NMS")
    res["sources"] = {"financials": "DEMO DATA", "estimates": "DEMO DATA", "catalysts": "DEMO DATA",
                      "ownership": "DEMO DATA", "analysts": "DEMO DATA", "price": "DEMO DATA"}
    return res
