"""The Bot market (Markets menu > Bot): rule-based bots on daily bars, across the markets you tick.

  Screens        what each bot would hold or is watching today
  Backtest       the bot's rule replayed on the cached history, with the statistics that say how much to believe it
  Paper deploy   a bot started on today's bar and followed forward with pretend money: positions, trades, equity

Bots read the price caches of the other markets (data/, data/crypto/, ... or their demo copies) and never download
anything themselves: update a market's prices in that market, and its bots step forward. Nothing here places an order.

Every bot is one function that turns a table of closes into a table of target weights. The engine then earns
yesterday's weights on today's returns (no look-ahead) and charges a cost on every change of weight.

The rules and the statistics are scanner/quant.py; which rule answers which question for a bot follows the
"Quant Math" reference by Khairallah AL-Awady at OpenVibes (https://openvibes.si/quant-math). The numbers in
brackets below are its entries, and the notes of the same name in this market's Notes tab.

Add a bot: write weights_<kind>(close, p, year) -> (weights DataFrame, [detail rows]) and register it in KINDS.
"""
import json
import math
import os
import pickle
import re
import shutil
import threading
import time

import numpy as np
import pandas as pd

from . import markets, nautilus, quant, sources

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
DIR = os.path.join(ROOT, "bot")
COMMON = {"n": 30, "cost_bps": 5.0}          # symbols taken per market (the most traded); one-way cost per unit traded [17.1, 17.2]
KILL = 1.5                                   # a paper bot stops when its drawdown passes 1.5 x the backtest's worst [10.3]


# ---------------------------------------------------------------- prices: the other markets' caches, read-only
_CACHE = {}


def _path(mid, demo, name="prices.pkl"):
    return os.path.join(ROOT, *(("demo",) if demo else ()), *(() if mid == "us" else (mid,)), name)


def load_market(mid):
    """({symbol: OHLCV DataFrame}, is_demo) from that market's real cache, else its demo cache, else (None, False)."""
    for demo in (False, True):
        p = _path(mid, demo)
        if os.path.exists(p):
            mt = os.path.getmtime(p)
            if _CACHE.get(p, (None,))[0] != mt:
                with open(p, "rb") as f:                 # our own cache file, written by scanner/engine.py
                    _CACHE[p] = (mt, pickle.load(f))
            return _CACHE[p][1], demo
    return None, False


def _long(mid):
    """Longer price history for this market's bot symbols, if it was downloaded from the Backtest tab (download_history below)."""
    p = os.path.join(DIR, f"hist_{mid}.pkl")
    if not os.path.exists(p):
        return {}
    mt = os.path.getmtime(p)
    if _CACHE.get(p, (None,))[0] != mt:
        with open(p, "rb") as f:                         # our own file, written by download_history
            _CACHE[p] = (mt, pickle.load(f))
    return _CACHE[p][1]


def universe(mid, n, basket=None):
    """(closes of the n most-traded symbols, benchmark closes, {symbol: name}, is_demo) for one market, or None.
    With `basket` (a list of symbols) it is those symbols instead, as far as the cache has them."""
    prices, demo = load_market(mid)
    if not prices:
        return None
    m = markets.MARKETS[mid]
    bench = m["bench"][0][0]
    skip = {s for s, _ in m["bench"]} - ({x[0] for x in m.get("symbols", ())} if mid != "us" else set())      # index ETFs and pure indexes stay out
    latest = max(df.index[-1] for df in prices.values() if len(df))
    live = [(float((df["Close"] * df["Volume"]).iloc[-20:].mean()), t) for t, df in prices.items()
            if t not in skip and not t.startswith("^") and len(df) >= 300 and (latest - df.index[-1]).days <= 10]
    pick = [t for _, t in sorted(live, key=lambda x: (-x[0], x[1]))[: int(n)]]
    if basket:
        pick = [t for t in dict.fromkeys(basket) if t in prices and len(prices[t]) >= 60]
    try:
        with open(_path(mid, demo, "universe.json")) as f:
            names = {r["ticker"]: r.get("name") or "" for r in json.load(f).get("rows", [])}
    except (OSError, ValueError):
        names = {}
    long = {} if demo else _long(mid)
    best = lambda t: long[t] if t in long and len(long[t]) > len(prices[t]) and long[t].index[-1] >= prices[t].index[-1] - pd.Timedelta(days=10) else prices[t]
    b = best(bench)["Close"].rename(bench) if bench in prices else None
    return pd.DataFrame({t: best(t)["Close"] for t in pick}), b, names, demo


def panel(mids, n, basket=None):
    """Closes of every ticked market side by side on one calendar. Returns a dict, or raises ValueError when there is no data."""
    cols, meta, names, demo, bench, bmid = [], {}, {}, [], None, None
    for mid in mids:
        u = universe(mid, n, basket) if mid in markets.MARKETS and mid != "bot" else None
        if u is None or u[0].empty:
            continue
        cols.append(u[0])
        meta.update({t: mid for t in u[0].columns})
        names.update(u[2])
        demo += [mid] if u[3] else []
        if bench is None and u[1] is not None:
            bench, bmid = u[1], mid
    if not cols and basket:
        raise ValueError("None of the basket's symbols are in the cached prices of the ticked markets. Tick the market they belong to, and update its prices there first.")
    if not cols:
        raise ValueError("No prices for the ticked markets yet. Open one of them in the Markets menu and let it load (demo data is enough to try this).")
    close = pd.concat(cols, axis=1).sort_index().ffill(limit=5)
    close = close.loc[:, ~close.columns.duplicated()]
    span = max(1.0, (close.index[-1] - close.index[0]).days / 365.25)
    return {"close": close, "meta": meta, "names": names, "demo": demo, "year": len(close) / span,          # year: bars a year on this calendar (252, or 365 with crypto)
            "bench": None if bench is None else bench.reindex(close.index.union(bench.index)).ffill(),          # its own full history, on the shared calendar
            "bench_market": bmid}


# ---------------------------------------------------------------- the bots: closes -> target weights
def _risk_scale(close, year, target, cap=2.0):
    """Volatility targeting [11.3] with the EWMA estimate [2.3]: weight multiplier so each position runs at `target` yearly volatility."""
    r = close.pct_change()
    vol = np.sqrt((r ** 2).ewm(alpha=0.06, adjust=False).mean().shift(1)) * math.sqrt(year)        # lambda 0.94; shift: only earlier bars
    return (target / vol).clip(upper=cap).where(vol > 0), vol


def _cap_gross(w, limit=1.0):
    return w.div((w.abs().sum(axis=1) / limit).clip(lower=1.0), axis=0)          # never more than 1x the capital in total


def weights_zscore(close, p, year):
    """Buy what is stretched far below its own average, short what is far above, close when it comes back [3.1, 6.3]."""
    lp = np.log(close)
    z = (lp - lp.rolling(int(p["window"])).mean()) / lp.rolling(int(p["window"])).std()
    pos = pd.DataFrame({c: quant.spread_positions(z[c].values, p["z_in"], p["z_out"]) for c in close}, index=close.index)
    scale, vol = _risk_scale(close, year, p["target_vol"])
    w = _cap_gross((pos * scale / p["slots"]).fillna(0.0))
    watch = lambda v: "Short" if v > p["z_in"] else "Long" if v < -p["z_in"] else "Watch short" if v > p["z_in"] - 0.5 else "Watch long" if v < -p["z_in"] + 0.5 else "Flat"
    rows = [{"sym": c, "ind": z[c].iloc[-1], "ind_name": "z-score", "vol": vol[c].iloc[-1],
             "signal": ("Long" if pos[c].iloc[-1] > 0 else "Short" if pos[c].iloc[-1] < 0 else watch(z[c].iloc[-1])) if z[c].iloc[-1] == z[c].iloc[-1] else "No data",
             "why": f"z {z[c].iloc[-1]:+.2f}: enters beyond ±{p['z_in']:g}, leaves inside ±{p['z_out']:g}"} for c in close]
    return w, rows


def weights_ma_cross(close, p, year):
    """Long while the fast average is above the slow one, short while below [8.1]."""
    f, s = close.ewm(span=int(p["fast"]), adjust=False).mean(), close.ewm(span=int(p["slow"]), adjust=False).mean()
    pos = np.sign(f - s).where(close.notna() & (close.notna().cumsum() > p["slow"]), 0.0)
    scale, vol = _risk_scale(close, year, p["target_vol"])
    w = _cap_gross((pos * scale).div(close.notna().sum(axis=1).clip(lower=1), axis=0).fillna(0.0))
    gap = (f / s - 1) * 100
    rows = [{"sym": c, "ind": gap[c].iloc[-1], "ind_name": "fast vs slow %", "vol": vol[c].iloc[-1], "signal": "Long" if pos[c].iloc[-1] > 0 else "Short" if pos[c].iloc[-1] < 0 else "Flat",
             "why": f"{int(p['fast'])}-bar average is {gap[c].iloc[-1]:+.1f}% against the {int(p['slow'])}-bar: flips when they cross"} for c in close]
    return w, rows


def weights_tsmom(close, p, year):
    """Long what has risen over the lookback, short what has fallen, every position at the same risk [8.2]."""
    past = np.log(close).diff().rolling(int(p["lookback"])).sum()
    pos = np.sign(past).fillna(0.0)
    scale, vol = _risk_scale(close, year, p["target_vol"])
    w = _cap_gross((pos * scale).div(close.notna().sum(axis=1).clip(lower=1), axis=0).fillna(0.0))
    rows = [{"sym": c, "ind": (math.exp(past[c].iloc[-1]) - 1) * 100 if past[c].iloc[-1] == past[c].iloc[-1] else None, "ind_name": f"{int(p['lookback'])}-bar return %", "vol": vol[c].iloc[-1],
             "signal": "Long" if pos[c].iloc[-1] > 0 else "Short" if pos[c].iloc[-1] < 0 else "Flat", "why": "follows the sign of its own past return: flips when that return crosses zero"} for c in close]
    return w, rows


def weights_xsmom(close, p, year):
    """Rank everything by past return, own the top half and short the bottom half in proportion to rank, re-rank every `hold` bars [8.3]."""
    skip, hold = int(p["skip"]), max(1, int(p["hold"]))
    past = close.shift(skip) / close.shift(skip + int(p["lookback"])) - 1                 # skip the latest bars: they tend to reverse
    centred = past.rank(axis=1).sub((past.notna().sum(axis=1) + 1) / 2, axis=0)
    w = centred.div(centred.abs().sum(axis=1).replace(0, np.nan), axis=0)
    w = w.iloc[::hold].reindex(close.index).ffill().fillna(0.0)                           # held between rebalances
    nxt = hold - (len(close) - 1) % hold
    rows = [{"sym": c, "ind": past[c].iloc[-1] * 100 if past[c].iloc[-1] == past[c].iloc[-1] else None, "ind_name": f"{int(p['lookback'])}-bar return %", "vol": None,
             "signal": "Long" if w[c].iloc[-1] > 0 else "Short" if w[c].iloc[-1] < 0 else "Flat", "why": f"rank-weighted against the others; next re-rank in {nxt} bar{'s' if nxt != 1 else ''}"} for c in close]
    return w, rows


def select_pairs(lp, meta, max_pairs=8):
    """Pairs to trade, from a window of log prices: highly correlated [4.2], hedge ratio by regression [5.1, 6.2], and a spread
    that passes the stationarity test [6.1] and closes half a gap within 60 bars [6.4]. Each symbol is used once, pairs stay inside one market."""
    out, used = [], set()
    for mid in dict.fromkeys(meta.values()):
        x = lp[[c for c in lp if meta[c] == mid]].dropna(axis=1)
        if x.shape[1] < 2 or len(x) < 60:
            continue
        corr = x.diff().corr().values
        cand = sorted(((corr[i, j], i, j) for i in range(len(corr)) for j in range(i)), reverse=True)[:80]
        found = 0
        for c, i, j in cand:
            y, xx = x.columns[i], x.columns[j]
            if found >= max_pairs or c != c or y in used or xx in used:
                continue
            a, b, _ = quant.ols(x[xx].values, x[y].values)
            spread = x[y].values - a - b * x[xx].values
            st, hl = quant.df_stat(spread), quant.half_life(spread)
            if b > 0 and st < quant.DF_5PCT and hl and hl <= 60:
                out.append({"y": y, "x": xx, "beta": round(b, 4), "corr": round(float(c), 3), "df": round(st, 2), "half_life": round(hl, 1), "market": mid})
                used |= {y, xx}
                found += 1
    return out


def weights_pairs(close, p, year, pairs=()):
    """For each pair: long y and short beta x when their spread is unusually low, the reverse when high, flat when normal [6.2, 6.3]."""
    lp, w, rows = np.log(close), pd.DataFrame(0.0, index=close.index, columns=close.columns), []
    pairs = [q for q in pairs if q["y"] in close and q["x"] in close]
    for q in pairs:
        z = quant.rolling_z(lp[q["y"]] - q["beta"] * lp[q["x"]], int(p["window"]))
        pos = pd.Series(quant.spread_positions(z.values, p["z_in"], p["z_out"]), index=close.index)
        k = 1 / (len(pairs) * (1 + abs(q["beta"])))                                      # equal money per pair, split y : beta x
        w[q["y"]] += pos * k
        w[q["x"]] -= pos * k * q["beta"]
        v = z.iloc[-1]
        rows.append(dict(q, sym=q["y"], label=f"{q['y']} vs {q['x']}", ind=v, ind_name="spread z-score", vol=None,
                         signal="Long spread" if pos.iloc[-1] > 0 else "Short spread" if pos.iloc[-1] < 0 else "Flat",
                         why=f"spread z {v:+.2f} (hedge ratio {q['beta']:g}, half-life {q['half_life']:g} bars): enters beyond ±{p['z_in']:g}, leaves inside ±{p['z_out']:g}"))
    return w, rows


def weights_near_high(close, p, year):
    """On the first bar of each month, hold the `top` symbols that are within 5% of their one-year high, strongest six-month return first; equal money."""
    look = int(p["lookback"])
    score = (close / close.shift(look // 2) - 1).where(close >= 0.95 * close.rolling(look).max())
    month = close.index.to_period("M")
    first = np.r_[False, month[1:] != month[:-1]]                                        # known on the day itself: no peeking at the calendar ahead
    rank = score.rank(axis=1, ascending=False)
    pick = (rank <= p["top"]).astype(float)
    w = pick.div(pick.sum(axis=1).replace(0, np.nan), axis=0)[first].reindex(close.index).ffill().fillna(0.0)
    hi = (close / close.rolling(look).max() - 1) * 100
    rows = [{"sym": c, "ind": hi[c].iloc[-1], "ind_name": "vs 1-year high %", "vol": None, "signal": "Long" if w[c].iloc[-1] > 0 else "Watch long" if rank[c].iloc[-1] <= p["top"] else "Flat",
             "why": "held from the month's first bar while near its one-year high and among the strongest; the list is redrawn next month"} for c in close]
    return w, rows


def weights_sma_trend(close, p, year):
    """Hold the benchmark while it closed above its long simple moving average, otherwise cash. `close` is the benchmark alone."""
    sma = close.rolling(int(p["slow"])).mean()
    w = (close > sma).astype(float)
    gap = (close / sma - 1) * 100
    rows = [{"sym": c, "ind": gap[c].iloc[-1], "ind_name": f"vs {int(p['slow'])}-bar average %", "vol": None, "signal": "Long" if w[c].iloc[-1] > 0 else "Flat",
             "why": f"invested while the close is above its {int(p['slow'])}-bar simple average, in cash below it"} for c in close]
    return w, rows


def weights_basket(close, p, year):
    """Hold every symbol of the basket in equal money, rebalanced every bar. `close` is the basket alone (see universe)."""
    have = close.notna()
    w = have.div(have.sum(axis=1).replace(0, np.nan), axis=0).fillna(0.0)
    back = min(len(close) - 1, int(year))
    rows = [{"sym": c, "ind": (close[c].iloc[-1] / close[c].iloc[-1 - back] - 1) * 100, "ind_name": "one-year return %", "vol": float(close[c].pct_change().std() * math.sqrt(year)),
             "signal": "Long", "why": "one equal share of the basket"} for c in close]
    return w, rows


KINDS = {
    "basket": {"name": "Buy and hold a basket", "fn": weights_basket, "notes": ["4.4 Portfolio variance", "1.1 Simple return"],
               "desc": "Holds the symbols you list in equal money. This is where a Value tab portfolio lands when you press Backtest there.",
               "params": {}},
    "zscore": {"name": "Z-score mean reversion", "fn": weights_zscore, "notes": ["3.1 Z-score", "6.3 Spread z-score trading rule", "11.3 Volatility targeting", "2.3 EWMA volatility (RiskMetrics)"],
               "desc": "Buys what has fallen far below its own rolling average and shorts what has risen far above, then closes when it comes back.",
               "params": {"window": 60, "z_in": 2.0, "z_out": 0.5, "slots": 10, "target_vol": 0.15}},
    "pairs": {"name": "Pairs trading", "fn": weights_pairs, "notes": ["6.2 Engle–Granger cointegration", "6.1 Augmented Dickey–Fuller test", "6.3 Spread z-score trading rule", "6.4 Half-life of mean reversion", "4.2 Pearson correlation"],
              "desc": "Finds two symbols in the same market whose spread keeps returning to its average, and trades the spread when it is stretched.",
              "params": {"window": 60, "z_in": 2.0, "z_out": 0.5, "max_pairs": 8, "form": 252}},
    "ma_cross": {"name": "Moving-average crossover", "fn": weights_ma_cross, "notes": ["8.1 Moving averages (SMA and EMA)", "11.3 Volatility targeting"],
                 "desc": "Long while the fast exponential average is above the slow one, short while it is below.",
                 "params": {"fast": 20, "slow": 100, "target_vol": 0.15}},
    "tsmom": {"name": "Time-series momentum", "fn": weights_tsmom, "notes": ["8.2 Time-series momentum with vol scaling", "11.3 Volatility targeting"],
              "desc": "Long what has risen over the lookback and short what has fallen, with every position sized to the same risk. The classic lookback is 12 months; 126 bars fits a 2-year cache.",
              "params": {"lookback": 126, "target_vol": 0.15}},
    "near_high": {"name": "Near one-year highs", "fn": weights_near_high, "notes": ["8.3 Cross-sectional momentum", "1.1 Simple return"],
                  "desc": "Each month, holds the symbols within 5% of their one-year high that have the best six-month return, in equal money. Long only.",
                  "params": {"lookback": 252, "top": 10}},
    "sma_trend": {"name": "Benchmark above its 200-bar average", "fn": weights_sma_trend, "bench": True, "notes": ["8.1 Moving averages (SMA and EMA)"],
                  "desc": "Holds the first ticked market's benchmark while it closed above its 200-bar simple moving average, otherwise cash.",
                  "params": {"slow": 200}},
    "xsmom": {"name": "Cross-sectional momentum", "fn": weights_xsmom, "notes": ["8.3 Cross-sectional momentum"],
              "desc": "Ranks every symbol by past return, owns the winners and shorts the losers in equal money, and re-ranks on a schedule.",
              "params": {"lookback": 126, "skip": 5, "hold": 21}},
}
PARAM_LABELS = {"window": "Lookback (bars)", "z_in": "Enter beyond z", "z_out": "Leave inside z", "slots": "Positions at once", "target_vol": "Yearly volatility per position",
                "max_pairs": "Pairs per market", "form": "Bars used to pick pairs", "fast": "Fast average (bars)", "slow": "Slow average (bars)", "lookback": "Lookback (bars)",
                "skip": "Skip latest bars", "hold": "Re-rank every (bars)", "top": "Hold top N", "n": "Symbols per market", "cost_bps": "Cost per trade (bps, one way)"}


def clean(kind, params):
    """Parameters from the browser: known keys only, as positive numbers within sane bounds."""
    if kind not in KINDS:
        raise ValueError("Unknown bot.")
    p = dict(COMMON, **KINDS[kind]["params"])
    params = params if isinstance(params, dict) else {}
    for k, v in params.items():
        try:
            if k in p and v not in (None, "") and math.isfinite(float(v)) and float(v) >= 0:
                p[k] = float(v)
        except (TypeError, ValueError):
            pass
    p["n"] = max(4, min(120, int(p["n"])))
    if kind == "basket":                             # the one parameter that is not a number: a list of symbols
        got = params.get("basket")
        p["basket"] = [s for s in dict.fromkeys(str(x).strip().upper() for x in (got if isinstance(got, list) else []))if re.fullmatch(r"[A-Z0-9.\-^=&]{1,20}", s)][:60]
        if not p["basket"]:
            raise ValueError("Type the basket's symbols first (as the market writes them, for example SHEL.L or ITC.NS).")
    for k in ("window", "slots", "fast", "slow", "lookback", "hold", "form", "max_pairs", "top"):
        if k in p:
            p[k] = max(2, min(600, int(p[k])))
    return p


def run_weights(kind, pn, p, pairs=None):
    if KINDS[kind].get("bench"):                     # a rule on the benchmark itself: it becomes the only symbol
        if pn["bench"] is None:
            raise ValueError("The first ticked market has no benchmark prices cached yet.")
        b = pn["bench"].dropna()
        pn.update(close=b.to_frame(), meta={b.name: pn["bench_market"]}, bench=pn["bench"].reindex(b.index))
    if kind == "pairs":
        return weights_pairs(pn["close"], p, pn["year"], pairs or [])
    return KINDS[kind]["fn"](pn["close"], p, pn["year"])


# ---------------------------------------------------------------- the engine: yesterday's weights earn today's returns
def simulate(close, w, cost_bps):
    """Net return per bar [16.1]: sum of w_(t-1) * R_t, minus the one-way cost on every change of weight made the bar before [17.2].
    Returns (returns, turnover per bar)."""
    r = close.pct_change().fillna(0.0)
    held = w.shift(1).fillna(0.0)
    turn = (w.fillna(0.0) - held).abs().sum(axis=1)
    return (held * r).sum(axis=1) - cost_bps / 1e4 * turn.shift(1).fillna(0.0), turn


def report(r, bench_r, year, turn, trials=1):
    """Everything the Backtest tab shows about one return series. Percentages are in percent."""
    r = r.astype(float)
    n, years = len(r), len(r) / year
    if n < 30:
        raise ValueError("Not enough history after the warm-up to say anything. Use a shorter lookback, or load more history in that market.")
    pct = lambda x, d=1: None if x is None or x != x else round(x * 100, d)
    num = lambda x, d=2: None if x is None or x != x else round(float(x), d)
    sr, sd = quant.sharpe(r.values, year), r.std(ddof=1)
    mdd, growth, drag = quant.max_drawdown(r.values), quant.cagr(r.values, year), quant.vol_drag(r.values, year)
    var, es = quant.var_es(r.values)
    se = quant.sharpe_se(r.mean() / sd, n) * math.sqrt(year) if sd > 0 else None                        # 16.3, annualised
    out = {"years": num(years), "bars": n, "total": pct(float(np.prod(1 + r.values)) - 1), "cagr": pct(growth), "vol": pct(quant.volatility(r.values, year)),
           "sharpe": num(sr), "sharpe_lo": num(sr - 2 * se) if sr is not None and se else None, "sharpe_hi": num(sr + 2 * se) if sr is not None and se else None,
           "sortino": num(quant.sortino(r.values, year)), "maxdd": pct(mdd), "calmar": num(growth / mdd) if growth is not None and mdd > 0 else None,
           "t": num(quant.t_stat(r.values)), "sharpe_t": num(quant.sharpe_t(sr, years)), "psr": pct(quant.psr(r.values)),
           "kelly": num(drag["kelly"]), "drag": pct(drag["drag"]), "var95": pct(var, 2), "es95": pct(es, 2),
           "turnover": num(float(turn.mean() * year), 1), "cost_drag": None, "trials": trials, "fake": pct(quant.false_positive(trials), 0)}
    if bench_r is not None and bench_r.abs().sum() > 0:
        b = bench_r.astype(float).fillna(0.0)
        a, beta, r2 = quant.ols(b.values, r.values)
        out.update(beta=num(beta), alpha=pct(a * year), r2=pct(r2), ir=num(quant.information_ratio(r.values, b.values, year)),          # 5.2, 5.3, 5.4, 10.5
                   bench_cagr=pct(quant.cagr(b.values, year)), bench_sharpe=num(quant.sharpe(b.values, year)), bench_maxdd=pct(quant.max_drawdown(b.values)))
    return out


def scorecard(st, demo):
    """The gates a backtest has to clear before the strategy counts as solid. Every one must pass; each names the note that explains it."""
    ok = lambda v, test: v is not None and test(v)
    gates = [
        ("Real prices", not demo, "made-up demo prices" if demo else "real cached prices", "16.1 No look-ahead - trade on the next bar"),
        ("Makes money after costs", ok(st["cagr"], lambda v: v > 0), f"{st['cagr']}% a year after {st['cost_drag']}% a year of trading costs", "17.2 Annual cost drag from turnover"),
        ("Average result is not noise: t-statistic of 3 or more", ok(st["t"], lambda v: v >= 3), f"t = {st['t']}", "3.3 t-statistic of the mean"),
        ("Long enough record: Sharpe t-statistic of 2 or more", ok(st["sharpe_t"], lambda v: v >= 2), f"{st['sharpe_t']} over {st['years']} years", "3.4 t-stat of a Sharpe ratio"),
        ("Sharpe still positive at the low end of its range", ok(st["sharpe_lo"], lambda v: v > 0), f"{st['sharpe_lo']} to {st['sharpe_hi']}", "16.3 Standard error of the Sharpe ratio"),
        ("95% or more chance the true Sharpe is above zero", ok(st["psr"], lambda v: v >= 95), f"{st['psr']}%", "16.4 Probabilistic Sharpe ratio"),
        ("Not a product of many tries: under a 50% chance of a fake winner", st["fake"] < 50, f"run {st['trials']} of this rule: {st['fake']}%", "16.2 Multiple testing"),
        ("More than benchmark exposure: positive alpha", ok(st.get("alpha"), lambda v: v > 0), f"alpha {st.get('alpha')}% a year, beta {st.get('beta')}", "5.3 CAPM and Jensen's alpha"),
        ("Survivable: worst fall no deeper than 3 years of its return", ok(st["calmar"], lambda v: v >= 1 / 3), f"Calmar {st['calmar']} (worst fall {st['maxdd']}%)", "10.4 Calmar ratio"),
    ]
    return [{"name": n, "pass": bool(p), "detail": d, "note": note} for n, p, d, note in gates]


def _curve(r, bench_r):
    k = max(1, len(r) // 500)
    eq = np.cumprod(1 + r.values)
    out = {"d": [x.strftime("%Y-%m-%d") for x in r.index[::k]], "eq": [round(float(x), 4) for x in eq[::k]]}
    if bench_r is not None:
        out["bench"] = [round(float(x), 4) for x in np.cumprod(1 + bench_r.fillna(0.0).values)[::k]]
    return out


def _trials(kind):
    """How many backtests of this bot have been run on this computer [16.2]: every extra try makes a lucky result likelier."""
    os.makedirs(DIR, exist_ok=True)
    path = os.path.join(DIR, "trials.json")
    try:
        with open(path) as f:
            t = json.load(f)
    except (OSError, ValueError):
        t = {}
    t[kind] = int(t.get(kind, 0)) + 1
    with open(path, "w") as f:
        json.dump(t, f)
    return t[kind]


def _warmup(kind, p):
    return int({"zscore": p.get("window", 0), "pairs": p.get("form", 0) + p.get("window", 0), "ma_cross": p.get("slow", 0), "tsmom": p.get("lookback", 0),
                "xsmom": p.get("lookback", 0) + p.get("skip", 0), "near_high": p.get("lookback", 0) + 22, "sma_trend": p.get("slow", 0), "basket": 0}[kind]) + 1


def backtest(kind, mids, params, count=True):
    p = clean(kind, params)
    pn = panel(mids, p["n"], p.get("basket"))
    pairs = None
    if kind == "pairs":                              # pick the pairs on the first `form` bars only, trade them on the bars after: no hindsight
        close = pn["close"]
        if len(close) < p["form"] + p["window"] + 40:
            raise ValueError("Not enough history to pick pairs and then test them. Lower 'Bars used to pick pairs'.")
        pairs = select_pairs(np.log(close.iloc[: p["form"]]), pn["meta"], p["max_pairs"])
        if not pairs:
            raise ValueError("No pair passed the stationarity and half-life tests in the first window. Try more symbols per market, or other markets.")
    w, _ = run_weights(kind, pn, p, pairs)
    close = pn["close"]
    r, turn = simulate(close, w, p["cost_bps"])
    start = min(len(close) - 1, _warmup(kind, p) if kind != "pairs" else p["form"])
    r, turn = r.iloc[start:], turn.iloc[start:]
    bench_r = None if pn["bench"] is None else pn["bench"].reindex(close.index).ffill().pct_change().fillna(0.0).iloc[start:]
    st = report(r, bench_r, pn["year"], turn, _trials(kind) if count else 1)
    st["cost_drag"] = round(st["turnover"] * p["cost_bps"] / 100, 2)                      # % a year: turnover x one-way cost [17.2]
    checks = scorecard(st, pn["demo"])
    return {"kind": kind, "name": KINDS[kind]["name"], "params": p, "stats": st, "curve": _curve(r, bench_r), "pairs": pairs, "demo": pn["demo"],
            "checks": checks, "qualifies": all(c["pass"] for c in checks),
            "from": r.index[0].strftime("%Y-%m-%d"), "to": r.index[-1].strftime("%Y-%m-%d"), "symbols": close.shape[1],
            "bench": markets.MARKETS[next(m for m in mids if m in markets.MARKETS)]["bench"][0][1]}


def _rows(pn, w, rows, equity=None):
    """Detail rows for the page: add market, name, price and today's target weight."""
    close, out = pn["close"], []
    for x in rows:
        c = x["sym"]
        wt = float(w[c].iloc[-1])
        px = float(close[c].iloc[-1]) if close[c].iloc[-1] == close[c].iloc[-1] else None
        f = lambda v, d: None if v is None or v != v else round(float(v), d)
        nm = pn["names"].get(c, "")
        named = nm and "label" not in x and not markets.MARKETS[pn["meta"][c]].get("stocks")      # forex, futures, crypto: "EUR/CAD" reads better than "EURCAD=X"
        row = {"label": x.get("label") or (nm if named else c), "sym": c, "name": c if named else nm, "market": markets.MARKETS[pn["meta"][c]]["name"], "price": px,
               "ind": f(x.get("ind"), 2), "ind_name": x["ind_name"], "vol": f(x["vol"] * 100 if x.get("vol") is not None else None, 0), "signal": x["signal"],
               "why": x["why"], "weight": round(wt * 100, 2)}
        for k in ("x", "beta", "corr", "df", "half_life"):
            if k in x:
                row[k] = x[k]
        if "x" in x:
            row["weight_x"] = round(float(w[x["x"]].iloc[-1]) * 100, 2)
        if equity and px:
            row["value"], row["units"] = round(wt * equity), float(f"{wt * equity / px:.5g}")
        out.append(row)
    return out


def screen(kind, mids, params):
    """Screens tab: what the bot would hold today, and what it is close to trading."""
    p = clean(kind, params)
    pn = panel(mids, p["n"], p.get("basket"))
    pairs = select_pairs(np.log(pn["close"].iloc[-p["form"]:]), pn["meta"], p["max_pairs"]) if kind == "pairs" else None
    w, rows = run_weights(kind, pn, p, pairs)
    rows = _rows(pn, w, rows)
    rows.sort(key=lambda x: (x["signal"] in ("Flat", "No data"), -abs(x["weight"]), -abs(x["ind"] or 0)))
    return {"kind": kind, "name": KINDS[kind]["name"], "rows": rows, "asof": pn["close"].index[-1].strftime("%Y-%m-%d"), "demo": pn["demo"],
            "symbols": pn["close"].shape[1], "gross": round(float(w.iloc[-1].abs().sum()) * 100, 1), "net": round(float(w.iloc[-1].sum()) * 100, 1)}


# ---------------------------------------------------------------- paper bots
def _load():
    try:
        with open(os.path.join(DIR, "bots.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _save(bots):
    os.makedirs(DIR, exist_ok=True)
    tmp = os.path.join(DIR, "bots.json.tmp")
    with open(tmp, "w") as f:
        json.dump(bots, f)
    os.replace(tmp, os.path.join(DIR, "bots.json"))


def deploy(kind, mids, params, name="", equity=100000):
    """Start a paper bot on the latest bar. Its backtest's worst fall is kept as the kill-switch yardstick; pairs are fixed now."""
    p = clean(kind, params)
    mids = [m for m in mids if m in markets.MARKETS and m != "bot"]
    pn = panel(mids, p["n"], p.get("basket"))
    pairs = select_pairs(np.log(pn["close"].iloc[-p["form"]:]), pn["meta"], p["max_pairs"]) if kind == "pairs" else None
    if kind == "pairs" and not pairs:
        raise ValueError("No pair passes the tests right now, so there is nothing to deploy. Try more symbols per market, or other markets.")
    try:
        mdd = backtest(kind, mids, p, count=False)["stats"]["maxdd"]
    except ValueError:
        mdd = None
    bots = _load()
    bots.append({"id": f"b{int(time.time() * 1000)}", "name": str(name or KINDS[kind]["name"])[:60], "kind": kind, "markets": mids, "params": p, "pairs": pairs,
                 "equity": max(100.0, min(1e12, float(equity or 100000))), "start": pn["close"].index[-1].strftime("%Y-%m-%d"), "bt_maxdd": mdd,
                 "symbols": list(pn["close"].columns)})
    _save(bots[-30:])
    return bots[-1]


def remove(bot_id):
    _save([b for b in _load() if b["id"] != bot_id])


def state(bot):
    """What a paper bot is doing right now: replayed from its start date on the cached prices, so it needs no memory of its own."""
    p = bot["params"]
    pn = panel(bot["markets"], p["n"], p.get("basket"))
    keep = [c for c in bot.get("symbols") or pn["close"].columns if c in pn["close"]]            # the symbols it started with
    pn["close"] = pn["close"][keep]
    w, rows = run_weights(bot["kind"], pn, p, bot.get("pairs"))
    close = pn["close"]                              # after run_weights: a benchmark rule replaces the table with the benchmark alone
    r, _ = simulate(close, w, p["cost_bps"])
    live = r[r.index > pd.Timestamp(bot["start"])]
    eq = np.cumprod(1 + live.values) if len(live) else np.array([])
    dd = 1 - eq / np.maximum.accumulate(np.r_[1.0, eq])[1:] if len(eq) else np.array([])
    limit = KILL * bot["bt_maxdd"] / 100 if bot.get("bt_maxdd") else None
    hit = np.nonzero(dd > limit)[0] if limit else []
    halted = None
    if len(hit):                                     # kill switch [10.3]: flat from the bar after the limit was passed
        halted = live.index[hit[0]].strftime("%Y-%m-%d")
        live = live.where(live.index <= live.index[hit[0]], 0.0)
        eq = np.cumprod(1 + live.values)
        w = w.where(w.index < pd.Timestamp(halted), 0.0)
    equity = bot["equity"] * (float(eq[-1]) if len(eq) else 1.0)
    detail = [x for x in _rows(pn, w, rows, equity)]
    held = [x for x in detail if abs(x["weight"]) > 1e-9 or abs(x.get("weight_x") or 0) > 1e-9]
    sign = np.sign(w)
    for x in held:                                   # since when the position has had its present direction
        s = sign[x["sym"]].values
        i = len(s) - 1
        while i > 0 and s[i - 1] == s[-1]:
            i -= 1
        x["since"] = max(close.index[i].strftime("%Y-%m-%d"), bot["start"])          # a position the rule already wanted at deployment starts with the bot
    watching = [x for x in detail if x["signal"].startswith("Watch")]
    trades = []
    chg = sign.diff().fillna(0.0)
    for d in chg.index[chg.index > pd.Timestamp(bot["start"])]:
        for c in chg.columns[chg.loc[d] != 0]:
            now, was = sign.at[d, c], sign.at[d, c] - chg.at[d, c]
            trades.append({"date": d.strftime("%Y-%m-%d"), "sym": c, "action": ("Buy" if now > 0 else "Short" if now < 0 else "Close long" if was > 0 else "Cover short"),
                           "price": float(close.at[d, c]) if close.at[d, c] == close.at[d, c] else None})
    wl = w.iloc[-1]
    act = wl[wl != 0]
    risk = None
    if len(act):                                     # risk of today's book [4.3] and a one-day 95% loss limit from it [12.1]
        cov = close[act.index].pct_change().iloc[-60:].cov().fillna(0.0).values
        daily = quant.portfolio_vol(act.values, cov)
        risk = {"vol": round(daily * math.sqrt(pn["year"]) * 100, 1), "var95": round(quant.var_normal(daily) * equity)}
    doing = [f"{'HALTED' if halted else 'Running'} since {bot['start']}: {len(live)} bar{'s' if len(live) != 1 else ''} of prices so far, last bar {close.index[-1]:%Y-%m-%d}."]
    if halted:
        doing.append(f"Kill switch on {halted}: the fall from its high passed {KILL:g}x the backtest's worst ({bot['bt_maxdd']}%). It is flat and will stay flat.")
    elif not len(live):
        doing.append("Deployed on the latest bar. It takes its first positions at this bar's close and starts earning on the next bar: update prices in that market to step it forward.")
    for x in held[:40]:
        doing.append(f"{x['signal']} {x['label']} since {x['since']}, {abs(x['weight']):.1f}% of equity. {x['why']}.")
    for x in watching[:10]:
        doing.append(f"Watching {x['label']} ({x['signal'].lower()}): {x['why']}.")
    if not held and not halted:
        doing.append("Holding nothing: no symbol meets the entry rule today.")
    return {"id": bot["id"], "name": bot["name"], "kind": bot["kind"], "kind_name": KINDS[bot["kind"]]["name"], "markets": [markets.MARKETS[m]["name"] for m in bot["markets"]],
            "start": bot["start"], "asof": close.index[-1].strftime("%Y-%m-%d"), "equity0": bot["equity"], "equity": round(equity), "pl": round(equity - bot["equity"]),
            "ret": round((equity / bot["equity"] - 1) * 100, 2), "dd": round(float(dd[-1]) * 100, 2) if len(dd) else 0.0, "limit": round(limit * 100, 1) if limit else None,
            "halted": halted, "bars": len(live), "gross": round(float(wl.abs().sum()) * 100, 1), "net": round(float(wl.sum()) * 100, 1), "risk": risk,
            "positions": held, "watching": watching[:20], "trades": trades[-200:][::-1], "doing": doing, "demo": pn["demo"],
            "curve": {"d": [x.strftime("%Y-%m-%d") for x in live.index], "eq": [round(float(x) * bot["equity"]) for x in eq]}}


def paper():
    out = []
    for b in _load():
        try:
            out.append(state(b))
        except ValueError as e:
            out.append({"id": b["id"], "name": b["name"], "kind_name": KINDS.get(b["kind"], {}).get("name", b["kind"]), "error": str(e), "doing": [str(e)], "positions": [], "trades": []})
    return out


# ---------------------------------------------------------------- a longer history for backtests (optional)
HIST = {"running": False, "done": 0, "total": 0, "error": None, "years": None}


def download_history(mids, n, years, limiter, log=print):
    """Download `years` of daily bars for the bot symbols of each ticked market into data/bot/hist_<market>.pkl (1 request per symbol,
    through the shared rate limiter). Two years of cache is too short for most of the significance tests to say anything."""
    if HIST["running"]:
        return False
    if sources.MOCK:
        HIST.update(error="Demo mode: there is no real history to download.")
        return False
    jobs = []
    for mid in mids:
        prices, demo = load_market(mid) if mid in markets.MARKETS and mid != "bot" else (None, False)
        u = universe(mid, n) if prices and not demo else None
        if u is not None:
            jobs.append((mid, list(u[0].columns) + [markets.MARKETS[mid]["bench"][0][0]]))
    if not jobs:
        HIST.update(error="None of the ticked markets has real prices loaded yet (demo data cannot be extended).")
        return False
    HIST.update(running=True, done=0, total=sum(len(t) for _, t in jobs), error=None, years=years)

    def work():
        try:
            for mid, tick in jobs:
                fetch = markets.MARKETS[mid].get("history") or sources.fetch_history         # Binance for crypto, else Yahoo (or OpenBB)
                out = {}
                for t in dict.fromkeys(tick):
                    df = fetch(t, limiter, None, f"{years}y")
                    if df is not None and len(df):
                        out[t] = df
                    HIST["done"] += 1
                os.makedirs(DIR, exist_ok=True)
                tmp = os.path.join(DIR, f"hist_{mid}.pkl.tmp")
                with open(tmp, "wb") as f:
                    pickle.dump(out, f, protocol=pickle.HIGHEST_PROTOCOL)
                os.replace(tmp, os.path.join(DIR, f"hist_{mid}.pkl"))
                log(f"Bot history: {len(out)} symbols of {markets.MARKETS[mid]['name']}, {years} years")
        except Exception as e:  # noqa: rate limit, network
            HIST["error"] = f"{type(e).__name__}: {str(e)[:200]}"
        finally:
            HIST["running"] = False
    threading.Thread(target=work, daemon=True).start()
    return True


HANDOFF = os.path.join(DIR, "handoff.json")


def handoff(mid, symbols):
    """The Value tab's Backtest button: leave the portfolio where the Bot market finds it once (info below)."""
    os.makedirs(DIR, exist_ok=True)
    with open(HANDOFF, "w") as f:
        json.dump({"market": mid, "symbols": clean("basket", {"basket": symbols})["basket"]}, f)


def symbols(mid, n=40):
    u = universe(mid, n) if mid in markets.MARKETS and mid != "bot" else None
    return [] if u is None else [{"sym": c, "name": u[2].get(c, "")} for c in u[0].columns]


def _bars(mid, sym):
    prices, demo = load_market(mid) if mid in markets.MARKETS and mid != "bot" else (None, False)
    if not prices or sym not in prices:
        raise ValueError("That symbol is not in this market's cached prices.")
    return prices[sym], demo


def nautilus_run(mid, sym, fast, slow, cash):
    """NautilusTrader tab: its own example strategy on one cached symbol."""
    if not nautilus.status()["installed"]:
        raise ValueError("NautilusTrader is not installed.")
    if not int(fast) < int(slow):
        raise ValueError("The fast average must be shorter than the slow one.")
    df, demo = _bars(mid, sym)
    return dict(nautilus.ema_cross(df, max(2, int(fast)), max(3, int(slow)), max(100.0, float(cash))), sym=sym, demo=[mid] if demo else [])


def quotes(mid, sym, inventory, gamma, k, hours):
    """Hummingbot tab: Avellaneda-Stoikov quotes for one cached symbol [14.1, 14.2]. Worked in percent of the mid price so the
    same gamma and k suit any symbol: sigma is the daily move in percent, time is in days."""
    df, demo = _bars(mid, sym)
    c = df["Close"].dropna()
    gamma, k, hours, inventory = float(gamma), float(k), float(hours), float(inventory)
    if len(c) < 30 or not (0 < gamma <= 100 and 0 < k <= 1e6 and 0 <= hours <= 240 and abs(inventory) <= 1000):
        raise ValueError("Needs 30 bars of prices, a risk aversion up to 100, k above zero, up to 240 hours and an inventory within 1,000 lots.")
    mid_px, sigma = float(c.iloc[-1]), float(c.pct_change().iloc[-60:].std() * 100)
    r, bid, ask = quant.as_quotes(100.0, float(inventory), gamma, sigma, k, hours / 24)
    to = lambda x: mid_px * x / 100
    return {"sym": sym, "mid": mid_px, "sigma": round(sigma, 2), "reservation": to(r), "bid": to(bid), "ask": to(ask), "spread_pct": round(ask - bid, 4),
            "skew_pct": round(r - 100, 4), "asof": c.index[-1].strftime("%Y-%m-%d"), "demo": [mid] if demo else []}


def info():
    """What the Bot tabs need to draw their controls."""
    hand = None
    try:
        with open(HANDOFF) as f:
            hand = json.load(f)
        os.replace(HANDOFF, HANDOFF + ".done")        # once: the page takes it from here (replace, not delete: works on every system)
    except (OSError, ValueError):
        pass
    mk = []
    for mid, m in markets.MARKETS.items():
        if mid != "bot":
            prices, demo = load_market(mid)
            mk.append({"id": mid, "name": m["name"], "have": bool(prices), "demo": demo, "symbols": len(prices or {})})
    return {"handoff": hand, "nautilus": nautilus.status(), "hummingbot": {"docker": bool(shutil.which("docker")), "hbot": bool(shutil.which("hbot"))},
            "markets": mk, "labels": PARAM_LABELS, "common": COMMON, "kill": KILL, "history": dict(HIST, have=sorted(m["id"] for m in mk if _long(m["id"]))),
            "kinds": [{"id": k, "name": v["name"], "desc": v["desc"], "params": v["params"], "notes": v["notes"]} for k, v in KINDS.items()]}


if __name__ == "__main__":             # python -m scanner.bots : offline self-check on made-up prices (no files, no network)
    rng = np.random.default_rng(3)
    idx = pd.bdate_range("2022-01-03", periods=700)
    common = np.cumsum(rng.normal(0.0003, 0.01, 700))
    gap = np.zeros(700)
    for i in range(1, 700):
        gap[i] = 0.9 * gap[i - 1] + rng.normal(0, 0.01)
    close = pd.DataFrame({"UP": np.exp(np.cumsum(rng.normal(0.002, 0.01, 700))), "DOWN": np.exp(np.cumsum(rng.normal(-0.002, 0.01, 700))),
                          "A": 50 * np.exp(common), "B": 20 * np.exp(0.8 * common + gap), "NOISE": 30 * np.exp(np.cumsum(rng.normal(0, 0.02, 700)))}, index=idx)
    base = {"close": close, "meta": {c: "us" for c in close}, "names": {}, "demo": [], "year": 252.0, "bench": close["A"], "bench_market": "us"}
    for kind in KINDS:
        pn = dict(base)
        p = clean(kind, {"window": "40", "bogus": 1, "z_in": -5, "basket": ["up", "A", "A", "no good", "NOISE"]})
        assert "basket" not in p or p["basket"] == ["UP", "A", "NOISE"]
        assert "bogus" not in p and p.get("z_in", 2.0) == 2.0
        pairs = select_pairs(np.log(close.iloc[:300]), pn["meta"]) if kind == "pairs" else None
        w, rows = run_weights(kind, pn, p, pairs)
        cl = pn["close"]
        assert w.shape == cl.shape and float(w.abs().sum(axis=1).max()) <= 1.0 + 1e-9, kind
        r, turn = simulate(cl, w, 5)
        w2, _ = run_weights(kind, dict(base, close=close.iloc[:500], bench=close["A"].iloc[:500]), p, pairs)          # no look-ahead: history cut short gives the same earlier weights and returns
        r2, _ = simulate(cl.iloc[:500], w2, 5)
        assert np.allclose(w.iloc[:500].values, w2.values) and np.allclose(r.iloc[:500].values, r2.values), kind
        st = report(r.iloc[300:], close["A"].pct_change().fillna(0).iloc[300:], 252.0, turn.iloc[300:], trials=20)
        st["cost_drag"] = 0.1
        sc = scorecard(st, ["us"])
        assert len(sc) == 9 and not sc[0]["pass"] and not sc[6]["pass"] and scorecard(dict(st, trials=1, fake=5), [])[0]["pass"]          # demo data and 20 tries both fail
        assert st["fake"] == 64 and st["maxdd"] >= 0 and "beta" in st and len(_rows(pn, w, rows, 1e5)) == len(rows), kind
    pn = dict(base)
    wn, _ = weights_near_high(close, clean("near_high", {"top": 2}), 252.0)
    assert wn["UP"].iloc[-1] == 0.5 and wn["DOWN"].iloc[-1] == 0 and set(np.round(wn.sum(axis=1).unique(), 9)) <= {0.0, 1.0}          # long only, fully invested or in cash
    pr = select_pairs(np.log(close.iloc[:300]), pn["meta"])
    assert [(q["y"], q["x"]) for q in pr] in ([("B", "A")], [("A", "B")]) and pr[0]["half_life"] < 30, pr              # the built-in pair is found, nothing else
    wt, _ = weights_tsmom(close, clean("tsmom", {}), 252.0)
    assert wt["UP"].iloc[-1] > 0 > wt["DOWN"].iloc[-1]
    wx, _ = weights_xsmom(close, clean("xsmom", {}), 252.0)
    assert abs(wx.iloc[-1].sum()) < 1e-9 and wx["UP"].iloc[-1] > 0 > wx["DOWN"].iloc[-1]                                # money-neutral: longs equal shorts
    flat = pd.DataFrame({"X": [100.0] * 5}, index=idx[:5])
    rr, _ = simulate(flat, pd.DataFrame({"X": [0, 1, 1, 0, 0.0]}, index=idx[:5]), 10)
    assert np.allclose(rr.values, [0, 0, -0.001, 0, -0.001])                                                            # cost lands the bar after each change of weight
    wb, _ = weights_basket(close[["UP", "A"]], {}, 252.0)
    assert np.allclose(wb.sum(axis=1), 1.0) and np.allclose(wb.iloc[-1], 0.5)                 # equal money, fully invested
    try:
        clean("basket", {})
        raise AssertionError("an empty basket must be refused")
    except ValueError:
        pass
    print("bots ok:", ", ".join(v["name"] for v in KINDS.values()))
