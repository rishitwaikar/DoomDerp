"""Outside series: dated numbers from the world beyond prices, kept one value a day so a rule can be tested on them.

Every series is a small file  data/bot/lab/series/<name>.csv  with lines  YYYY-MM-DD,value . Three things write there:

  the daily log     once a day the app asks a few free public feeds what happened and adds a line to each series
                    (ships through the world's chokepoints, aircraft in the air, strong earthquakes, news volume)
  you or an agent   drop a CSV of your own in that folder: it shows up on the Flows tab and can be used at once
  the app itself    "moon" is worked out, not stored

DoomBot's rule "Follow an outside series" (scanner/bots.py) turns any of them into a signal, and DoomBT then says whether
the link to prices is more than chance. Most such links are chance: test a hundred series and a few will look good.

Feeds (no key for any of them; each fails on its own and says why on the Flows tab):
  IMF PortWatch      daily ship transits through 28 chokepoints since 2019 (portwatch.imf.org, updated weekly)
  OpenSky Network    aircraft in the air right now, in total and by country of registration (opensky-network.org;
                     their terms allow research and non-commercial use)
  USGS               earthquakes of magnitude 4.5 and above (earthquake.usgs.gov, public domain)
  GDELT DOC 2.0      share of the world's online news that matches a search of yours (gdeltproject.org; about 3 months back)
  US Treasury TIC    who abroad holds US Treasuries, by country, monthly (ticdata.treasury.gov, public domain)
  IMF IRFCL          official gold reserves of every reporting country, monthly (api.imf.org; IMF terms: free with attribution)
  CFTC               what speculators hold in futures on gold, oil, currencies, bonds and grains, weekly (publicreporting.cftc.gov)

Every series is stored on the day it describes, with the days it took to be published kept beside it (`lag`): a rule that
trades on a series (bots.weights_outside) only sees a number once it had actually come out.
layers() turns the newest numbers into arrows and labels for the globe on the Flows tab.
"""
import csv
import io
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import pandas as pd

from . import sources

DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "bot", "lab", "series")
NAME = re.compile(r"[a-z0-9_]{1,40}")
MAX_BYTES, MAX_ROWS, MAX_NEWS = 2_000_000, 20_000, 12
PORTWATCH = "https://hub.arcgis.com/api/download/v1/items/3da2b9ca97684916b75c4013f95d18ab/csv?layers=0"      # IMF PortWatch, Daily Chokepoints Data
OPENSKY = "https://opensky-network.org/api/states/all"
USGS = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_month.geojson"
GDELT = "https://api.gdeltproject.org/api/v2/doc/doc?"
NEWS = {"sanctions": "sanctions", "tariffs": "tariffs", "strikes": "(strike OR walkout) workers"}       # starter searches; yours are kept in series.json
TIC = "https://ticdata.treasury.gov/resource-center/data-chart-center/tic/Documents/slt_table5.txt"
IMF_GOLD = "https://api.imf.org/external/sdmx/2.1/data/IMF.STA,IRFCL/.IRFCLDT1_IRFCL56V_FTO.S1XS1311.M?startPeriod=2015"       # official gold, fine troy ounces, monthly
CFTC = "https://publicreporting.cftc.gov/resource/6dca-aqww.json?"                                 # Commitments of Traders, legacy, futures only
OZ_T = 32150.7466                                    # troy ounces in a tonne
# iso3: (name, latitude, longitude of the capital or financial centre, the word the Treasury's table knows it by)
PLACE = {"USA": ("United States", 38.9, -77.0, ""), "JPN": ("Japan", 35.7, 139.7, "japan"), "CHN": ("China", 39.9, 116.4, "china"), "GBR": ("United Kingdom", 51.5, -0.1, "united kingdom"),
         "LUX": ("Luxembourg", 49.6, 6.1, "luxembourg"), "CYM": ("Cayman Islands", 19.3, -81.4, "cayman"), "CAN": ("Canada", 45.4, -75.7, "canada"), "BEL": ("Belgium", 50.8, 4.4, "belgium"),
         "IRL": ("Ireland", 53.3, -6.3, "ireland"), "FRA": ("France", 48.9, 2.3, "france"), "CHE": ("Switzerland", 46.9, 7.4, "switzerland"), "TWN": ("Taiwan", 25.0, 121.5, "taiwan"),
         "HKG": ("Hong Kong", 22.3, 114.2, "hong kong"), "SGP": ("Singapore", 1.3, 103.8, "singapore"), "IND": ("India", 28.6, 77.2, "india"), "BRA": ("Brazil", -15.8, -47.9, "brazil"),
         "NOR": ("Norway", 59.9, 10.7, "norway"), "SAU": ("Saudi Arabia", 24.7, 46.7, "saudi"), "KOR": ("South Korea", 37.6, 127.0, "korea"), "DEU": ("Germany", 52.5, 13.4, "germany"),
         "ARE": ("United Arab Emirates", 24.5, 54.4, "emirates"), "MEX": ("Mexico", 19.4, -99.1, "mexico"), "AUS": ("Australia", -35.3, 149.1, "australia"), "NLD": ("Netherlands", 52.4, 4.9, "netherlands"),
         "THA": ("Thailand", 13.8, 100.5, "thailand"), "ISR": ("Israel", 31.8, 35.2, "israel"), "KWT": ("Kuwait", 29.4, 48.0, "kuwait"), "POL": ("Poland", 52.2, 21.0, "poland"),
         "ITA": ("Italy", 41.9, 12.5, "italy"), "ESP": ("Spain", 40.4, -3.7, "spain"), "SWE": ("Sweden", 59.3, 18.1, "sweden"), "PHL": ("Philippines", 14.6, 121.0, "philippines"),
         "RUS": ("Russia", 55.8, 37.6, "russia"), "TUR": ("Turkey", 39.9, 32.9, "turkey"), "KAZ": ("Kazakhstan", 51.2, 71.4, "kazakhstan"), "UZB": ("Uzbekistan", 41.3, 69.3, "uzbekistan"),
         "CZE": ("Czechia", 50.1, 14.4, "czech"), "HUN": ("Hungary", 47.5, 19.0, "hungary"), "QAT": ("Qatar", 25.3, 51.5, "qatar"), "IRQ": ("Iraq", 33.3, 44.4, "iraq"),
         "EGY": ("Egypt", 30.0, 31.2, "egypt"), "ZAF": ("South Africa", -25.7, 28.2, "south africa"), "IDN": ("Indonesia", -6.2, 106.8, "indonesia"), "VNM": ("Vietnam", 21.0, 105.8, "vietnam"),
         "COL": ("Colombia", 4.7, -74.1, "colombia"), "CHL": ("Chile", -33.4, -70.7, "chile"), "PER": ("Peru", -12.0, -77.0, "peru"), "AZE": ("Azerbaijan", 40.4, 49.9, "azerbaijan")}
# CFTC contract code: (series name, what it is, where its label sits on the globe [lat, lon], the country its currency belongs to)
FUTURES = {"088691": ("gold", "Gold", (40.7, -74.0), None), "084691": ("silver", "Silver", (43.0, -76.0), None), "085692": ("copper", "Copper", (33.4, -112.0), None),
           "067651": ("oil", "Crude oil (WTI)", (36.0, -96.8), None), "023651": ("natgas", "Natural gas", (30.0, -92.1), None), "043602": ("us10y", "10-year Treasury notes", (38.9, -77.0), None),
           "13874A": ("sp500", "S&P 500", (41.9, -87.6), None), "001602": ("wheat", "Wheat", (38.5, -98.0), None), "002602": ("corn", "Corn", (42.0, -93.5), None), "005602": ("soybeans", "Soybeans", (40.0, -89.0), None),
           "099741": ("eur", "Euro", (50.1, 8.7), "EUR"), "097741": ("jpy", "Japanese yen", (35.7, 139.7), "JPY"), "096742": ("gbp", "British pound", (51.5, -0.1), "GBP"),
           "092741": ("chf", "Swiss franc", (46.9, 7.4), "CHF"), "090741": ("cad", "Canadian dollar", (45.4, -75.7), "CAD"), "232741": ("aud", "Australian dollar", (-35.3, 149.1), "AUD"),
           "095741": ("mxn", "Mexican peso", (19.4, -99.1), "MXN")}
CHOKE = {"hormuz": (26.6, 56.3), "suez": (30.5, 32.4), "mandeb": (12.6, 43.3), "malacca": (2.6, 101.3), "panama": (9.1, -79.7), "bosporus": (41.1, 29.05), "gibraltar": (35.95, -5.6),
         "good_hope": (-34.4, 18.5), "taiwan": (24.5, 119.5), "dover": (51.0, 1.5)}
BUILT = {"moon": {"title": "Moon: share of the disc lit (0 new, 1 full)", "source": "worked out"}}
_LOCK = threading.Lock()
_SEEN = {}


def _meta():
    try:
        with open(os.path.join(DIR, "series.json")) as f:
            m = json.load(f)
    except (OSError, ValueError, RecursionError):
        m = {}
    m = m if isinstance(m, dict) else {}
    for k, d in (("info", {}), ("feeds", {}), ("news", dict(NEWS))):
        if not isinstance(m.get(k), dict):
            m[k] = d
    return m


def _save_meta(m):
    os.makedirs(DIR, exist_ok=True)
    with open(os.path.join(DIR, "series.json.tmp"), "w") as f:
        json.dump(m, f)
    os.replace(os.path.join(DIR, "series.json.tmp"), os.path.join(DIR, "series.json"))


def moon(index):
    """Share of the moon's disc that is lit on each date: 0 at new moon, 1 at full. The mean month is 29.530588853 days from the new moon of 6 January 2000, 18:14 UTC."""
    days = (pd.DatetimeIndex(index) - pd.Timestamp("2000-01-06 18:14")) / pd.Timedelta(days=1)
    return pd.Series([(1 - math.cos(2 * math.pi * (d / 29.530588853 % 1))) / 2 for d in days], index=index)


def load(name):
    """One series as numbers by date, oldest first. Raises ValueError with a plain message when it is missing or not a clean CSV."""
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError("Pick an outside series first (the Flows tab lists them).")
    if name == "moon":
        return moon(pd.date_range("2000-01-01", datetime.now(timezone.utc).date(), freq="D"))
    path = os.path.join(DIR, name + ".csv")
    if os.path.islink(path) or not os.path.isfile(path) or os.path.getsize(path) > MAX_BYTES:        # the folder is open to agents: no links out of it, nothing huge
        raise ValueError(f"There is no outside series called {name}.")
    stamp = (os.path.getmtime(path), os.path.getsize(path))
    if _SEEN.get(path, (None,))[0] == stamp:         # the Flows tab reads every series every few seconds: parse a file once per change
        return _SEEN[path][1].copy()
    out = {}
    with open(path, newline="") as f:
        for i, row in enumerate(csv.reader(f)):
            if i >= MAX_ROWS:
                break
            try:
                v = float(row[1])
                if math.isfinite(v):
                    out[datetime.strptime(row[0].strip()[:10], "%Y-%m-%d")] = v
            except (ValueError, IndexError):
                continue                             # a header line, or a line that is not a date and a number
    if not out:
        raise ValueError(f"The series {name} has no usable lines: each must read YYYY-MM-DD,number.")
    _SEEN[path] = (stamp, pd.Series(out).sort_index())
    return _SEEN[path][1].copy()


def lag(name):
    """Days between the date a value of this series describes and the day it was published (0 when unknown, as for your own files)."""
    info = _meta()["info"].get(name)
    try:
        return max(0, min(120, int(info.get("lag") or 0))) if isinstance(info, dict) else 0
    except (TypeError, ValueError):
        return 0


def save(name, values, title="", source="", lag=0):
    """Add {date string: number} to a series (newer values replace older ones for the same day) and note what it is.
    `lag`: days it takes the source to publish a value, so a rule never uses one before it existed."""
    if not NAME.fullmatch(name) or name in BUILT:
        raise ValueError("A series name is lower-case letters, digits and _ only.")
    with _LOCK:
        try:
            old = load(name)
        except ValueError:
            old = pd.Series(dtype=float)
        new = pd.Series({datetime.strptime(str(d)[:10], "%Y-%m-%d"): float(v) for d, v in values.items() if v is not None and math.isfinite(float(v))}, dtype=float)
        s = new.combine_first(old).sort_index().iloc[-MAX_ROWS:]
        os.makedirs(DIR, exist_ok=True)
        path = os.path.join(DIR, name + ".csv")
        if os.path.islink(path):
            raise ValueError("That series file is a link: refused.")
        with open(path + ".tmp", "w", newline="") as f:
            csv.writer(f).writerows((d.strftime("%Y-%m-%d"), repr(float(v))) for d, v in s.items())
        os.replace(path + ".tmp", path)
        m = _meta()
        was = m["info"].get(name) if isinstance(m["info"].get(name), dict) else {}
        m["info"][name] = {"title": str(title or was.get("title") or "")[:120], "source": str(source or was.get("source") or "")[:60], "lag": int(lag or was.get("lag") or 0)}
        _save_meta(m)
    return len(s)


def names():
    """Every series there is, built-in ones first, with what the Flows tab shows about each."""
    m, out = _meta(), []
    try:
        files = sorted(f[:-4] for f in os.listdir(DIR) if f.endswith(".csv") and NAME.fullmatch(f[:-4]))
    except OSError:
        files = []
    for n in list(BUILT) + files[:500]:
        try:
            s = load(n)
        except ValueError:
            continue
        if n in BUILT:
            s = s.iloc[-400:]
        tail = s.iloc[-120:]
        base = float(s.iloc[-31:-1].mean()) if len(s) > 5 else None
        past = s.iloc[-91:-1]
        z = (float(s.iloc[-1]) - float(past.mean())) / float(past.std()) if len(past) >= 20 and past.std() > 0 else None        # how far today is from its own last 90 readings
        info = BUILT.get(n) or m["info"].get(n)
        info = info if isinstance(info, dict) else {}                  # series.json sits in a folder agents can write to: trust nothing in it
        out.append({"name": n, "title": str(info.get("title") or n)[:120], "source": str(info.get("source") or "your file")[:60], "points": int(len(s)), "from": s.index[0].strftime("%Y-%m-%d"),
                    "to": s.index[-1].strftime("%Y-%m-%d"), "last": round(float(s.iloc[-1]), 4), "vs30": None if not base or base <= 0 else round((float(s.iloc[-1]) / base - 1) * 100, 1), "z": None if z is None or n in BUILT else round(z, 1),
                    "spark": [round(float(v), 4) for v in tail.values]})
    return out


# ---------------------------------------------------------------- the feeds
def _get(url, timeout=90, limit=40_000_000):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "DoomTerminal (open-source market terminal)"}), timeout=timeout) as r:
        return r.read(limit)


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")[:28]


def feed_chokepoints(get=_get):
    """Ships a day through each of the world's chokepoints, and the tankers among them, back to 2019."""
    rows = csv.DictReader(io.StringIO(get(PORTWATCH).decode("utf-8-sig", "replace")))
    ships, tankers = {}, {}
    for r in rows:
        day, port = str(r.get("date", "")).strip()[:10].replace("/", "-"), _slug(r.get("portname", ""))
        if not port or not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
            continue
        for key, book in (("n_total", ships), ("n_tanker", tankers)):
            try:
                book.setdefault(port, {})[day] = float(r[key])
            except (KeyError, TypeError, ValueError):
                pass
    if not ships:
        raise ValueError("the PortWatch file had no rows in the expected shape (date, portname, n_total)")
    for port, v in ships.items():
        save("ships_" + port, v, f"Ships a day through {port.replace('_', ' ').title()}", "IMF PortWatch", lag=10)
    for port, v in tankers.items():
        save("tankers_" + port, v, f"Tankers a day through {port.replace('_', ' ').title()}", "IMF PortWatch", lag=10)
    return len(ships) + len(tankers)


def feed_flights(get=_get, top=12):
    """Aircraft in the air at the moment of logging: in total, and for the countries with the most registered aircraft flying.
    One look a day, so the hour it is taken at matters: the app logs at its first chance each day."""
    states = json.loads(get(OPENSKY)).get("states") or []
    up = [s[2] for s in states if isinstance(s, list) and len(s) > 8 and s[8] is False and isinstance(s[2], str)]
    if len(up) < 100:
        raise ValueError("OpenSky returned too few aircraft to count (it limits anonymous use; try again tomorrow)")
    day, by = datetime.now(timezone.utc).strftime("%Y-%m-%d"), {}
    for c in up:
        by[c] = by.get(c, 0) + 1
    save("flights_airborne", {day: len(up)}, "Aircraft in the air, worldwide", "OpenSky Network")
    for c, n in sorted(by.items(), key=lambda x: -x[1])[:top]:
        save("flights_" + _slug(c), {day: n}, f"Aircraft in the air registered in {c}", "OpenSky Network")
    return 1 + min(top, len(by))


def feed_quakes(get=_get):
    """Earthquakes of magnitude 4.5 and above a day, worldwide, for the last 30 days."""
    by = {}
    for f in json.loads(get(USGS)).get("features") or []:
        t = (f.get("properties") or {}).get("time")
        if isinstance(t, (int, float)):
            d = datetime.fromtimestamp(t / 1000, timezone.utc).strftime("%Y-%m-%d")
            by[d] = by.get(d, 0) + 1
    if not by:
        raise ValueError("the USGS feed was empty")
    by.pop(datetime.now(timezone.utc).strftime("%Y-%m-%d"), None)           # today is not over yet
    save("quakes_m45", by, "Earthquakes of magnitude 4.5+, a day", "USGS", lag=1)
    return 1


class Busy(ValueError):
    """GDELT said 'too many requests': not a fault, just a turn to wait."""


def _gdelt(params, get=_get, wait=8, tries=3):
    """One question to GDELT, never sooner than `wait` seconds after the last one from this computer (the daily reading and the
    headlines share one clock, kept as a file's time stamp), and asked again after a longer pause when it answers 'too many requests'."""
    stamp = os.path.join(DIR, ".gdelt")
    for n in range(tries):
        try:
            last = os.path.getmtime(stamp)
        except OSError:
            last = 0.0
        time.sleep(max(0.0, min(wait * 6, last + wait * (1 + 4 * n) - time.time())))          # 8 s, then 40 s, then 72 s after the last request
        os.makedirs(DIR, exist_ok=True)
        with open(stamp, "w"):
            pass
        try:
            return json.loads(get(GDELT + urllib.parse.urlencode(params), timeout=25))
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
    raise Busy("GDELT is busy (it allows one request every few seconds, shared with everyone on your network)")


def feed_news(get=_get, wait=8):
    """For each saved search: the share of the world's online news that matched it, day by day (GDELT keeps about 3 months)."""
    done = 0
    for name, query in [(n, q) for n, q in _meta()["news"].items() if isinstance(q, str) and NAME.fullmatch("news_" + str(n))][:MAX_NEWS]:
        data = ((_gdelt({"query": query, "mode": "timelinevol", "format": "json", "timespan": "3m"}, get, wait).get("timeline") or [{}])[0]).get("data") or []
        by = {}
        for p in data:
            d = str(p.get("date", ""))[:8]
            if d.isdigit() and isinstance(p.get("value"), (int, float)):
                by.setdefault(f"{d[:4]}-{d[4:6]}-{d[6:]}", []).append(float(p["value"]))
        by.pop(datetime.now(timezone.utc).strftime("%Y-%m-%d"), None)
        if by:
            save("news_" + name, {d: sum(v) / len(v) for d, v in by.items()}, f"News volume: {query}", "GDELT", lag=1)
            done += 1
    if not done:
        raise ValueError("GDELT returned no timeline for any search")
    return done


def feed_treasuries(get=_get):
    """US Treasuries held abroad, by country, in billions of dollars at each month's end (the last 13 months per reading)."""
    lines = [l.split("\t") for l in get(TIC).decode("utf-8", "replace").splitlines()]
    head = next((l for l in lines if sum(bool(re.fullmatch(r"\d{4}-\d\d", c.strip())) for c in l) >= 6), None)
    if head is None:
        raise ValueError("the Treasury's table has no row of months in the expected shape (2026-09, 2026-08...)")
    cols = [(i, c.strip()) for i, c in enumerate(head) if re.fullmatch(r"\d{4}-\d\d", c.strip())]
    done = 0
    for l in lines:
        who = l[0].strip().lower() if l else ""
        code = "ALL" if who.startswith("grand total") else next((k for k, v in PLACE.items() if v[3] and who.startswith(v[3])), None)
        if not code:
            continue
        vals = {}
        for i, ym in cols:
            try:
                y, mth = int(ym[:4]), int(ym[5:])
                vals[(datetime(y + mth // 12, mth % 12 + 1, 1) - timedelta(days=1)).strftime("%Y-%m-%d")] = float(l[i].replace(",", ""))
            except (ValueError, IndexError):
                pass
        if vals:
            save("ust_" + code.lower(), vals, f"US Treasuries held by {'all foreign holders' if code == 'ALL' else PLACE[code][0]}, $ billion", "US Treasury TIC", lag=50)
            done += 1
    if not done:
        raise ValueError("no country in the Treasury's table was recognised")
    return done


def feed_gold(get=_get):
    """Official gold reserves in tonnes, month by month since 2015, for every country in PLACE that reports to the IMF."""
    text, done = get(IMF_GOLD).decode("utf-8", "replace"), 0
    for attrs, body in re.findall(r"<Series ([^>]*)>(.*?)</Series>", text, re.S):
        c = re.search(r'COUNTRY="([A-Z0-9_]+)"', attrs)
        if not c or c.group(1) not in PLACE:
            continue
        vals = {}
        for ym, v in re.findall(r'TIME_PERIOD="(\d{4}-M\d\d)" OBS_VALUE="([0-9.eE+-]+)"', body):
            y, mth = int(ym[:4]), int(ym[6:])
            vals[(datetime(y + mth // 12, mth % 12 + 1, 1) - timedelta(days=1)).strftime("%Y-%m-%d")] = float(v) / OZ_T
        mid = sorted(vals.values())[len(vals) // 2] if vals else 0
        vals = {d: v for d, v in vals.items() if mid <= 0 or v <= 20 * mid}          # the source now and then slips a unit (Brazil showed 172,446 t for 172 t): leave such months out
        if vals:
            save("gold_" + c.group(1).lower(), vals, f"Official gold reserves of {PLACE[c.group(1)][0]}, tonnes", "IMF IRFCL", lag=35)
            done += 1
    if not done:
        raise ValueError("the IMF answer held no gold series in the expected shape")
    return done


def feed_positions(get=_get):
    """What speculators ("non-commercial" traders) hold in each futures market: contracts long minus contracts short, every Tuesday since 2016."""
    q = {"$select": "cftc_contract_market_code,report_date_as_yyyy_mm_dd,noncomm_positions_long_all,noncomm_positions_short_all",
         "$where": "report_date_as_yyyy_mm_dd > '2016-01-01' AND cftc_contract_market_code in (" + ",".join(f"'{c}'" for c in FUTURES) + ")", "$limit": "50000"}
    by = {}
    for r in json.loads(get(CFTC + urllib.parse.urlencode(q))):
        try:
            by.setdefault(r["cftc_contract_market_code"], {})[r["report_date_as_yyyy_mm_dd"][:10]] = float(r["noncomm_positions_long_all"]) - float(r["noncomm_positions_short_all"])
        except (KeyError, TypeError, ValueError):
            pass
    for code, vals in by.items():
        if code in FUTURES:
            save("cot_" + FUTURES[code][0], vals, f"Speculators' net position in {FUTURES[code][1]} futures, contracts", "CFTC", lag=4)
    if not by:
        raise ValueError("the CFTC answer held no rows in the expected shape")
    return len(by)


def headlines(name, get=_get, wait=8):
    """The newest articles GDELT has for one of your news searches: [{title, url, domain, country, seen}]."""
    query = _meta()["news"].get(name)
    if not isinstance(query, str):
        raise ValueError("There is no news search of that name.")
    try:
        arts = _gdelt({"query": query + " sourcelang:english", "mode": "artlist", "format": "json", "maxrecords": "15", "sort": "datedesc", "timespan": "3d"}, get, wait, tries=1).get("articles") or []
    except Busy as e:
        raise ValueError(f"{e}. Try again in half a minute.")
    except Exception as e:  # noqa: network
        raise ValueError(f"GDELT did not answer ({type(e).__name__}).")
    seen, out = set(), []
    for a in arts:
        t, u = str(a.get("title") or "").strip(), str(a.get("url") or "")
        if t and t.lower() not in seen and u.startswith(("http://", "https://")):
            seen.add(t.lower())
            out.append({"title": t[:200], "url": u[:500], "domain": str(a.get("domain") or "")[:60], "country": str(a.get("sourcecountry") or "")[:40], "seen": str(a.get("seendate") or "")[:8]})
    return {"name": name, "query": query, "articles": out[:12]}


def _last(name, back):
    """(latest value, the value `back` observations earlier, latest date) of a series, or None."""
    try:
        s = load(name)
    except ValueError:
        return None
    return (float(s.iloc[-1]), float(s.iloc[-1 - back]), s.index[-1].strftime("%Y-%m-%d")) if len(s) > back else None


def layers():
    """What the globe can draw, from the newest numbers: {id: {title, note, asof, rows: [[text, went up]], annotations: [...]}}.
    Annotations are God's Eye View's own (arrow, label; green, red, amber, cyan), at most 24 a layer."""
    out, us, london = {}, PLACE["USA"], (51.5, -0.1)
    arrow = lambda a, b, label, color: {"type": "arrow", "latitude": a[0], "longitude": a[1], "toLatitude": b[0], "toLongitude": b[1], "label": label[:120], "color": color}
    label = lambda at, text, color: {"type": "label", "latitude": at[0], "longitude": at[1], "label": text[:120], "color": color}

    rows = []                                        # Treasuries: change in holdings over 3 months, drawn as money moving into or out of Washington
    for code, (nm, la, lo, _) in PLACE.items():
        x = _last("ust_" + code.lower(), 3)
        if x and code != "USA":
            rows.append((x[0] - x[1], nm, (la, lo), x[0], x[2]))
    rows.sort(key=lambda r: -abs(r[0]))
    if rows:
        out["treasuries"] = {"title": "US Treasuries: who bought and who sold", "asof": rows[0][4], "note": "Change in each country's holdings over 3 months, in billions of dollars. Green arrows point at Washington (bought), red away (sold). Holdings include price changes, and a country's bonds held through Belgium, Luxembourg or the Caymans show up there.",
                             "rows": [[f"{nm}: {d:+.0f} bn in 3 months, holds {v:,.0f} bn", d > 0] for d, nm, _, v, _ in rows[:14]],
                             "annotations": [arrow(at, us[1:3], f"{nm} {d:+.0f} bn", "green") if d > 0 else arrow(us[1:3], at, f"{nm} {d:+.0f} bn", "red") for d, nm, at, _, _ in rows[:14] if abs(d) >= 1]}

    rows = []                                        # gold: change in official reserves over 12 months
    for code, (nm, la, lo, _) in PLACE.items():
        x = _last("gold_" + code.lower(), 12)
        if x and abs(x[0] - x[1]) >= 1:
            rows.append((x[0] - x[1], nm, (la, lo), x[0], x[2]))
    rows.sort(key=lambda r: -abs(r[0]))
    if rows:
        out["gold"] = {"title": "Central-bank gold: who added and who sold", "asof": max(r[4] for r in rows), "note": "Change in official gold reserves over 12 months, in tonnes. Arrows are drawn through London, where most gold changes hands: the figures say who bought and sold, not from whom. Some central banks report late or not at all.",
                       "rows": [[f"{nm}: {d:+.0f} t in 12 months, holds {v:,.0f} t (to {day[:7]})", d > 0] for d, nm, _, v, day in rows[:16]],
                       "annotations": [arrow(london, at, f"{nm} {d:+.0f} t", "green") if d > 0 else arrow(at, london, f"{nm} {d:+.0f} t", "red") for d, nm, at, _, _ in rows[:16]]}

    rows = []                                        # futures: speculators' net position and its change over 4 weeks
    for code, (key, nm, at, cur) in FUTURES.items():
        x = _last("cot_" + key, 4)
        if x:
            rows.append((x[0] - x[1], nm, at, x[0], x[2], cur))
    if rows:
        k = lambda v: f"{v / 1000:+,.0f}k"
        out["futures"] = {"title": "Futures: where speculators moved their bets", "asof": max(r[4] for r in rows), "note": "Net contracts held by speculators (long minus short) and the change over 4 weeks. For currencies a green arrow leaves Chicago toward the currency (bets on it rose) and a red one comes back (bets fell). Commodities and bonds sit where they are produced or traded.",
                          "rows": [[f"{nm}: {k(d)} contracts in 4 weeks, net {k(v)}", d > 0] for d, nm, _, v, _, _ in sorted(rows, key=lambda r: -abs(r[0]))],
                          "annotations": [(arrow((41.9, -87.6), at, f"{nm} {k(d)}", "green") if d > 0 else arrow(at, (41.9, -87.6), f"{nm} {k(d)}", "red")) if cur else label(at, f"{nm} {k(d)} (net {k(v)})", "green" if d > 0 else "red")
                                          for d, nm, at, v, _, cur in rows]}

    rows = []                                        # chokepoints: the last 7 days against the 90 before
    for key, at in CHOKE.items():
        n = next((x for x in sorted(os.listdir(DIR)) if x.startswith("ships_") and key in x and x.endswith(".csv")), None) if os.path.isdir(DIR) else None
        try:
            s = load(n[:-4]) if n else None
        except ValueError:
            s = None
        if s is not None and len(s) > 100 and s.iloc[-97:-7].mean() > 0:
            now, was = float(s.iloc[-7:].mean()), float(s.iloc[-97:-7].mean())
            rows.append(((now / was - 1) * 100, n[6:-4].replace("_", " ").title(), at, now, s.index[-1].strftime("%Y-%m-%d")))
    if rows:
        out["chokepoints"] = {"title": "Chokepoints: ship traffic against normal", "asof": rows[0][4], "note": "Ships a day over the last 7 days against the 90 days before. Red is 15% or more below normal, green 15% or more above.",
                              "rows": [[f"{nm}: {now:.0f} ships a day, {d:+.0f}% against normal", d > 0] for d, nm, _, now, _ in sorted(rows, key=lambda r: r[0])],
                              "annotations": [label(at, f"{nm} {d:+.0f}%", "red" if d <= -15 else "green" if d >= 15 else "amber") for d, nm, at, _, _ in rows]}
    return out


FEEDS = {"chokepoints": ("Ships through chokepoints (IMF PortWatch)", feed_chokepoints), "flights": ("Aircraft in the air (OpenSky)", feed_flights),
         "quakes": ("Earthquakes (USGS)", feed_quakes), "treasuries": ("Treasury holders (US Treasury)", feed_treasuries), "gold": ("Central-bank gold (IMF)", feed_gold),
         "positions": ("Futures positioning (CFTC)", feed_positions), "news": ("News volume (GDELT)", feed_news)}
JOB = {"proc": None}


def running():
    return JOB["proc"] is not None and JOB["proc"].poll() is None


def spawn(force=False, only=None):
    """Read the feeds in a process of its own (python -m scanner.series log). The app restarts itself when you switch market,
    and a download caught in the middle of that took the whole app down on macOS; a separate process is simply left to finish."""
    m = _meta()
    if running() or sources.MOCK or (not force and (m.get("off") or m.get("day") == datetime.now(timezone.utc).strftime("%Y-%m-%d"))):
        return False
    JOB["proc"] = subprocess.Popen([sys.executable, "-m", "scanner.series", only or ("force" if force else "log")], cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return True


def log_daily(force=False, only=None):
    """Run every feed once for today (this is what the separate process does). Each feed fails on its own; what happened is kept
    for the Flows tab. Returns False when there was nothing to do."""
    m, day = _meta(), datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if sources.MOCK or (not force and (m.get("off") or m.get("day") == day)):
        return False
    for key, (_, fn) in FEEDS.items():
        if only and key != only:
            continue
        try:
            note = {"day": day, "series": fn(), "error": None}
        except Busy as e:                            # asked again at the next half hour (watch below), and shown as waiting, not as a failure
            note = {"day": day, "series": 0, "error": str(e), "busy": True}
        except Exception as e:  # noqa: network, a changed format: say so and carry on with the next feed
            note = {"day": day, "series": 0, "error": f"{type(e).__name__}: {str(e)[:200]}"}
        with _LOCK:
            m = _meta()
            m["feeds"][key] = note
            _save_meta(m)
    with _LOCK:
        m = _meta()
        if any(not f.get("error") for f in m["feeds"].values() if isinstance(f, dict)):       # nothing answered (no network): try again at the next half hour
            m["day"] = day
        _save_meta(m)
    return True


def watch():
    """Background: log once a day, checking every half hour (so a computer that was asleep catches up)."""
    while True:
        try:
            if not spawn() and not running() and not sources.MOCK and not _meta().get("off") and any(isinstance(f, dict) and f.get("busy") for f in _meta()["feeds"].values()):
                spawn(True, only="news")             # GDELT was busy earlier today: ask it alone again, the other feeds are done
        except Exception:  # noqa: never let the logger take the app down
            pass
        time.sleep(1800)


def configure(what, b):
    """The Flows tab's buttons. Raises ValueError with a plain message.
    shortcut: a search added in the same second the logging process saves series.json can be lost; add a file lock if that ever bites."""
    with _LOCK:
        m = _meta()
        if what == "logging":
            m["off"] = not b.get("on")
        elif what == "news_add":
            name, query = _slug(b.get("name"))[:20], " ".join(str(b.get("query") or "").split())[:200]
            if not name or len(query) < 3:
                raise ValueError("Give the search a short name and the words to look for.")
            if name not in m["news"] and len(m["news"]) >= MAX_NEWS:
                raise ValueError(f"{MAX_NEWS} searches is the limit: remove one first.")
            m["news"][name] = query
        elif what == "news_del":
            m["news"].pop(str(b.get("name")), None)
        else:
            raise ValueError("Unknown action.")
        _save_meta(m)


def view():
    m = _meta()
    try:
        lay = layers()
    except Exception as e:  # noqa: a broken series file must not take the tab down
        lay = {"error": {"title": "The globe layers could not be built", "note": f"{type(e).__name__}: {str(e)[:160]}", "asof": "", "rows": [], "annotations": []}}
    return {"series": names(), "layers": lay, "logging": not m.get("off"), "day": str(m.get("day") or "")[:10], "running": running(), "demo": sources.MOCK,
            "news": {str(n)[:20]: str(q)[:200] for n, q in list(m["news"].items())[:MAX_NEWS]},
            "feeds": [{"id": k, "name": n, "day": str(f.get("day") or "")[:10], "series": f.get("series") if isinstance(f.get("series"), int) else 0, "error": str(f["error"])[:240] if f.get("error") else None, "busy": bool(f.get("busy"))}
                      for k, (n, _) in FEEDS.items() for f in [m["feeds"].get(k) if isinstance(m["feeds"].get(k), dict) else {}]], "folder": "data/bot/lab/series"}


if __name__ == "__main__" and sys.argv[1:] and sys.argv[1] in ("log", "force", "news"):          # the app's own child process: read the feeds, then leave
    log_daily(sys.argv[1] != "log", only="news" if sys.argv[1] == "news" else None)
elif __name__ == "__main__":           # python -m scanner.series : offline self-check in a temporary folder (no network: the feeds read canned answers)
    import tempfile
    full = moon(pd.DatetimeIndex(["2000-01-21 04:40", "2000-01-06 18:14", "2024-04-08 18:21", "2024-04-23 23:49"]))       # full, new, the 2024 eclipse (new), full
    assert full.iloc[0] > 0.99 and full.iloc[1] < 0.001 and full.iloc[2] < 0.02 and full.iloc[3] > 0.97, list(full)
    with tempfile.TemporaryDirectory() as tmp:
        DIR = tmp
        assert save("a_b", {"2026-01-02": 2, "2026-01-01": 1, "2026-01-03": float("nan")}, "T", "S") == 2 and save("a_b", {"2026-01-02": 5, "2026-01-04": 4}) == 3
        s = load("a_b")
        assert list(s.values) == [1.0, 5.0, 4.0] and _meta()["info"]["a_b"] == {"title": "T", "source": "S", "lag": 0}             # newer replaces older; the title survives
        with open(os.path.join(tmp, "mine.csv"), "w") as f:
            f.write("date,value\n2026-02-01,3.5\nrubbish\n2026-02-02,=cmd()\n2026-02-03,4\n")
        assert list(load("mine").values) == [3.5, 4.0]
        os.symlink(os.path.join(tmp, "mine.csv"), os.path.join(tmp, "link.csv"))
        for bad in ("../x", "Moon", "", None, "nope", "link"):
            try:
                load(bad)
                raise AssertionError(bad)
            except ValueError:
                pass
        try:
            save("moon", {"2026-01-01": 1})
            raise AssertionError("built-in series cannot be overwritten")
        except ValueError:
            pass
        day = (datetime.now(timezone.utc) - timedelta(days=2))
        canned = {PORTWATCH: "﻿date,portid,portname,n_tanker,n_total\n2026/11/01 00:00:00+00,chokepoint1,Suez Canal,10,40\n2026-11-02,chokepoint1,Suez Canal,12,44\nbad,,,,\n2026-11-02,chokepoint6,Strait of Hormuz,30,70\n",
                  OPENSKY: json.dumps({"states": [["a", "x", "Utopia", 0, 0, 0, 0, 0, False]] * 150 + [["b", "y", "Erewhon", 0, 0, 0, 0, 0, False]] * 20 + [["c", "z", "Utopia", 0, 0, 0, 0, 0, True]] * 9}),
                  USGS: json.dumps({"features": [{"properties": {"time": day.timestamp() * 1000, "mag": 5}}] * 3 + [{"properties": {}}]})}
        news = json.dumps({"timeline": [{"series": "Volume Intensity", "data": [{"date": "20261101T000000Z", "value": 0.2}, {"date": "20261101T120000Z", "value": 0.4}, {"date": "20261102T000000Z", "value": 0.1}]}]})
        get = lambda url, **k: (news if url.startswith(GDELT) else canned[url]).encode()
        assert feed_chokepoints(get) == 4 and list(load("ships_suez_canal").values) == [40.0, 44.0] and list(load("tankers_strait_of_hormuz").values) == [30.0]
        assert feed_flights(get) == 3 and load("flights_airborne").iloc[-1] == 170 and load("flights_utopia").iloc[-1] == 150            # the 9 on the ground are not counted
        assert feed_quakes(get) == 1 and load("quakes_m45").iloc[-1] == 3
        assert feed_news(get, wait=0) == 3 and abs(load("news_tariffs").iloc[0] - 0.3) < 1e-9
        months = [f"2026-{m:02d}" for m in range(9, 2, -1)]
        canned[TIC] = "Table 5\nBillions of dollars\n\nCountry\t" + "\t".join(months) + "\nJapan\t" + "\t".join(str(1000 + 10 * i) for i in range(7)) + "\nChina, Mainland\t" + "\t".join(str(700 - 20 * i) for i in range(7)) + "\nAtlantis\t1\t1\t1\t1\t1\t1\t1\nGrand Total\t" + "\t".join(["9000"] * 7) + "\n"
        assert feed_treasuries(get) == 3 and load("ust_jpn").iloc[-1] == 1000 and load("ust_jpn").index[-1] == datetime(2026, 9, 30) and lag("ust_jpn") == 50 and lag("mine") == 0
        ser = lambda c, vals: f'<Series COUNTRY="{c}" INDICATOR="X" FREQUENCY="M">' + "".join(f'<Obs TIME_PERIOD="{2025 + (i + 9) // 12}-M{(i + 9) % 12 + 1:02d}" OBS_VALUE="{v * OZ_T}"/>' for i, v in enumerate(vals)) + "</Series>"
        canned[IMF_GOLD] = "<x>" + ser("CHN", [2300 + 10 * i for i in range(14)]) + ser("TUR", [600 - 5 * i for i in range(14)]) + ser("XXX", [1] * 14) + ser("BRA", [170] * 10 + [170000] * 4) + ser("CAN", [3, 2] + [0] * 12) + "</x>"
        assert feed_gold(get) == 4 and load("gold_can").iloc[0] == 3 and len(load("gold_bra")) == 10 and load("gold_bra").max() == 170 and abs(load("gold_chn").iloc[-1] - 2430) < 1e-6 and load("gold_chn").index[0] == datetime(2025, 10, 31)
        cot = [{"cftc_contract_market_code": c, "report_date_as_yyyy_mm_dd": f"2026-11-{d:02d}T00:00:00.000", "noncomm_positions_long_all": str(100000 + 1000 * d * (1 if c == "088691" else -1)), "noncomm_positions_short_all": "50000"}
               for c in ("088691", "099741", "999999") for d in (3, 10, 17, 24, 31 - 1)] + [{"bad": 1}]
        get2 = lambda url, **k: json.dumps(cot).encode() if url.startswith(CFTC) else get(url, **k)
        assert feed_positions(get2) == 3 and load("cot_gold").iloc[-1] == 80000 and load("cot_eur").iloc[-1] == 20000
        lay = layers()
        assert set(lay) == {"treasuries", "gold", "futures"} and all(len(v["annotations"]) <= 24 and v["rows"] for v in lay.values()), list(lay)
        t = {a["label"]: a for a in lay["treasuries"]["annotations"]}
        assert t["Japan -30 bn"]["color"] == "red" and t["Japan -30 bn"]["toLatitude"] == 35.7 and t["China +60 bn"]["color"] == "green" and t["China +60 bn"]["toLatitude"] == 38.9       # sold: away from Washington
        g = {a["label"]: a for a in lay["gold"]["annotations"]}
        assert g["China +120 t"]["color"] == "green" and g["China +120 t"]["toLatitude"] == 39.9 and g["Turkey -60 t"]["color"] == "red" and g["Turkey -60 t"]["toLatitude"] == 51.5
        f = {a["label"]: a for a in lay["futures"]["annotations"]}
        assert f["Gold +27k (net +80k)"]["type"] == "label" and f["Euro -27k"]["type"] == "arrow" and f["Euro -27k"]["color"] == "red"
        arts = {"articles": [{"title": "A", "url": "https://x.test/a", "domain": "x.test", "sourcecountry": "India", "seendate": "20261207T010000Z"}, {"title": "a", "url": "https://y.test/a"}, {"title": "B", "url": "javascript:alert(1)"}]}
        hl = headlines("tariffs", lambda url, **k: json.dumps(arts).encode(), wait=0)
        assert [a["title"] for a in hl["articles"]] == ["A"] and hl["articles"][0]["seen"] == "20261207"                # repeats and links that are not web links are dropped
        calls = []
        def busy(url, **k):
            calls.append(url)
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
        for fn, n in ((lambda: feed_news(busy, wait=0), 3), (lambda: headlines("tariffs", busy, wait=0), 1)):           # the feed asks three times, a click once
            calls.clear()
            try:
                fn()
                raise AssertionError("busy must be reported")
            except ValueError as e:
                assert "busy" in str(e) and len(calls) == n, (str(e), len(calls))
        try:
            headlines("nope")
            raise AssertionError("unknown search")
        except ValueError:
            pass
        configure("news_add", {"name": "Red Sea!", "query": "  red   sea  attack "})
        assert _meta()["news"]["red_sea"] == "red sea attack"
        configure("news_del", {"name": "red_sea"})
        configure("logging", {"on": False})
        v = view()
        got = {x["name"] for x in v["series"]}
        assert not v["logging"] and "red_sea" not in v["news"] and {"moon", "a_b", "mine", "ships_suez_canal", "quakes_m45", "news_strikes", "ust_jpn", "gold_chn", "cot_gold"} <= got and "layers" in v and "link" not in got
        with open(os.path.join(tmp, "series.json"), "w") as f:                   # a hostile series.json must not break the page
            json.dump({"info": {"mine": ["x"], "a_b": {"title": {"k": 1}}}, "feeds": {"news": "boom", "quakes": {"error": ["x"] * 99, "series": "many"}}, "news": {"ok": 7, "../x": "q", "fine": "gold"}, "day": {"a": 1}}, f)
        v = view()
        assert {x["name"] for x in v["series"]} >= {"mine", "a_b"} and all(isinstance(x["title"], str) for x in v["series"]) and all(isinstance(f["error"], (str, type(None))) for f in v["feeds"]), v["feeds"]
        assert feed_news(get, wait=0) == 1 and load("news_fine").iloc[0] > 0
        for bad in ({"name": "", "query": "x"}, {"name": "ok", "query": "ab"}):
            try:
                configure("news_add", bad)
                raise AssertionError(bad)
            except ValueError:
                pass
    assert spawn() is False and not running()            # demo mode (the self-check runs with SCANNER_MOCK=1) never asks a feed
    print("series ok: store, moon, seven feeds on canned answers, globe layers, headlines, refusals")
