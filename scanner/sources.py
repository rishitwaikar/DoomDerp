"""Data sources: the stock list (Nasdaq's public screener, Yahoo as fallback), Yahoo prices, fundamentals and option chains.

Every network call goes through the shared RateLimiter. Set SCANNER_MOCK=1 to
run on synthetic data with no network (for testing the app).
"""
import io
import zlib
import os
import random
import re
import time
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import requests

from .ratelimit import looks_rate_limited

MOCK = os.environ.get("SCANNER_MOCK") == "1"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

if not MOCK:
    import yfinance as yf
    import logging
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)

BAD_NAME = re.compile(r"\b(warrants?|units?|rights?|preferred|notes due|debentures?|"
                      r"subordinated|perpetual|% |cumulative|trust preferred|acquisition corp)\b",
                      re.I)
BENCHMARKS = ["SPY", "QQQ", "IWM", "DIA"]   # scanner/markets.py replaces these with the chosen market's; the first is THE benchmark
HISTORY_HOOK = None                         # a market with its own price source (scanner/markets.py) sets this
OPENBB = _OBB_CALL = None                   # an OpenBB provider name (and the call to make) when Settings > Price source is OpenBB (use_openbb below)


def to_yahoo(sym: str) -> str:
    return sym.strip().upper().replace("/", "-").replace(".", "-")


def _num(x):
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).replace("$", "").replace(",", "").replace("%", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


# ---------------------------------------------------------------------- #
# Universe
# ---------------------------------------------------------------------- #
def load_universe(limiter, min_price=3.0, min_mcap_m=50.0, log=print):
    """Return list of dicts: ticker, name, sector, industry, mcap, price, ipo."""
    if MOCK:
        return _mock_universe()

    rows = []
    # 1) Nasdaq's public screener: every US-listed stock incl. sector/industry, one request.
    try:
        limiter.acquire()
        r = requests.get("https://api.nasdaq.com/api/screener/stocks",
                         params={"tableonly": "true", "limit": "10000", "download": "true"},
                         headers={"User-Agent": UA, "Accept": "application/json"}, timeout=30)
        r.raise_for_status()
        data = r.json()["data"]["rows"]
        for d in data:
            sym = d.get("symbol", "")
            name = d.get("name", "") or ""
            if not sym or "^" in sym or BAD_NAME.search(name):
                continue
            price = _num(d.get("lastsale"))
            mcap = _num(d.get("marketCap")) or 0
            if price is None or price < min_price or mcap < min_mcap_m * 1e6:
                continue
            rows.append({"ticker": to_yahoo(sym), "name": name.replace(" Common Stock", ""),
                         "sector": d.get("sector") or "Unknown",
                         "industry": d.get("industry") or "Unknown",
                         "mcap": mcap, "price": price,
                         "ipo": int(d["ipoyear"]) if str(d.get("ipoyear", "")).isdigit() else None})
        log(f"Universe: {len(rows)} stocks from Nasdaq screener")
        if len(rows) > 500:
            return rows
    except Exception as e:  # noqa
        log(f"Nasdaq screener unavailable ({e}); trying Yahoo screener")

    # 2) Yahoo screener (paged, 250 per request). No industry - filled in later from the fundamentals.
    try:
        rows = []
        q = yf.EquityQuery("and", [yf.EquityQuery("eq", ["region", "us"]),
                                   yf.EquityQuery("gte", ["intradayprice", min_price]),
                                   yf.EquityQuery("gte", ["intradaymarketcap", min_mcap_m * 1e6])])
        off, total = 0, None
        while total is None or off < min(total, 9000):
            limiter.acquire()
            res = yf.screen(q, offset=off, size=250, sortField="intradaymarketcap", sortAsc=False)
            quotes = res.get("quotes", [])
            total = res.get("total", 0)
            if not quotes:
                break
            for qd in quotes:
                name = qd.get("longName") or qd.get("shortName") or ""
                if BAD_NAME.search(name) or qd.get("quoteType", "EQUITY") != "EQUITY":
                    continue
                rows.append({"ticker": qd["symbol"], "name": name, "sector": "Unknown",
                             "industry": "Unknown", "mcap": qd.get("marketCap") or 0,
                             "price": qd.get("regularMarketPrice"), "ipo": None})
            off += 250
        log(f"Universe: {len(rows)} stocks from Yahoo screener")
        if rows:
            return rows
    except Exception as e:  # noqa
        log(f"Yahoo screener failed ({e}); falling back to Nasdaq Trader symbol files")

    # 3) Nasdaq Trader symbol directory (no price/sector filter possible here).
    rows = []
    for url, col in (("https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt", "Symbol"),
                     ("https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt", "ACT Symbol")):
        limiter.acquire()
        r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
        df = pd.read_csv(io.StringIO(r.text), sep="|")
        df = df[df[col].notna() & ~df[col].astype(str).str.startswith("File Creation")]
        df = df[(df.get("ETF", "N") == "N") & (df.get("Test Issue", "N") == "N")]
        for _, d in df.iterrows():
            name = str(d.get("Security Name", ""))
            sym = str(d[col])
            if "$" in sym or BAD_NAME.search(name):
                continue
            rows.append({"ticker": to_yahoo(sym), "name": name, "sector": "Unknown",
                         "industry": "Unknown", "mcap": 0, "price": None, "ipo": None})
    log(f"Universe: {len(rows)} symbols from Nasdaq Trader files")
    return rows


# ---------------------------------------------------------------------- #
# Prices
# ---------------------------------------------------------------------- #
def fetch_history(ticker, limiter, start=None, period="2y"):
    """Daily OHLCV, split/dividend adjusted. Returns DataFrame or None."""
    if MOCK:
        limiter.acquire()
        return _mock_history(ticker, start)
    if HISTORY_HOOK:
        return HISTORY_HOOK(ticker, limiter, start, period)
    if OPENBB:
        return _openbb_history(ticker, limiter, start, period)
    for attempt in range(4):
        limiter.acquire()
        try:
            if start is not None:
                df = yf.Ticker(ticker).history(start=start, interval="1d", auto_adjust=True,
                                               actions=False, raise_errors=True, timeout=15)
            else:
                df = yf.Ticker(ticker).history(period=period, interval="1d", auto_adjust=True,
                                               actions=False, raise_errors=True, timeout=15)
            limiter.success()
            if df is None or df.empty:
                return None
            df = df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
            df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
            df = df[~df.index.duplicated(keep="last")]
            return df.astype("float64")
        except Exception as e:  # noqa
            if looks_rate_limited(e):
                limiter.throttled()          # pauses everyone; may raise RateLimited
                continue
            msg = str(e).lower()
            if "delisted" in msg or "no data" in msg or "not found" in msg or "no timezone" in msg:
                return None
            time.sleep(1.5 * (attempt + 1))
    return None


def use_openbb(provider):
    """Switch daily prices to OpenBB (provider: "yfinance", "nasdaq", "fmp", "polygon", ...) or back to the built-in Yahoo path (None).
    run.py installs OpenBB when it can. Raises ValueError when it, or the provider, is missing.
    Call this from the main thread: OpenBB's first import rebuilds its command tree and uses signal handlers (app.py does it at start)."""
    global OPENBB, _OBB_CALL
    OPENBB = _OBB_CALL = None
    if not provider:
        return
    import importlib.util
    pip = ".venv/bin/pip install"
    if importlib.util.find_spec("openbb") is None:
        raise ValueError(f"OpenBB is not installed in the app's environment. Run: {pip} openbb  (then restart the app)")
    from openbb import obb
    if hasattr(obb, "equity"):                 # OpenBB 4: one command, the provider is an argument
        _OBB_CALL = lambda t, start: obb.equity.price.historical(t, start_date=start, interval="1d", provider=provider)
    elif hasattr(getattr(obb, provider, None), "equity"):      # OpenBB 5: one namespace per provider (yfinance: equity.price.historical; nasdaq: equity.historical)
        eq = getattr(obb, provider).equity
        fn = getattr(getattr(eq, "price", eq), "historical", None)
        if fn is None:
            raise ValueError(f"OpenBB's '{provider}' provider has no daily price history. Try yfinance.")
        _OBB_CALL = lambda t, start: fn(t, start_date=start)
    else:
        raise ValueError(f"This OpenBB install has no '{provider}' provider with equity prices. Try: {pip} openbb-{provider.replace('_', '-')}  (then restart the app)")
    OPENBB = provider


def ohlcv_frame(df):
    """Any provider's daily table (date index or a "date" column; open/high/low/close/volume in any case) as the app's OHLCV DataFrame."""
    if df is None or len(df) == 0:
        return None
    df = df.rename(columns={c: str(c).strip().title() for c in df.columns})
    if "Date" in df.columns:
        df = df.set_index("Date")
    if "Close" not in df.columns:
        return None
    for k in ("Open", "High", "Low"):
        if k not in df.columns:
            df[k] = df["Close"]
    if "Volume" not in df.columns:
        df["Volume"] = 0.0
    df = df[["Open", "High", "Low", "Close", "Volume"]].apply(pd.to_numeric, errors="coerce").dropna(subset=["Close"])
    idx = pd.to_datetime(df.index, utc=True, errors="coerce").tz_localize(None).normalize()
    df = df.set_axis(idx)[~idx.isna()]
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df["Volume"] = df["Volume"].fillna(0.0)
    return df.astype("float64") if len(df) else None


def _openbb_history(ticker, limiter, start, period):
    """Daily bars through OpenBB's equity price history (use_openbb above picks the call). Symbols are passed as they are: providers other than
    yfinance write some differently (BRK.B, no ^VIX), and those simply come back empty.
    shortcut: adjustment is left at each provider's default (usually splits only), pass the provider's own option here if you need dividends adjusted."""
    if start is None:
        days = 36500 if period == "max" else int(float(period[:-1]) * 366) if period.endswith("y") else 732
        start = pd.Timestamp.today().normalize() - pd.Timedelta(days=days)
    for attempt in range(3):
        limiter.acquire()
        try:
            out = _OBB_CALL(ticker, str(pd.Timestamp(start).date()))
            limiter.success()
            return ohlcv_frame(out.to_df())
        except Exception as e:  # noqa
            if looks_rate_limited(e):
                limiter.throttled()
                continue
            msg = str(e).lower()
            if "no data" in msg or "not found" in msg or "no results" in msg or "empty" in msg or "no historical" in msg:
                return None
            time.sleep(1.5 * (attempt + 1))
    return None


def fetch_info(ticker, limiter):
    """Fundamentals snapshot for a single stock (used for top candidates only)."""
    if MOCK:
        rnd = random.Random(ticker)
        return {"eps_growth_q": round(rnd.uniform(-30, 250), 1),
                "rev_growth_q": round(rnd.uniform(-10, 120), 1),
                "float_m": round(rnd.uniform(10, 500), 1),
                "short_pct": round(rnd.uniform(1, 25), 1),
                "inst_pct": round(rnd.uniform(10, 90), 1),
                "roe": round(rnd.uniform(-10, 45), 1),
                "pe": round(rnd.uniform(6, 40), 1), "fpe": round(rnd.uniform(6, 30), 1), "pb": round(rnd.uniform(0.6, 9), 1), "ev_ebitda": round(rnd.uniform(4, 25), 1),
                "div_yield": round(rnd.uniform(0, 6), 2), "de": round(rnd.uniform(0, 220), 0), "margin": round(rnd.uniform(-5, 35), 1), "fcf_yield": round(rnd.uniform(-2, 11), 1),
                "next_earnings": (datetime.now() + timedelta(days=rnd.randint(1, 80))).strftime("%Y-%m-%d")}
    for attempt in range(3):
        limiter.acquire()
        try:
            info = yf.Ticker(ticker).info or {}
            limiter.success()
            def pct(k):
                v = info.get(k)
                return round(v * 100, 1) if isinstance(v, (int, float)) else None
            def num(k):
                v = info.get(k)
                return round(float(v), 2) if isinstance(v, (int, float)) and v == v else None
            px = info.get("currentPrice") or info.get("regularMarketPrice")
            ts = info.get("earningsTimestampStart") or info.get("earningsTimestamp")
            nxt = datetime.fromtimestamp(ts).strftime("%Y-%m-%d") if ts else None
            return {"eps_growth_q": pct("earningsQuarterlyGrowth"),
                    "rev_growth_q": pct("revenueGrowth"),
                    "float_m": round(info["floatShares"] / 1e6, 1) if info.get("floatShares") else None,
                    "short_pct": pct("shortPercentOfFloat"),
                    "inst_pct": pct("heldPercentInstitutions"),
                    "roe": pct("returnOnEquity"),
                    "pe": num("trailingPE"), "fpe": num("forwardPE"), "pb": num("priceToBook"), "ev_ebitda": num("enterpriseToEbitda"),
                    "div_yield": round(info["dividendRate"] / px * 100, 2) if isinstance(info.get("dividendRate"), (int, float)) and px else None,
                    "de": num("debtToEquity"), "margin": pct("profitMargins"),
                    "fcf_yield": round(info["freeCashflow"] / info["marketCap"] * 100, 1) if info.get("freeCashflow") and info.get("marketCap") else None,
                    "next_earnings": nxt,
                    "sector": info.get("sector"), "industry": info.get("industry"),
                    "name": info.get("longName") or info.get("shortName")}
        except Exception as e:  # noqa
            if looks_rate_limited(e):
                limiter.throttled()
                continue
            return None
    return None


# ---------------------------------------------------------------------- #
# Option chains (Yahoo)
# ---------------------------------------------------------------------- #
def fetch_expirations(ticker, limiter):
    """Expiration dates ("YYYY-MM-DD") Yahoo lists for a ticker; [] when it has no options."""
    if MOCK:
        today = datetime.now().date()
        return [(today + timedelta(days=d)).isoformat() for d in (9, 23, 37, 51, 79, 114, 177, 268, 359)]
    OPTION_ERRORS.pop(ticker, None)
    out = []
    for _ in range(3):
        limiter.acquire()
        try:
            out = list(yf.Ticker(ticker).options or [])
            limiter.success()
            break
        except Exception as e:  # noqa
            OPTION_ERRORS[ticker] = f"Yahoo: {type(e).__name__}: {str(e)[:160]}"        # shown in the Options tab instead of a silent "no options"
            if looks_rate_limited(e):
                limiter.throttled()
                continue
            break
    if not out and OPENBB:                           # Yahoo gave nothing: the exchange's own delayed chain, through OpenBB
        try:
            df = _openbb_chain(ticker, limiter)
            out = sorted({str(x)[:10] for x in df["expiration"]})
        except Exception as e:  # noqa
            OPTION_ERRORS[ticker] = (OPTION_ERRORS.get(ticker, "Yahoo: no expirations listed") + f" · Cboe through OpenBB: {type(e).__name__}: {str(e)[:160]}")
    return out


OPTION_ERRORS, _OBB_CHAINS = {}, {}                  # {ticker: why the last look-up failed}; {ticker: (time, whole chain)}


def _openbb_chain(ticker, limiter):
    """The whole option chain of a US-listed ticker from Cboe's delayed feed through OpenBB (no key), kept for two minutes."""
    hit = _OBB_CHAINS.get(ticker)
    if hit and time.time() - hit[0] < 120:
        return hit[1]
    from openbb import obb
    limiter.acquire()
    out = obb.cboe.options.chains(ticker) if hasattr(obb, "cboe") else obb.derivatives.options.chains(ticker, provider="cboe")
    df = out.to_df()
    _OBB_CHAINS[ticker] = (time.time(), df)
    return df


def _chain_rows(c, p):
    return [(k, c[k], p[k]) for k in sorted(set(c) & set(p))]


def _cboe_side(df, kind):
    """One side ("c" or "p") of a Cboe table as {strike: quote}, in the shape fetch_chain returns."""
    def f(r, k):
        try:
            v = float(r.get(k))
            return v if v == v else None
        except (TypeError, ValueError):
            return None
    return {f(r, "strike"): {"bid": f(r, "bid"), "ask": f(r, "ask"), "last": f(r, "last_trade_price"), "vol": f(r, "volume"), "oi": f(r, "open_interest")}
            for r in df[df["option_type"].astype(str).str.lower().str[0] == kind].to_dict("records") if f(r, "strike")}


def fetch_chain(ticker, exp, limiter, spot=None):
    """One expiration's chain: [(strike, call, put)] with call/put = {"bid", "ask", "last", "vol", "oi"}.
    Only strikes that list both a call and a put."""
    if MOCK:
        return _mock_chain(ticker, exp, spot or 100.0)
    hit = _OBB_CHAINS.get(ticker)
    if hit and time.time() - hit[0] < 600:           # fetch_expirations fell back to Cboe: read this expiration from the same table
        df = hit[1][hit[1]["expiration"].astype(str).str[:10] == exp]
        return _chain_rows(_cboe_side(df, "c"), _cboe_side(df, "p"))
    for _ in range(3):
        limiter.acquire()
        try:
            ch = yf.Ticker(ticker).option_chain(exp)
            limiter.success()
            break
        except Exception as e:  # noqa
            if looks_rate_limited(e):
                limiter.throttled()
                continue
            return []
    else:
        return []

    def side(df):
        out = {}
        for r in df.to_dict("records"):
            k = _num(r.get("strike"))
            if k:
                f = lambda key: (lambda v: v if v is not None and v == v else None)(_num(r.get(key)))
                out[k] = {"bid": f("bid"), "ask": f("ask"), "last": f("lastPrice"), "vol": f("volume"), "oi": f("openInterest")}
        return out
    return _chain_rows(side(ch.calls), side(ch.puts))


# ---------------------------------------------------------------------- #
# Mock data (SCANNER_MOCK=1)
# ---------------------------------------------------------------------- #
def _mock_chain(ticker, exp, spot):
    """A plausible chain from Black-Scholes with a put skew, so the designer works offline."""
    import math
    rnd = random.Random(ticker)
    base, tilt = rnd.uniform(0.2, 0.6), rnd.uniform(0.05, 0.2)
    dte = max(1, (datetime.strptime(exp, "%Y-%m-%d").date() - datetime.now().date()).days)
    t = dte / 365
    step = 5 if spot >= 200 else 2.5 if spot >= 100 else 1 if spot >= 25 else 0.5
    N = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))
    out = []
    for i in range(-20, 21):
        k = round(spot / step) * step + i * step
        if k <= 0:
            continue
        v = max(0.08, base - tilt * math.log(k / spot))
        sd = v * math.sqrt(t)
        d1 = (math.log(spot / k) + sd * sd / 2) / sd
        call = spot * N(d1) - k * N(d1 - sd)
        put = call - spot + k
        q = lambda px: {"bid": round(max(0.01, px * 0.98), 2), "ask": round(max(0.02, px * 1.02), 2), "last": round(px, 2),
                        "vol": rnd.randint(0, 900), "oi": rnd.randint(10, 9000)}
        out.append((k, q(call), q(put)))
    return out


_MOCK_IND = [("Technology", "Semiconductors"), ("Technology", "Software"),
             ("Health Care", "Biotechnology"), ("Energy", "Uranium"),
             ("Industrials", "Aerospace & Defense"), ("Consumer Discretionary", "Restaurants"),
             ("Finance", "Regional Banks"), ("Utilities", "Electric Utilities"),
             ("Technology", "Crypto Miners"), ("Consumer Staples", "Beverages")]
_MOCK_CACHE = {}


def _mock_universe(n=700):
    rnd = random.Random(42)
    out = []
    for i in range(n):
        sec, ind = _MOCK_IND[i % len(_MOCK_IND)]
        letters = "".join(rnd.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(rnd.randint(2, 4)))
        out.append({"ticker": f"{letters}{i}", "name": f"{letters} Holdings {i}", "sector": sec,
                    "industry": ind, "mcap": rnd.uniform(1e8, 5e10), "price": rnd.uniform(5, 300),
                    "ipo": None})
    for b in BENCHMARKS:
        out.append({"ticker": b, "name": b, "sector": "ETF", "industry": "ETF", "mcap": 0,
                    "price": 400, "ipo": None})
    return out


def _mock_history(ticker, start):
    if ticker not in _MOCK_CACHE:
        rnd = np.random.default_rng(zlib.crc32(ticker.encode()))
        n = 504
        idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=n)
        # industry drift so some groups lead
        try:
            k = int(re.sub(r"\D", "", ticker) or 0) % len(_MOCK_IND)
        except ValueError:
            k = 0
        drift = [0.0016, 0.0009, 0.0004, 0.0013, 0.0007, -0.0002, 0.0001, 0.0003, 0.0011, -0.0004][k]
        if ticker in BENCHMARKS:
            drift = 0.0005
        vol = rnd.uniform(0.012, 0.045)
        rets = rnd.normal(drift + rnd.normal(0, 0.0006), vol, n)
        # occasional big gaps (opening gap + follow-through)
        gaps = []
        for _ in range(rnd.integers(0, 3)):
            j = int(rnd.integers(30, n))
            g = rnd.uniform(0.10, 0.30)
            rets[j] += g
            gaps.append((j, g))
        close = 30 * np.exp(np.cumsum(rets))
        op = close / np.exp(rets) * (1 + rnd.normal(0, vol / 3, n))
        for j, g in gaps:
            op[j] = close[j - 1] * (1 + g * 0.9)
        hi = np.maximum(op, close) * (1 + np.abs(rnd.normal(0, vol / 2, n)))
        lo = np.minimum(op, close) * (1 - np.abs(rnd.normal(0, vol / 2, n)))
        v = rnd.lognormal(13.5, 0.5, n) * (1 + (np.abs(rets) > 0.08) * 4)
        _MOCK_CACHE[ticker] = pd.DataFrame({"Open": op, "High": hi, "Low": lo,
                                            "Close": close, "Volume": v}, index=idx)
    df = _MOCK_CACHE[ticker]
    time.sleep(0.002)
    if start is not None:
        return df[df.index >= pd.Timestamp(start)].copy()
    return df.copy()


if __name__ == "__main__":             # python -m scanner.sources : offline self-check of the provider-table converter
    raw = pd.DataFrame({"date": ["2024-01-03", "2024-01-02", "2024-01-03"], "open": [2, 1, 2.5], "high": [3, 2, 3], "low": [1, 0.5, 2],
                        "close": ["2.5", "1.5", "2.75"], "volume": [10, None, 30], "dividends": [0, 0, 0]})
    f = ohlcv_frame(raw)
    assert list(f.columns) == ["Open", "High", "Low", "Close", "Volume"] and len(f) == 2 and f["Close"].iloc[-1] == 2.75 and f["Volume"].iloc[0] == 0.0, f
    assert str(f.index[0])[:10] == "2024-01-02" and f.index.tz is None
    f2 = ohlcv_frame(pd.DataFrame({"Close": [1.0, 2.0]}, index=pd.to_datetime(["2024-01-02", "2024-01-03"]).tz_localize("UTC")))
    assert f2["Open"].iloc[1] == 2.0 and f2.index.tz is None and ohlcv_frame(pd.DataFrame()) is None
    try:
        use_openbb("yfinance"); ok = OPENBB == "yfinance"
    except ValueError:
        ok = OPENBB is None                      # not installed here: the choice is refused and prices stay on Yahoo
    use_openbb(None)
    assert ok and OPENBB is None
    print("sources ok")
