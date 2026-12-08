"""DoomBT (DoomBot > DoomBT): is an optimised rule finding a real pattern, or fitting noise?

Four steps, after the Monte Carlo permutation tests published by neurotrader888 (github.com/neurotrader888/mcpt, MIT licence;
the method only, none of its code is used here):

  1  In-sample excellence           sweep the rule's settings over the first part of the history and keep the best
  2  In-sample permutation test     shuffle that history and sweep again, many times: how often does noise do as well?
  3  Walk-forward test              re-pick the settings on trailing history only, trade the next unseen stretch, roll on
  4  Walk-forward permutation test  shuffle only the unseen stretch and walk forward again, many times

The score is the profit factor: what the up bars made divided by what the down bars lost, after costs (1.0 = nothing).
A shuffle reorders the daily moves in the same order for every symbol, so each symbol keeps its own moves and ends at its real
price, and symbols still move together on a day; what is destroyed is the order: trends, reversals, volatility clusters.

The rules and the engine are scanner/bots.py. A run takes a while, so it works in a background thread (JOB below).
"""
import itertools
import threading
import time

import numpy as np
import pandas as pd

from . import bots, quant

RANGES = {"zscore": [("window", 20, 120), ("z_in", 1.0, 3.0)], "ma_cross": [("fast", 5, 50), ("slow", 60, 200)], "tsmom": [("lookback", 20, 250)],       # what to sweep by default
          "near_high": [("lookback", 120, 252), ("top", 3, 15)], "sma_trend": [("slow", 50, 250)], "xsmom": [("lookback", 40, 250), ("hold", 5, 60)], "outside": [("lookback", 10, 120)]}
MAX_COMBOS, MAX_PERMS, MAX_RUNS, DRAW, POINTS = 100, 1000, 40000, 120, 140          # DRAW: shuffled curves sent to the page; POINTS: points per curve
P_IN, P_WF = 0.01, 0.05                             # pass marks: 1% in-sample (the source's own habit), 5% walk-forward (fewer bars, so a looser bar: our choice)
JOB = {"running": False, "done": 0, "total": 0, "step": "", "error": None, "result": None, "stop": False, "started": 0.0}


class Stopped(Exception):
    pass


def _num(v, default, lo, hi):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return min(hi, max(lo, v)) if v == v else default


def _ratio(up, dn):
    """Profit factor from summed gains and summed losses (arrays). No losses: 99 if anything was made, else 1 (it never traded)."""
    return np.where(dn > 1e-12, up / np.where(dn > 1e-12, dn, 1.0), np.where(up > 1e-12, 99.0, 1.0))


def pf(r):
    return _ratio(np.where(r > 0, r, 0.0).sum(-1), np.where(r < 0, -r, 0.0).sum(-1))


def permute(close, start, rng):
    """Closes with the bar-to-bar log moves after bar `start` put in a random order, the same order for every column.
    Bars up to and including `start` are untouched, and every column still ends at its real last price."""
    lp = np.log(close.values)
    d = np.diff(lp, axis=0)
    d = np.vstack([d[:start], d[start:][rng.permutation(len(d) - start)]])
    return pd.DataFrame(np.exp(np.vstack([lp[:1], lp[0] + np.cumsum(d, axis=0)])), index=close.index, columns=close.columns)


def grid(kind, params, sweep):
    """([names of the swept settings], [one cleaned parameter dict per combination])."""
    if kind not in RANGES:
        raise ValueError("DoomBT needs a rule with settings to optimise: pairs trading, the basket and the combination have none it can sweep.")
    base, axes = bots.clean(kind, params), {}
    for s in (sweep if isinstance(sweep, list) else [])[:2]:
        if isinstance(s, dict) and s.get("p") in bots.KINDS[kind]["params"] and s["p"] != "target_vol":
            lo, hi = _num(s.get("lo"), 0, 0, 1e4), _num(s.get("hi"), 0, 0, 1e4)
            axes[s["p"]] = np.linspace(min(lo, hi), max(lo, hi), int(_num(s.get("steps"), 6, 2, 20)))
    if not axes:
        raise ValueError("Pick at least one setting to sweep.")
    names, combos = list(axes), {}
    for vals in itertools.product(*axes.values()):
        p = bots.clean(kind, dict(base, **{k: round(float(v), 3) for k, v in zip(names, vals)}))
        if not (kind == "ma_cross" and p["fast"] >= p["slow"]):
            combos[tuple(p[k] for k in names)] = p              # the dict drops repeats made by rounding to whole bars
    if len(combos) < 2:
        raise ValueError("That sweep leaves fewer than two different settings to compare. Widen the range.")
    if len(combos) > MAX_COMBOS:
        raise ValueError(f"That sweep is {len(combos)} combinations; the limit is {MAX_COMBOS}. Use fewer steps.")
    return names, list(combos.values())


def prices(kind, mids, p):
    """(closes with no gaps, the panel they came from). Symbols that start late are dropped, so every bar can be shuffled."""
    pn = bots.panel(mids, p["n"])
    if bots.KINDS[kind].get("bench"):
        if pn["bench"] is None:
            raise ValueError("The first ticked market has no benchmark prices cached yet.")
        close = pn["bench"].dropna().to_frame()
    else:
        first = pn["close"].apply(pd.Series.first_valid_index).dropna().sort_values()
        close = pn["close"].loc[first.iloc[int(0.8 * (len(first) - 1))]:].ffill().dropna(axis=1)           # start where 80% of the symbols have a price; the rest go
    close = close.loc[:, (close > 0).all()]
    if close.shape[1] < 1:
        raise ValueError("No symbol has a full price history in the ticked markets.")
    return close, pn


def returns(close, kind, combos, year, tick=lambda: None, ok=None):
    """Net return per bar of every combination on these closes: an array of combinations x bars."""
    fn, out = bots.KINDS[kind]["fn"], []
    for p in combos:
        tick()
        out.append(bots.simulate(close, fn(close, p, year, ok)[0], p["cost_bps"])[0].values)
    return np.array(out)


def walk(R, warm, train, step):
    """Walk forward over R (combinations x bars): before each stretch of `step` bars, take the combination with the best profit
    factor over the `train` bars just before it, and earn that combination's returns on the stretch. Returns (returns from bar
    `train` on, [combination picked per stretch]). Every rule is causal (bots.py checks it), so a combination's return on bar t is what it
    would have earned trading live with only the bars before t.
    shortcut: the trade from the old combination's book to the new one at each re-pick is not charged; add it if re-picks get frequent."""
    up, dn = np.cumsum(np.where(R > 0, R, 0.0), axis=1), np.cumsum(np.where(R < 0, -R, 0.0), axis=1)
    out, picks = np.zeros(R.shape[1] - train), []
    for t in range(train, R.shape[1], step):
        a = max(warm, t - train)
        j = int(np.argmax(_ratio(up[:, t - 1] - up[:, a - 1], dn[:, t - 1] - dn[:, a - 1])))
        out[t - train: t - train + step] = R[j, t: t + step]
        picks.append(j)
    return out, picks


def _curve(r):
    """Cumulative log return, thinned to at most POINTS points (the last bar always kept)."""
    c = np.cumsum(np.log1p(np.clip(r, -0.99, None)))
    i = np.unique(np.r_[np.arange(0, len(c), -(-len(c) // POINTS)), len(c) - 1])
    return [round(float(x), 4) for x in c[i]]


def _dates(idx):
    i = np.unique(np.r_[np.arange(0, len(idx), -(-len(idx) // POINTS)), len(idx) - 1])
    return [idx[k].strftime("%Y-%m-%d") for k in i]


def plan(kind, mids, params, sweep, train_pct=80, step=21, perms=200, hold=0.0):
    """Check the request and load the prices; raises ValueError with a plain message. Returns what run() needs.
    `hold`: the share of the newest bars to leave out altogether (scanner/lab.py keeps them for one final test)."""
    names, combos = grid(kind, params, sweep)
    perms, step = int(_num(perms, 200, 20, MAX_PERMS)), int(_num(step, 21, 5, 252))
    if len(combos) * (2 * perms + 1) > MAX_RUNS:
        raise ValueError(f"{len(combos)} combinations x {perms} shuffles x 2 tests is {len(combos) * 2 * perms:,} backtests; the limit is {MAX_RUNS:,}. Use fewer steps or fewer shuffles.")
    close, pn = prices(kind, mids, combos[0])
    close = close.iloc[: len(close) - int(len(close) * hold)]
    warm, train = max(bots._warmup(kind, p) for p in combos), int(len(close) * _num(train_pct, 80, 30, 90) / 100)
    if train - warm < 100 or len(close) - train < max(40, step):
        raise ValueError(f"Not enough history: {len(close)} bars, of which the longest lookback uses {warm} before the first trade. Download 10 years of history on the Backtest tab, or sweep shorter lookbacks.")
    return {"kind": kind, "names": names, "combos": combos, "close": close, "ok": pn["ok"].reindex(index=close.index, columns=close.columns), "year": pn["year"], "demo": pn["demo"], "warm": warm, "train": train, "step": step, "perms": perms}


def run(pl, tick=lambda: None, stage=lambda s: None, seed=None):
    kind, names, combos, close, year, warm, train, step, perms = (pl[k] for k in ("kind", "names", "combos", "close", "year", "warm", "train", "step", "perms"))
    rng, label = np.random.default_rng(seed), lambda p: {k: p[k] for k in names}
    stats = lambda r: {"pf": round(float(pf(r)), 3), "total": round(float(np.prod(1 + r) - 1) * 100, 1), "sharpe": None if quant.sharpe(r, year) is None else round(float(quant.sharpe(r, year)), 2)}
    pval = lambda real, got: round((1 + sum(x >= real for x in got)) / (len(got) + 1), 4)

    stage("1 of 4: sweeping the settings on the in-sample history")
    R = returns(close, kind, combos, year, tick, pl.get("ok"))                 # on the whole real history: causal, so its first `train` bars are the in-sample run
    ins = pf(R[:, warm:train])
    b = int(np.argmax(ins))

    stage("2 of 4: sweeping shuffled in-sample histories")
    in_pf, in_curves = [], []
    for i in range(perms):
        Rp = returns(permute(close.iloc[:train], 0, rng), kind, combos, year, tick, pl.get("ok"))[:, warm:]
        f = pf(Rp)
        in_pf.append(float(f.max()))
        if i < DRAW:
            in_curves.append(_curve(Rp[int(np.argmax(f))]))

    stage("3 of 4: walking forward on the real history")
    wf, picks = walk(R, warm, train, step)

    stage("4 of 4: walking forward on shuffled out-of-sample histories")
    wf_pf, wf_curves = [], []
    for i in range(perms):
        w, _ = walk(returns(permute(close, train - 1, rng), kind, combos, year, tick, pl.get("ok")), warm, train, step)
        wf_pf.append(float(pf(w)))
        if i < DRAW:
            wf_curves.append(_curve(w))

    p_in, p_wf, real_wf = pval(float(ins[b]), in_pf), pval(float(pf(wf)), wf_pf), stats(wf)
    used = sorted(((picks.count(j), j) for j in set(picks)), reverse=True)
    checks = [("Real prices", not pl["demo"], "made-up demo prices" if pl["demo"] else "real cached prices"),
              ("1 In-sample excellence: the best settings make money", ins[b] > 1, f"profit factor {ins[b]:.2f} with {', '.join(f'{k} {v:g}' for k, v in label(combos[b]).items())}"),
              (f"2 In-sample permutation test: p-value of {P_IN:.0%} or less", p_in <= P_IN, f"p = {p_in:.1%}: the sweep did as well on {sum(x >= ins[b] for x in in_pf)} of {perms} shuffled histories"),
              ("3 Walk-forward test: makes money on bars it had not seen", real_wf["pf"] > 1, f"profit factor {real_wf['pf']:.2f}, {real_wf['total']:+.1f}% over {len(wf)} bars"),
              (f"4 Walk-forward permutation test: p-value of {P_WF:.0%} or less", p_wf <= P_WF, f"p = {p_wf:.1%}: walking forward did as well on {sum(x >= real_wf['pf'] for x in wf_pf)} of {perms} shuffled histories")]
    return {"kind": kind, "name": bots.KINDS[kind]["name"], "names": names, "demo": pl["demo"], "symbols": close.shape[1], "bars": len(close), "perms": perms, "step": step,
            "from": close.index[warm].strftime("%Y-%m-%d"), "split": close.index[train].strftime("%Y-%m-%d"), "to": close.index[-1].strftime("%Y-%m-%d"),
            "checks": [{"name": n, "pass": bool(ok), "detail": d} for n, ok, d in checks], "qualifies": all(ok for _, ok, _ in checks),
            "sweep": [dict(label(p), pf=round(float(f), 3)) for p, f in zip(combos, ins)],
            "insample": dict(stats(R[b, warm:train]), params=label(combos[b]), d=_dates(close.index[warm:train]), curve=_curve(R[b, warm:train]),
                             others=[_curve(R[j, warm:train]) for j in range(len(combos)) if j != b], p=p_in, perm_pf=[round(x, 3) for x in in_pf], perm_curves=in_curves),
            "walk": dict(real_wf, d=_dates(close.index[train:]), curve=_curve(wf), fixed=dict(stats(R[b, train:]), curve=_curve(R[b, train:])), repicks=len(picks),
                         used=[dict(label(combos[j]), share=round(100 * n / len(picks))) for n, j in used[:5]], p=p_wf, perm_pf=[round(x, 3) for x in wf_pf], perm_curves=wf_curves)}


def start(kind, mids, params, sweep, train_pct, step, perms):
    """Start a run in the background. Raises ValueError when the request cannot work; returns False when one is already running."""
    if JOB["running"]:
        return False
    pl = plan(kind, mids, params, sweep, train_pct, step, perms)
    JOB.update(running=True, done=0, total=len(pl["combos"]) * (2 * pl["perms"] + 1), step="", error=None, result=None, stop=False, started=time.time())

    def tick():
        JOB["done"] += 1
        if JOB["stop"]:
            raise Stopped()

    def work():
        try:
            res = run(pl, tick, lambda s: JOB.update(step=s))
            res.update(runs=bots._trials("doombt_" + kind), seconds=round(time.time() - JOB["started"]))        # how many times this rule's unseen bars have now been looked at
            JOB.update(result=res)
        except Stopped:
            JOB.update(error="Stopped.")
        except Exception as e:  # noqa: a failed run must end the job, not hang the page
            JOB.update(error=f"{type(e).__name__}: {e}")
        JOB.update(running=False)
    threading.Thread(target=work, daemon=True).start()
    return True


def status():
    return dict(JOB, elapsed=round(time.time() - JOB["started"]) if JOB["running"] else None)


if __name__ == "__main__":             # python -m scanner.doombt : offline self-check on made-up prices (no files, no network)
    rng = np.random.default_rng(11)
    idx = pd.bdate_range("2018-01-01", periods=1500)

    def made(trend):                    # six symbols; with `trend`, each bar's move leans on the last one, so trends persist
        cols = {}
        for k in range(6):
            e, m = rng.normal(0, 0.01, 1500), np.zeros(1500)
            for i in range(1, 1500):
                m[i] = trend * m[i - 1] + e[i]
            cols[f"S{k}"] = 100 * np.exp(np.cumsum(m))
        return pd.DataFrame(cols, index=idx)

    c = made(0.0)
    s = permute(c, 400, np.random.default_rng(1))
    d0, d1 = np.diff(np.log(c.values), axis=0), np.diff(np.log(s.values), axis=0)
    assert np.allclose(s.values[:401], c.values[:401]) and np.allclose(s.values[-1], c.values[-1]) and not np.allclose(s.values[500], c.values[500])     # before `start` untouched, same end
    order = np.argsort(d1[400:, 0])
    assert np.allclose(np.sort(d0[400:, 0]), d1[400:, 0][order]) and np.allclose(d0[400:][np.argsort(d0[400:, 0])], d1[400:][order])                      # same moves, rows kept whole
    assert np.allclose(pf(np.array([[0.02, -0.01, 0.0], [0.0, 0.0, 0.0], [0.01, 0.0, 0.0]])), [2.0, 1.0, 99.0])
    R = np.array([[0.01] * 50 + [-0.01] * 50, [-0.01] * 50 + [0.01] * 50])
    w, picks = walk(R, 1, 40, 20)
    assert picks == [0, 0, 1] and np.allclose(w, [0.01] * 10 + [-0.01] * 30 + [0.01] * 20)        # picks on the past only: it loses until the turn shows up in its window
    names, combos = grid("ma_cross", {"cost_bps": 2}, [{"p": "fast", "lo": 5, "hi": 80, "steps": 4}, {"p": "slow", "lo": 60, "hi": 200, "steps": 3}, {"p": "bogus"}])
    assert names == ["fast", "slow"] and len(combos) == 11 and all(p["fast"] < p["slow"] and p["cost_bps"] == 2 for p in combos)     # 80/60 dropped
    for bad in (("pairs", [{"p": "window", "lo": 20, "hi": 60}]), ("tsmom", []), ("tsmom", [{"p": "lookback", "lo": 50, "hi": 50}]), ("tsmom", "x")):
        try:
            grid(bad[0], {}, bad[1])
            raise AssertionError(f"{bad} must be refused")
        except ValueError:
            pass
    out = {}
    for name, trend in (("noise", 0.0), ("trend", 0.25)):
        cl = made(trend)
        _, cb = grid("tsmom", {}, [{"p": "lookback", "lo": 5, "hi": 60, "steps": 4}])
        out[name] = run({"kind": "tsmom", "names": ["lookback"], "combos": cb, "close": cl, "year": 252.0, "demo": [], "warm": 62, "train": 1000, "step": 50, "perms": 60}, seed=5)
        r = out[name]
        assert len(r["checks"]) == 5 and len(r["insample"]["perm_pf"]) == 60 and len(r["walk"]["curve"]) <= POINTS + 1 and r["walk"]["repicks"] == 10
    assert [c["pass"] for c in out["trend"]["checks"]] == [True, True, False, True, True] and out["trend"]["insample"]["p"] < 0.02 and out["trend"]["walk"]["p"] < 0.02     # a real pattern beats every shuffle (60 shuffles cannot reach 1%)
    assert out["noise"]["insample"]["p"] > 0.05 and not out["noise"]["qualifies"]                                             # noise does not
    print(f"doombt ok: trend p {out['trend']['insample']['p']:.3f} / {out['trend']['walk']['p']:.3f}, noise p {out['noise']['insample']['p']:.3f} / {out['noise']['walk']['p']:.3f}")
