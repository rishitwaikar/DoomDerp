"""Markets: what the "Markets" menu at the top of the page offers, and how each one gets its symbols and prices.

A market is one entry in MARKETS:

    "id": {
        "name":    shown in the menu
        "bench":   [[symbol, label], ...]  the index cards on the Market tab; the FIRST one is the benchmark for
                   backtests and for the Portfolio tab's beta-weighted exposure
        "symbols": [(symbol, name, group), ...]  a fixed list of Yahoo symbols        } one of these two
        "universe": function(limiter, settings, log) -> rows, for a list fetched live  }
        "history": function(symbol, limiter, start, period) -> daily OHLCV DataFrame; leave out to use Yahoo
        "vix":     a Yahoo symbol for the volatility card on the Market tab, or leave out
        "stocks":  True for company shares on Yahoo: adds fundamentals and the full Search tab
        "tabs":    which tabs the market shows
        "source":  where the prices come from, shown in the header
        "unit":    what one unit of the benchmark is called in the Portfolio tab ("shares", "units", ...)
        "year":    daily bars in a year: leave out for 252 (exchanges closed at weekends); 365 for a market that trades every day.
                   Return windows (1M = year/12 ...), 52-week highs, 12-1 momentum and backtest statistics all follow it
    }

Each market keeps its own price cache (data/<id>/) and its own notes (vault-<id>/), so nothing mixes.
The US stock market is the default and is handled by scanner/sources.py (the Nasdaq list + Yahoo).

To add a market (another stock exchange, a watchlist of ETFs, bonds...), add an entry here: copy "uk" below
and docs/SETUP.md. Nothing else needs to change.
"""
import os

import pandas as pd
import requests

from . import sources
from .ratelimit import RateLimited

ALL_TABS = ["notes", "screens", "market", "calendar", "insiders", "value", "credit", "options", "vol", "portfolio", "obb", "tv", "search"]      # backtests live in the Bot market
BASIC_TABS = ["notes", "screens", "market", "calendar", "portfolio", "obb", "tv", "search"]
STOCK_TABS = ["notes", "screens", "market", "calendar", "value", "vol", "portfolio", "obb", "tv", "search"]      # another stock exchange: no US-only tabs

# Large companies of each exchange, typed in by hand (ticker, name, group): a symbol Yahoo no longer lists is simply skipped. Update them as indexes change.
UK_STOCKS = [('AZN', 'AstraZeneca', 'Health Care'), ('SHEL', 'Shell', 'Energy'), ('HSBA', 'HSBC', 'Banks'), ('ULVR', 'Unilever', 'Consumer Staples'),
    ('BP', 'BP', 'Energy'), ('GSK', 'GSK', 'Health Care'), ('RIO', 'Rio Tinto', 'Mining'), ('REL', 'RELX', 'Media'),
    ('DGE', 'Diageo', 'Consumer Staples'), ('BATS', 'British American Tobacco', 'Consumer Staples'), ('LSEG', 'London Stock Exchange Group', 'Financials'), ('GLEN', 'Glencore', 'Mining'),
    ('NG', 'National Grid', 'Utilities'), ('BA', 'BAE Systems', 'Industrials'), ('RR', 'Rolls-Royce', 'Industrials'), ('CPG', 'Compass Group', 'Consumer Services'),
    ('LLOY', 'Lloyds Banking Group', 'Banks'), ('BARC', 'Barclays', 'Banks'), ('NWG', 'NatWest Group', 'Banks'), ('STAN', 'Standard Chartered', 'Banks'),
    ('PRU', 'Prudential', 'Insurance'), ('AV', 'Aviva', 'Insurance'), ('LGEN', 'Legal & General', 'Insurance'), ('AAL', 'Anglo American', 'Mining'),
    ('ANTO', 'Antofagasta', 'Mining'), ('EXPN', 'Experian', 'Industrials'), ('HLN', 'Haleon', 'Health Care'), ('RKT', 'Reckitt', 'Consumer Staples'),
    ('TSCO', 'Tesco', 'Retail'), ('SBRY', "Sainsbury's", 'Retail'), ('MKS', 'Marks & Spencer', 'Retail'), ('NXT', 'Next', 'Retail'),
    ('VOD', 'Vodafone', 'Telecoms'), ('BT-A', 'BT Group', 'Telecoms'), ('SSE', 'SSE', 'Utilities'), ('UU', 'United Utilities', 'Utilities'),
    ('SVT', 'Severn Trent', 'Utilities'), ('CNA', 'Centrica', 'Utilities'), ('IMB', 'Imperial Brands', 'Consumer Staples'), ('ABF', 'Associated British Foods', 'Consumer Staples'),
    ('III', '3i Group', 'Financials'), ('AHT', 'Ashtead', 'Industrials'), ('BNZL', 'Bunzl', 'Industrials'), ('SGE', 'Sage', 'Technology'),
    ('HLMA', 'Halma', 'Technology'), ('SPX', 'Spirax Group', 'Industrials'), ('SMIN', 'Smiths Group', 'Industrials'), ('IAG', 'International Airlines Group', 'Travel'),
    ('IHG', 'InterContinental Hotels', 'Travel'), ('WTB', 'Whitbread', 'Travel'), ('EZJ', 'easyJet', 'Travel'), ('JD', 'JD Sports', 'Retail'),
    ('KGF', 'Kingfisher', 'Retail'), ('AUTO', 'Auto Trader', 'Media'), ('RMV', 'Rightmove', 'Media'), ('INF', 'Informa', 'Media'),
    ('WPP', 'WPP', 'Media'), ('PSON', 'Pearson', 'Media'), ('SN', 'Smith & Nephew', 'Health Care'), ('CRDA', 'Croda', 'Chemicals'),
    ('MNDI', 'Mondi', 'Materials'), ('SGRO', 'Segro', 'Real Estate'), ('LAND', 'Land Securities', 'Real Estate'), ('BLND', 'British Land', 'Real Estate'),
    ('BTRW', 'Barratt Redrow', 'Housebuilders'), ('PSN', 'Persimmon', 'Housebuilders'), ('TW', 'Taylor Wimpey', 'Housebuilders'), ('BKG', 'Berkeley Group', 'Housebuilders'),
    ('ADM', 'Admiral', 'Insurance'), ('PHNX', 'Phoenix Group', 'Insurance'), ('SDR', 'Schroders', 'Financials'), ('ICG', 'Intermediate Capital', 'Financials'),
    ('MNG', 'M&G', 'Financials'), ('WEIR', 'Weir Group', 'Industrials'), ('MRO', 'Melrose', 'Industrials'), ('DCC', 'DCC', 'Industrials'),
    ('ENT', 'Entain', 'Travel'), ('FRES', 'Fresnillo', 'Mining'), ('BME', 'B&M', 'Retail')]
INDIA_STOCKS = [('RELIANCE', 'Reliance Industries', 'Energy'), ('TCS', 'Tata Consultancy Services', 'IT'), ('HDFCBANK', 'HDFC Bank', 'Banks'), ('ICICIBANK', 'ICICI Bank', 'Banks'),
    ('INFY', 'Infosys', 'IT'), ('BHARTIARTL', 'Bharti Airtel', 'Telecoms'), ('SBIN', 'State Bank of India', 'Banks'), ('ITC', 'ITC', 'Consumer Staples'),
    ('LT', 'Larsen & Toubro', 'Industrials'), ('HINDUNILVR', 'Hindustan Unilever', 'Consumer Staples'), ('KOTAKBANK', 'Kotak Mahindra Bank', 'Banks'), ('AXISBANK', 'Axis Bank', 'Banks'),
    ('BAJFINANCE', 'Bajaj Finance', 'Financials'), ('BAJAJFINSV', 'Bajaj Finserv', 'Financials'), ('HCLTECH', 'HCL Technologies', 'IT'), ('WIPRO', 'Wipro', 'IT'),
    ('TECHM', 'Tech Mahindra', 'IT'), ('MARUTI', 'Maruti Suzuki', 'Autos'), ('M&M', 'Mahindra & Mahindra', 'Autos'), ('BAJAJ-AUTO', 'Bajaj Auto', 'Autos'),
    ('EICHERMOT', 'Eicher Motors', 'Autos'), ('HEROMOTOCO', 'Hero MotoCorp', 'Autos'), ('SUNPHARMA', 'Sun Pharma', 'Health Care'), ('DRREDDY', "Dr. Reddy's", 'Health Care'),
    ('CIPLA', 'Cipla', 'Health Care'), ('APOLLOHOSP', 'Apollo Hospitals', 'Health Care'), ('DIVISLAB', "Divi's Laboratories", 'Health Care'), ('ASIANPAINT', 'Asian Paints', 'Materials'),
    ('ULTRACEMCO', 'UltraTech Cement', 'Materials'), ('GRASIM', 'Grasim', 'Materials'), ('TATASTEEL', 'Tata Steel', 'Metals'), ('JSWSTEEL', 'JSW Steel', 'Metals'),
    ('HINDALCO', 'Hindalco', 'Metals'), ('COALINDIA', 'Coal India', 'Energy'), ('ONGC', 'ONGC', 'Energy'), ('BPCL', 'Bharat Petroleum', 'Energy'),
    ('IOC', 'Indian Oil', 'Energy'), ('GAIL', 'GAIL', 'Energy'), ('NTPC', 'NTPC', 'Utilities'), ('POWERGRID', 'Power Grid', 'Utilities'),
    ('ADANIENT', 'Adani Enterprises', 'Industrials'), ('ADANIPORTS', 'Adani Ports', 'Industrials'), ('TITAN', 'Titan', 'Consumer'), ('NESTLEIND', 'Nestle India', 'Consumer Staples'),
    ('BRITANNIA', 'Britannia', 'Consumer Staples'), ('TATACONSUM', 'Tata Consumer', 'Consumer Staples'), ('HDFCLIFE', 'HDFC Life', 'Insurance'), ('SBILIFE', 'SBI Life', 'Insurance'),
    ('INDUSINDBK', 'IndusInd Bank', 'Banks'), ('BEL', 'Bharat Electronics', 'Industrials'), ('TRENT', 'Trent', 'Consumer'), ('SHRIRAMFIN', 'Shriram Finance', 'Financials'),
    ('DLF', 'DLF', 'Real Estate'), ('PIDILITIND', 'Pidilite', 'Materials'), ('SIEMENS', 'Siemens India', 'Industrials'), ('HAL', 'Hindustan Aeronautics', 'Industrials'),
    ('VEDL', 'Vedanta', 'Metals'), ('BANKBARODA', 'Bank of Baroda', 'Banks'), ('PNB', 'Punjab National Bank', 'Banks'), ('DABUR', 'Dabur', 'Consumer Staples'),
    ('GODREJCP', 'Godrej Consumer', 'Consumer Staples'), ('HAVELLS', 'Havells', 'Industrials'), ('AMBUJACEM', 'Ambuja Cements', 'Materials'), ('TVSMOTOR', 'TVS Motor', 'Autos'),
    ('CHOLAFIN', 'Cholamandalam', 'Financials'), ('LTIM', 'LTIMindtree', 'IT'), ('DMART', 'Avenue Supermarts', 'Retail'), ('IRCTC', 'IRCTC', 'Travel')]


# ---------------------------------------------------------------- crypto: Binance public market data (no key needed)
BINANCE = ["https://api.binance.com", "https://api.binance.us"]      # the second answers where the first is not offered
STABLE = {"USDC", "FDUSD", "TUSD", "DAI", "USDP", "BUSD", "EUR", "GBP", "AEUR", "USD1", "USDE", "PYUSD", "XUSD", "BFUSD", "EURI"}
CRYPTO_DEMO = ["BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "AVAX", "LINK", "TRX", "DOT", "LTC", "BCH", "NEAR", "UNI",
               "ATOM", "APT", "ARB", "OP", "SUI", "AAVE", "FIL", "INJ", "TON", "HBAR"]


def _binance(path, params, limiter):
    last = None
    for host in BINANCE:
        limiter.acquire()
        try:
            r = requests.get(host + path, params=params, timeout=20, headers={"User-Agent": sources.UA})
        except requests.RequestException as e:
            last = e
            continue
        if r.status_code in (418, 429):              # Binance's "slow down"
            limiter.throttled()
            continue
        if r.status_code == 200:
            limiter.success()
            return r.json()
        last = RuntimeError(f"Binance HTTP {r.status_code}")      # 451 = not offered in your country: try the next host
    raise last or RuntimeError("Binance did not answer")


def pick_usdt(tickers, top=150):
    """The most-traded coins quoted in USDT from Binance's 24-hour ticker list: no stablecoins, no leveraged tokens."""
    rows = []
    for t in tickers:
        s = str(t.get("symbol", ""))
        base = s[:-4]
        if not s.endswith("USDT") or base in STABLE or base.endswith(("UP", "DOWN", "BULL", "BEAR")) or not base.isalnum():
            continue
        try:
            rows.append((float(t.get("quoteVolume") or 0), s, base, float(t.get("lastPrice") or 0)))
        except (TypeError, ValueError):
            continue
    rows.sort(reverse=True)
    return [{"ticker": s, "name": base, "sector": "Crypto", "industry": "Top 25 by volume" if i < 25 else "Top 100 by volume" if i < 100 else "Others",
             "mcap": 0, "price": px, "ipo": None} for i, (_, s, base, px) in enumerate(rows[:top]) if px > 0]


def crypto_universe(limiter, st, log):
    rows = pick_usdt(_binance("/api/v3/ticker/24hr", {}, limiter))
    log(f"Crypto: {len(rows)} coins from Binance, by 24-hour volume")
    return rows


def klines_to_df(rows):
    """Binance daily klines [[open time ms, open, high, low, close, volume, ...], ...] as the app's OHLCV DataFrame."""
    if not rows:
        return None
    df = pd.DataFrame([r[:6] for r in rows], columns=["t", "Open", "High", "Low", "Close", "Volume"])
    df.index = pd.to_datetime(df.pop("t").astype("int64"), unit="ms").dt.normalize().values
    df = df.astype("float64")
    return df[~df.index.duplicated(keep="last")]


def binance_history(symbol, limiter, start=None, period="2y"):
    """Daily bars from Binance (1,000 per request, so long periods take a few)."""
    days = 36500 if period == "max" else int(float(period[:-1]) * 366) if period.endswith("y") else 732
    since = pd.Timestamp(start) if start is not None else pd.Timestamp.now().normalize() - pd.Timedelta(days=days)
    out, t0 = [], int(since.timestamp() * 1000)
    for _ in range(12):                              # at most 12,000 days
        try:
            rows = _binance("/api/v3/klines", {"symbol": symbol, "interval": "1d", "startTime": t0, "limit": 1000}, limiter)
        except RateLimited:
            raise
        except Exception:  # noqa: unknown symbol, network
            break
        out += rows
        if len(rows) < 1000:
            break
        t0 = rows[-1][0] + 86_400_000
    return klines_to_df(out)


# ---------------------------------------------------------------- fixed lists of Yahoo symbols
COMMODITIES = [("GC=F", "Gold", "Metals"), ("SI=F", "Silver", "Metals"), ("HG=F", "Copper", "Metals"), ("PL=F", "Platinum", "Metals"),
               ("PA=F", "Palladium", "Metals"), ("ALI=F", "Aluminium", "Metals"),
               ("CL=F", "Crude oil (WTI)", "Energy"), ("BZ=F", "Crude oil (Brent)", "Energy"), ("NG=F", "Natural gas", "Energy"),
               ("RB=F", "Gasoline", "Energy"), ("HO=F", "Heating oil", "Energy"),
               ("ZC=F", "Corn", "Grains"), ("ZW=F", "Wheat", "Grains"), ("KE=F", "Wheat (KC)", "Grains"), ("ZS=F", "Soybeans", "Grains"),
               ("ZM=F", "Soybean meal", "Grains"), ("ZL=F", "Soybean oil", "Grains"), ("ZO=F", "Oats", "Grains"), ("ZR=F", "Rough rice", "Grains"),
               ("KC=F", "Coffee", "Softs"), ("SB=F", "Sugar", "Softs"), ("CC=F", "Cocoa", "Softs"), ("CT=F", "Cotton", "Softs"),
               ("OJ=F", "Orange juice", "Softs"), ("LBR=F", "Lumber", "Softs"),
               ("LE=F", "Live cattle", "Livestock"), ("GF=F", "Feeder cattle", "Livestock"), ("HE=F", "Lean hogs", "Livestock")]
FOREX = [(a + b + "=X", f"{a}/{b}", g) for a, b, g in (
    ("EUR", "USD", "Majors"), ("GBP", "USD", "Majors"), ("USD", "JPY", "Majors"), ("USD", "CHF", "Majors"), ("AUD", "USD", "Majors"),
    ("USD", "CAD", "Majors"), ("NZD", "USD", "Majors"),
    ("EUR", "GBP", "Crosses"), ("EUR", "JPY", "Crosses"), ("EUR", "CHF", "Crosses"), ("EUR", "AUD", "Crosses"), ("EUR", "CAD", "Crosses"),
    ("GBP", "JPY", "Crosses"), ("GBP", "CHF", "Crosses"), ("GBP", "AUD", "Crosses"), ("AUD", "JPY", "Crosses"), ("AUD", "NZD", "Crosses"),
    ("CAD", "JPY", "Crosses"), ("CHF", "JPY", "Crosses"), ("NZD", "JPY", "Crosses"),
    ("USD", "INR", "Emerging"), ("USD", "CNY", "Emerging"), ("USD", "MXN", "Emerging"), ("USD", "BRL", "Emerging"), ("USD", "ZAR", "Emerging"),
    ("USD", "TRY", "Emerging"), ("USD", "KRW", "Emerging"), ("USD", "SGD", "Emerging"), ("USD", "HKD", "Emerging"), ("USD", "IDR", "Emerging"),
    ("USD", "THB", "Emerging"), ("USD", "PLN", "Emerging"), ("USD", "SEK", "Emerging"), ("USD", "NOK", "Emerging"))]

MARKETS = {
    "us": {"name": "US Stock Market", "stocks": True, "tabs": ALL_TABS, "vix": "^VIX", "source": "Yahoo Finance", "unit": "shares",
           "bench": [["SPY", "S&P 500 (SPY)"], ["QQQ", "Nasdaq 100 (QQQ)"], ["DIA", "Dow Jones (DIA)"], ["IWM", "Russell 2000 (IWM)"]]},
    "crypto": {"name": "Crypto", "year": 365, "tabs": BASIC_TABS, "source": "Binance", "unit": "units", "universe": crypto_universe, "history": binance_history,
               "symbols": [(c + "USDT", c, "Crypto") for c in CRYPTO_DEMO],      # only used for the demo data
               "bench": [["BTCUSDT", "Bitcoin (BTC/USDT)"], ["ETHUSDT", "Ethereum (ETH/USDT)"]]},
    "commodities": {"name": "Commodities", "tabs": BASIC_TABS, "source": "Yahoo Finance (futures)", "unit": "units", "symbols": COMMODITIES,
                    "bench": [["GC=F", "Gold"], ["CL=F", "Crude oil (WTI)"], ["HG=F", "Copper"]]},
    "forex": {"name": "Forex", "tabs": BASIC_TABS, "source": "Yahoo Finance", "unit": "units", "symbols": FOREX,
              "bench": [["DX-Y.NYB", "US Dollar Index"], ["EURUSD=X", "EUR/USD"], ["USDJPY=X", "USD/JPY"]]},
    # Not a market of its own: rule-based bots that run on the price caches of the markets above (scanner/bots.py).
    "bot": {"name": "DoomBot", "bot": True, "tabs": ["notes", "bagent", "bscreens", "bbacktest", "bdoombt", "bnautilus", "tv"], "source": "the price caches of your other markets", "unit": "units",
            "bench": [["SPY", "S&P 500 (SPY)"]], "symbols": []},
    # Two more stock exchanges, as Yahoo lists them (.L London, .NS India). Edit the lists at the top of this file: UK_STOCKS, INDIA_STOCKS.
    "uk": {"name": "UK Stock Market (FTSE)", "stocks": True, "tabs": STOCK_TABS, "source": "Yahoo Finance", "unit": "units", "vix": None,
           "bench": [["^FTSE", "FTSE 100"], ["^FTMC", "FTSE 250"]], "symbols": [(t + ".L", n, g) for t, n, g in UK_STOCKS]},
    "india": {"name": "Indian Stock Market (NSE)", "stocks": True, "tabs": STOCK_TABS, "source": "Yahoo Finance", "unit": "units", "vix": "^INDIAVIX",
              "bench": [["^NSEI", "Nifty 50"], ["^NSEBANK", "Nifty Bank"]], "symbols": [(t + ".NS", n, g) for t, n, g in INDIA_STOCKS]},
}
MARKETS = {k: v for k, v in MARKETS.items() if not k.startswith("_")}
CUR_ID, CUR, YEAR = "us", MARKETS["us"], 252


def universe(limiter, st, log):
    """The current market's symbols as the engine's rows; the benchmarks are always included."""
    m = CUR
    if "universe" in m and not sources.MOCK:
        rows = m["universe"](limiter, st, log)
    else:
        rows = [{"ticker": s, "name": n, "sector": g, "industry": g, "mcap": 0, "price": None, "ipo": None} for s, n, g in m["symbols"]]
    have = {r["ticker"] for r in rows}
    return rows + [{"ticker": s, "name": lab, "sector": "Benchmark", "industry": "Benchmark", "mcap": 0, "price": None, "ipo": None}
                   for s, lab in m["bench"] if s not in have]


def activate(mid):
    """Make `mid` the market every module works on. Called once, at the bottom of this file."""
    global CUR_ID, CUR, YEAR
    CUR_ID = mid if mid in MARKETS else "us"
    CUR = MARKETS[CUR_ID]
    YEAR = int(CUR.get("year", 252))
    sources.BENCHMARKS[:] = [s for s, _ in CUR["bench"]]
    sources.HISTORY_HOOK = None if sources.MOCK else CUR.get("history")
    return CUR


def index_only():
    """Benchmarks that are shown on the Market tab but kept out of the screens and backtests (index ETFs, indexes)."""
    if CUR_ID == "us":
        return set(sources.BENCHMARKS)
    return {s for s, _ in CUR["bench"]} - {x[0] for x in CUR.get("symbols", ())}


def public():
    """What the page needs to know about the markets."""
    return {"id": CUR_ID, "name": CUR["name"], "stocks": bool(CUR.get("stocks")), "bot": bool(CUR.get("bot")), "tabs": CUR["tabs"], "bench": CUR["bench"],
            "source": f"OpenBB ({sources.OPENBB})" if sources.OPENBB and not sources.HISTORY_HOOK and not sources.MOCK else CUR.get("source", ""), "unit": CUR.get("unit", "units"), "all": [[k, v["name"]] for k, v in MARKETS.items()]}


activate(os.environ.get("SCANNER_MARKET", "us"))      # app.py sets this from the saved choice before importing

if __name__ == "__main__":             # python -m scanner.markets : offline self-check
    df = klines_to_df([[1700000000000, "1", "2", "0.5", "1.5", "10", 0], [1700086400000, "1.5", "3", "1", "2", "20", 0]])
    assert list(df.columns) == ["Open", "High", "Low", "Close", "Volume"] and df["Close"].iloc[-1] == 2.0 and str(df.index[0])[:10] == "2023-11-14"
    assert klines_to_df([]) is None
    u = pick_usdt([{"symbol": "BTCUSDT", "quoteVolume": "9", "lastPrice": "5"}, {"symbol": "USDCUSDT", "quoteVolume": "99", "lastPrice": "1"},
                   {"symbol": "ETHBTC", "quoteVolume": "50", "lastPrice": "1"}, {"symbol": "BTCUPUSDT", "quoteVolume": "70", "lastPrice": "1"},
                   {"symbol": "ETHUSDT", "quoteVolume": "20", "lastPrice": "3"}, {"symbol": "DEADUSDT", "quoteVolume": "1", "lastPrice": "0"}])
    assert [r["ticker"] for r in u] == ["ETHUSDT", "BTCUSDT"], u
    for mid, m in MARKETS.items():
        assert m["bench"] and m["tabs"] and (mid == "us" or m.get("symbols") or m.get("bot")), mid
    import scanner.markets as live           # the copy scanner.metrics reads YEAR from
    from . import metrics
    days = pd.date_range("2024-01-01", periods=800)
    grow = pd.DataFrame({"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.001 ** pd.Series(range(800), index=days), "Volume": 1.0}, index=days)
    grow["High"] = grow["Low"] = grow["Close"]
    live.activate("crypto")
    r = metrics.compute_row(grow)
    assert live.YEAR == 365 and abs(r["y1"] - (1.001 ** 365 - 1) * 100) < 0.1 and abs(r["m1"] - (1.001 ** 30 - 1) * 100) < 0.1 and abs(r["w1"] - (1.001 ** 7 - 1) * 100) < 0.1, r
    assert abs(r["mom"] - (1.001 ** 335 - 1) * 100) < 0.1, r["mom"]            # 12 months ago to 1 month ago = 365 - 30 days
    live.activate("us")
    r = metrics.compute_row(grow)
    assert live.YEAR == 252 and abs(r["y1"] - (1.001 ** 252 - 1) * 100) < 0.1 and abs(r["m1"] - (1.001 ** 21 - 1) * 100) < 0.1, r
    activate("forex")
    assert sources.BENCHMARKS[0] == "DX-Y.NYB" and any(r["ticker"] == "EURUSD=X" for r in universe(None, {}, print)) and public()["id"] == "forex"
    assert index_only() == {"DX-Y.NYB"}
    activate("us")
    assert sources.BENCHMARKS == ["SPY", "QQQ", "DIA", "IWM"]
    print("markets ok:", ", ".join(v["name"] for v in MARKETS.values()))
