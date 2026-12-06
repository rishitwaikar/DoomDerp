"""Market-moving events calendar.

Macro release dates come from the official agency schedules (BLS, BEA, Census, the Fed, NYSE)
and are written in below. Mega-cap earnings dates are read
from Yahoo (1 request per stock, cached 24h).

All times are US Eastern. Agencies occasionally reschedule (e.g. a government shutdown), so each
event links to its official schedule page.
"""
import json
import os
import time
import zlib
from datetime import date, timedelta

from .ratelimit import RateLimited

MOCK = os.environ.get("SCANNER_MOCK") == "1"

SCHEDULE_VERIFIED = "2026-10-14"
SCHEDULE_THROUGH = "2027-12-31"

SRC = {
    "CPI": "https://www.bls.gov/schedule/news_release/cpi.htm",
    "PPI": "https://www.bls.gov/schedule/news_release/ppi.htm",
    "NFP": "https://www.bls.gov/schedule/news_release/empSit.htm",
    "JOLTS": "https://www.bls.gov/schedule/news_release/jolts.htm",
    "ECI": "https://www.bls.gov/schedule/2027/home.htm",
    "PCE": "https://www.bea.gov/news/schedule",
    "GDP": "https://www.bea.gov/news/schedule",
    "RETAIL": "https://www.census.gov/retail/release_schedule.html",
    "FOMC": "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm",
    "NYSE": "https://www.nyse.com/markets/hours-calendars",
}

INFO = {
    "CPI": ("Consumer Price Index", "high",
            "Headline and core inflation. The biggest scheduled mover for rate expectations: hot prints hit growth/momentum stocks hardest."),
    "PPI": ("Producer Price Index", "medium",
            "Wholesale inflation. Feeds into PCE estimates; moves markets most when CPI was a surprise."),
    "NFP": ("Jobs report (Employment Situation)", "high",
            "Non-farm payrolls, unemployment rate and wages. Released before the open; big gap risk."),
    "JOLTS": ("Job openings (JOLTS)", "medium", "Labor-demand gauge the Fed watches. 10:00 ET, during the session."),
    "ECI": ("Employment Cost Index", "medium", "Quarterly wage-cost inflation; a Fed favourite."),
    "PCE": ("PCE inflation (Personal Income & Outlays)", "high",
            "The Fed's preferred inflation measure, plus consumer spending."),
    "GDP": ("GDP", "medium", "Quarterly growth. The advance estimate moves markets most."),
    "RETAIL": ("Retail sales", "medium", "Consumer-spending health."),
    "FOMC": ("FOMC rate decision", "high",
             "Statement at 2:00 pm ET, press conference 2:30 pm. Expect volatility into the close; avoid new entries that afternoon."),
    "FOMC1": ("FOMC meeting begins", "low", "Two-day meeting starts; decision comes tomorrow."),
    "HOLIDAY": ("Market closed", "info", "NYSE and Nasdaq closed."),
    "EARLY": ("Early close 1:00 pm ET", "info", "Stocks close at 1:00 pm; thin volume."),
    "EARN": ("Earnings", "medium", "Mega-cap earnings can move the whole index."),
}

# ---------------------------------------------------------------- official schedules (ET)
# (date, time, code, label)
MACRO = [
    # ---- 2026 (remaining, from Oct)
    ("2026-10-14", "08:30", "CPI", "September CPI"),
    ("2026-10-15", "08:30", "PPI", "September PPI"),
    ("2026-10-29", "08:30", "GDP", "Q3 GDP (advance)"),
    ("2026-10-29", "08:30", "PCE", "September PCE"),
    ("2026-10-30", "08:30", "ECI", "Q3 Employment Cost Index"),
    ("2026-11-03", "10:00", "JOLTS", "September JOLTS"),
    ("2026-11-06", "08:30", "NFP", "October jobs report"),
    ("2026-11-10", "08:30", "CPI", "October CPI"),
    ("2026-11-13", "08:30", "PPI", "October PPI"),
    ("2026-11-17", "08:30", "RETAIL", "October retail sales"),
    ("2026-11-25", "08:30", "GDP", "Q3 GDP (second estimate)"),
    ("2026-11-25", "08:30", "PCE", "October PCE"),
    ("2026-12-01", "10:00", "JOLTS", "October JOLTS"),
    ("2026-12-04", "08:30", "NFP", "November jobs report"),
    ("2026-12-10", "08:30", "CPI", "November CPI"),
    ("2026-12-15", "08:30", "PPI", "November PPI"),
    ("2026-12-16", "08:30", "RETAIL", "November retail sales"),
    ("2026-12-23", "08:30", "GDP", "Q3 GDP (third estimate)"),
    ("2026-12-23", "08:30", "PCE", "November PCE"),
    # ---- 2027
    ("2027-01-08", "08:30", "NFP", "December jobs report"),
    ("2027-01-13", "08:30", "CPI", "December CPI"),
    ("2027-01-14", "08:30", "PPI", "December PPI"),
    ("2027-01-28", "08:30", "GDP", "Q4 GDP (advance)"),
    ("2027-01-28", "08:30", "PCE", "December PCE"),
    ("2027-01-29", "08:30", "ECI", "Q4 Employment Cost Index"),
    ("2027-02-05", "08:30", "NFP", "January jobs report"),
    ("2027-02-11", "08:30", "CPI", "January CPI"),
    ("2027-02-12", "08:30", "PPI", "January PPI"),
    ("2027-02-25", "08:30", "GDP", "Q4 GDP (second estimate)"),
    ("2027-02-25", "08:30", "PCE", "January PCE"),
    ("2027-03-05", "08:30", "NFP", "February jobs report"),
    ("2027-03-10", "08:30", "CPI", "February CPI"),
    ("2027-03-12", "08:30", "PPI", "February PPI"),
    ("2027-03-31", "08:30", "GDP", "Q4 GDP (third estimate)"),
    ("2027-03-31", "08:30", "PCE", "February PCE"),
    ("2027-04-02", "08:30", "NFP", "March jobs report"),
    ("2027-04-13", "08:30", "CPI", "March CPI"),
    ("2027-04-14", "08:30", "PPI", "March PPI"),
    ("2027-04-29", "08:30", "GDP", "Q1 GDP (advance)"),
    ("2027-04-29", "08:30", "PCE", "March PCE"),
    ("2027-04-30", "08:30", "ECI", "Q1 Employment Cost Index"),
    ("2027-05-07", "08:30", "NFP", "April jobs report"),
    ("2027-05-12", "08:30", "CPI", "April CPI"),
    ("2027-05-13", "08:30", "PPI", "April PPI"),
    ("2027-05-27", "08:30", "GDP", "Q1 GDP (second estimate)"),
    ("2027-05-27", "08:30", "PCE", "April PCE"),
    ("2027-06-04", "08:30", "NFP", "May jobs report"),
    ("2027-06-10", "08:30", "CPI", "May CPI"),
    ("2027-06-11", "08:30", "PPI", "May PPI"),
    ("2027-06-25", "08:30", "GDP", "Q1 GDP (third estimate)"),
    ("2027-06-25", "08:30", "PCE", "May PCE"),
    ("2027-07-02", "08:30", "NFP", "June jobs report"),
    ("2027-07-14", "08:30", "CPI", "June CPI"),
    ("2027-07-15", "08:30", "PPI", "June PPI"),
    ("2027-07-29", "08:30", "GDP", "Q2 GDP (advance)"),
    ("2027-07-29", "08:30", "PCE", "June PCE"),
    ("2027-07-30", "08:30", "ECI", "Q2 Employment Cost Index"),
    ("2027-08-06", "08:30", "NFP", "July jobs report"),
    ("2027-08-10", "08:30", "PPI", "July PPI"),
    ("2027-08-11", "08:30", "CPI", "July CPI"),
    ("2027-08-25", "08:30", "GDP", "Q2 GDP (second estimate)"),
    ("2027-08-25", "08:30", "PCE", "July PCE"),
    ("2027-09-03", "08:30", "NFP", "August jobs report"),
    ("2027-09-10", "08:30", "PPI", "August PPI"),
    ("2027-09-14", "08:30", "CPI", "August CPI"),
    ("2027-09-30", "08:30", "GDP", "Q2 GDP (third estimate)"),
    ("2027-09-30", "08:30", "PCE", "August PCE"),
    ("2027-10-08", "08:30", "NFP", "September jobs report"),
    ("2027-10-14", "08:30", "CPI", "September CPI"),
    ("2027-10-15", "08:30", "PPI", "September PPI"),
    ("2027-10-28", "08:30", "GDP", "Q3 GDP (advance)"),
    ("2027-10-28", "08:30", "PCE", "September PCE"),
    ("2027-10-29", "08:30", "ECI", "Q3 Employment Cost Index"),
    ("2027-11-05", "08:30", "NFP", "October jobs report"),
    ("2027-11-10", "08:30", "CPI", "October CPI"),
    ("2027-11-12", "08:30", "PPI", "October PPI"),
    ("2027-11-24", "08:30", "GDP", "Q3 GDP (second estimate)"),
    ("2027-11-24", "08:30", "PCE", "October PCE"),
    ("2027-12-03", "08:30", "NFP", "November jobs report"),
    ("2027-12-10", "08:30", "CPI", "November CPI"),
    ("2027-12-15", "08:30", "PPI", "November PPI"),
    ("2027-12-22", "08:30", "GDP", "Q3 GDP (third estimate)"),
    ("2027-12-22", "08:30", "PCE", "November PCE"),
]

# FOMC: (day 1, day 2, has Summary of Economic Projections / dot plot)
FOMC = [
    ("2026-01-27", "2026-01-28", False), ("2026-03-17", "2026-03-18", True),
    ("2026-04-28", "2026-04-29", False), ("2026-06-16", "2026-06-17", True),
    ("2026-07-28", "2026-07-29", False), ("2026-09-15", "2026-09-16", True),
    ("2026-10-27", "2026-10-28", False), ("2026-12-08", "2026-12-09", True),
    ("2027-01-26", "2027-01-27", False), ("2027-03-16", "2027-03-17", True),
    ("2027-04-27", "2027-04-28", False), ("2027-06-08", "2027-06-09", True),
    ("2027-07-27", "2027-07-28", False), ("2027-09-14", "2027-09-15", True),
    ("2027-10-26", "2027-10-27", False), ("2027-12-07", "2027-12-08", True),
]

HOLIDAYS = {
    "2026-01-01": "New Year's Day", "2026-01-19": "Martin Luther King Jr. Day", "2026-02-16": "Washington's Birthday",
    "2026-04-03": "Good Friday", "2026-05-25": "Memorial Day", "2026-06-19": "Juneteenth",
    "2026-07-03": "Independence Day (observed)", "2026-09-07": "Labor Day", "2026-11-26": "Thanksgiving",
    "2026-12-25": "Christmas",
    "2027-01-01": "New Year's Day", "2027-01-18": "Martin Luther King Jr. Day", "2027-02-15": "Washington's Birthday",
    "2027-03-26": "Good Friday", "2027-05-31": "Memorial Day", "2027-06-18": "Juneteenth (observed)",
    "2027-07-05": "Independence Day (observed)", "2027-09-06": "Labor Day", "2027-11-25": "Thanksgiving",
    "2027-12-24": "Christmas (observed)",
}
EARLY_CLOSES = {"2026-11-27": "Day after Thanksgiving", "2026-12-24": "Christmas Eve",
                "2027-11-26": "Day after Thanksgiving"}

MEGACAPS = ["NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "AVGO", "TSLA", "NFLX", "JPM", "ORCL", "AMD"]


# ---------------------------------------------------------------- mega-cap earnings (Yahoo)
def _earn_cache(data_dir):
    return os.path.join(data_dir, "events_earnings.json")


def megacap_earnings(limiter, data_dir, refresh=False):
    """{ticker: {"date": "YYYY-MM-DD", "name": str}} - cached 24h, 1 Yahoo request per stock."""
    path = _earn_cache(data_dir)
    cache = {}
    if os.path.exists(path):
        try:
            with open(path) as f:
                cache = json.load(f)
        except Exception:  # noqa
            cache = {}
    if not refresh and cache.get("ts") and time.time() - cache["ts"] < 24 * 3600:
        return cache.get("data", {}), cache.get("errors", [])
    data, errors = {}, []
    if MOCK:
        today = date.today()
        for t in MEGACAPS:
            data[t] = {"date": (today + timedelta(days=zlib.crc32(t.encode()) % 40 + 1)).isoformat()}
    else:
        import yfinance as yf
        from .ratelimit import looks_rate_limited
        for t in MEGACAPS:
            limiter.acquire()
            try:
                cal = yf.Ticker(t).calendar or {}
                limiter.success()
                ds = cal.get("Earnings Date") or []
                ds = [d for d in ds if d]
                if ds:
                    data[t] = {"date": str(min(ds))[:10]}
            except RateLimited:
                raise
            except Exception as e:  # noqa
                if looks_rate_limited(e):
                    limiter.throttled()
                errors.append(f"{t}: {str(e)[:80]}")
    if data or not cache.get("data"):
        with open(path, "w") as f:
            json.dump({"ts": time.time(), "data": data, "errors": errors}, f)
    else:
        data = cache.get("data", {})
    return data, errors


# ---------------------------------------------------------------- build
def _ev(d, tm, code, label, **kw):
    name, impact, note = INFO[code]
    e = {"date": d if isinstance(d, str) else d.isoformat(), "time": tm, "code": code, "type": name,
         "label": label, "impact": impact, "note": note,
         "src": SRC.get(code) or SRC.get({"FOMC1": "FOMC", "HOLIDAY": "NYSE", "EARLY": "NYSE"}.get(code, ""), "")}
    e.update(kw)
    return e


def calendar(start=None, end=None, earnings=None):
    start = start or (date.today() - timedelta(days=7))
    end = end or (date.today() + timedelta(days=120))
    s, e_ = start.isoformat(), end.isoformat()
    out = []
    for d, tm, code, label in MACRO:
        if s <= d <= e_:
            out.append(_ev(d, tm, code, label))
    for d1, d2, sep in FOMC:
        if s <= d2 <= e_:
            out.append(_ev(d2, "14:00", "FOMC", "FOMC decision + press conference" + (" (dot plot)" if sep else ""),
                           sep=sep))
        if s <= d1 <= e_:
            out.append(_ev(d1, "", "FOMC1", "FOMC meeting day 1"))
    for d, why in HOLIDAYS.items():
        if s <= d <= e_:
            out.append(_ev(d, "", "HOLIDAY", f"Market closed: {why}"))
    for d, why in EARLY_CLOSES.items():
        if s <= d <= e_:
            out.append(_ev(d, "13:00", "EARLY", f"Early close 1 pm: {why}"))
    for t, v in (earnings or {}).items():
        d = v.get("date")
        if d and s <= d <= e_:
            out.append(_ev(d, "", "EARN", f"{t} earnings", ticker=t, impact="high" if t in MEGACAPS[:7] else "medium"))
    order = {"high": 0, "medium": 1, "low": 2, "info": 3}
    out.sort(key=lambda x: (x["date"], x["time"] or "99", order.get(x["impact"], 9)))
    return {"events": out, "verified": SCHEDULE_VERIFIED, "through": SCHEDULE_THROUGH,
            "warning": None if e_ <= SCHEDULE_THROUGH else
            f"Official macro dates are loaded through {SCHEDULE_THROUGH}; update scanner/events.py after that."}
