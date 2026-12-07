"""DoomBot > Live trader: from a strategy to orders you approve, with guard rails in between.

Nothing here decides to trade. The app works out the orders that would bring your positions to the strategy's targets
(the order sheet), checks them against the guard rails, and puts them in a queue as a batch. A batch does nothing
until you press Approve. What happens then depends on the mode:

  paper     filled here at the latest cached close, on pretend money: a forward record of the strategy
  testnet   handed to the live node (scanner/livenode.py), which sends them to Hyperliquid's test network
  mainnet   the same, with real money; refused until an order has filled on the test network from this computer

The guard rails are checked when a batch is prepared and again when it is approved; the live node checks size and
price once more before it sends anything. Keys never pass through here: the live node reads them from the environment.
Everything is written to data/live/ (git-ignored): config.json, state.json, batches/, log.jsonl.
"""
import json
import os
import re
import signal
import subprocess
import sys
import time

from . import bots, markets

DIR = os.path.join(bots.ROOT, "live")
MODES = ("paper", "testnet", "mainnet")
DEFAULTS = {"mode": "paper", "kind": "tsmom", "markets": ["crypto"], "params": {}, "source": "",       # source: the agent's recipe this came from, if any
            "capital": 1000.0, "trade_pct": 2.0, "max_gross": 1.0, "max_orders_day": 20, "daily_loss_pct": 3.0, "stale_days": 3, "band": 0.2}
LIMITS = {"capital": (10, 1e7), "trade_pct": (1, 5), "max_gross": (0.05, 1.0), "max_orders_day": (1, 500), "daily_loss_pct": (0.1, 50), "stale_days": (1, 30), "band": (0.0, 0.9)}
EXPIRES, BEAT = 15 * 60, 45                         # a batch waits 15 minutes for approval; a live node silent for 45 seconds counts as gone
_ID = re.compile(r"[a-z0-9]{6,20}")


def _path(*a):
    return os.path.join(DIR, *a)


def _read(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError, RecursionError):
        return default


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump(obj, f)
    os.replace(path + ".tmp", path)


def log(what, **detail):
    os.makedirs(DIR, exist_ok=True)
    with open(_path("log.jsonl"), "a") as f:
        f.write(json.dumps(dict(detail, at=int(time.time()), what=what)) + "\n")


def config(new=None):
    """The saved settings, cleaned. With `new` (from the page), known keys are updated within their limits and saved."""
    c = dict(DEFAULTS, **{k: v for k, v in _read(_path("config.json"), {}).items() if k in DEFAULTS})
    if isinstance(new, dict):
        for k, (lo, hi) in LIMITS.items():
            try:
                v = float(new[k])
                if v == v:
                    c[k] = min(hi, max(lo, v))
            except (KeyError, TypeError, ValueError):
                pass
        if new.get("mode") in MODES and (new["mode"] != "mainnet" or state()["testnet_ok"]):          # real money cannot even be selected while it is locked
            c["mode"] = new["mode"]
        if new.get("kind") in bots.KINDS:
            was = (c["kind"], c["params"], c["markets"])
            c.update(kind=new["kind"], params=bots.clean(new["kind"], new.get("params")),
                     markets=[m for m in (new.get("markets") if isinstance(new.get("markets"), list) else []) if isinstance(m, str) and m in markets.MARKETS and m != "bot"][:12] or c["markets"])
            c["source"] = str(new.get("source") or "")[:40] or (c["source"] if was == (c["kind"], c["params"], c["markets"]) else "")      # a changed strategy is no longer the agents' one
        _write(_path("config.json"), c)
        log("settings saved", mode=c["mode"], kind=c["kind"], capital=c["capital"])
    c["max_orders_day"], c["stale_days"] = int(c["max_orders_day"]), int(c["stale_days"])
    c["trade_pct"] = min(5.0, max(1.0, float(c["trade_pct"])))          # also when the file was edited by hand
    c["max_order"] = c["capital"] * c["trade_pct"] / 100               # the most one trade may hold, in dollars
    return c


def state():
    s = _read(_path("state.json"), {})
    return {"halted": bool(s.get("halted")), "testnet_ok": bool(s.get("testnet_ok")), "day": s.get("day") or "", "day_equity": s.get("day_equity"), "orders_today": int(s.get("orders_today") or 0),
            "paper": s.get("paper") if isinstance(s.get("paper"), dict) else None}


def node():
    """What the live node last reported, or None when it is not running (no heartbeat in the last BEAT seconds)."""
    n = _read(_path("node.json"), None)
    return n if isinstance(n, dict) and time.time() - float(n.get("at") or 0) < BEAT else None


def coin(sym):
    """The Hyperliquid perpetual for one of the crypto market's symbols (BTCUSDT -> BTC), or None."""
    return sym[:-4] if sym.endswith("USDT") and re.fullmatch(r"[A-Z0-9]{1,12}", sym[:-4]) else None


def account(c, s, prices):
    """(positions {symbol: units}, equity in USD) for this mode: the paper book, or what the live node reports."""
    if c["mode"] == "paper":
        book = s["paper"] or {"cash": c["capital"], "pos": {}}
        return dict(book["pos"]), float(book["cash"]) + sum(u * prices.get(sym, 0.0) for sym, u in book["pos"].items())
    n = node()
    if n is None or n.get("mode") != c["mode"] or n.get("error"):
        return None, None
    return {k + "USDT": float(v) for k, v in (n.get("positions") or {}).items()}, float(n.get("equity") or 0.0)


def sheet(c=None, s=None):
    """The order sheet: for every symbol the strategy holds or you hold, where it should be, where it is, and the order between.
    Returns {"rows", "asof", "equity", "problems"}; `problems` are the guard rails that would stop a batch right now."""
    c, s = c or config(), s or state()
    p, pn, pairs, w, r, turn, start = bots._run(c["kind"], c["markets"], c["params"])
    close = pn["close"]
    last, asof = close.iloc[-1], close.index[-1]
    prices = {sym: float(v) for sym, v in last.items() if v == v and v > 0}
    pos, equity = account(c, s, prices)
    problems, live = [], c["mode"] != "paper"
    if pos is None:
        problems.append(f"The live node is not running in {c['mode']} mode, so your real positions are unknown. Start it below.")
        pos, equity = {}, c["capital"]
    base = min(c["capital"], equity) if equity > 0 else 0.0            # never size on more than is there
    target = w.iloc[-1] * base
    gross = float(target.abs().sum())
    if gross > c["max_gross"] * base > 0:
        target = target * (c["max_gross"] * base / gross)
    cap = base * c["trade_pct"] / 100
    target = target.clip(-cap, cap)                  # no single trade holds more than its share of the money, whatever the rule asks for
    rows = []
    for sym in sorted(set(target[target != 0].index) | set(pos)):
        px, have = prices.get(sym), float(pos.get(sym, 0.0))
        want = float(target.get(sym, 0.0)) / px if px else 0.0
        gap = want - have
        trade = bool(px) and gap != 0 and (want == 0 or want * have < 0 or abs(gap) >= c["band"] * max(abs(want), abs(have)))
        ok = not live or coin(sym) is not None
        rows.append({"sym": sym, "coin": coin(sym), "price": px, "have": have, "want": want, "units": gap if trade and ok else 0.0, "usd": abs(gap) * px if trade and ok and px else 0.0,
                     "side": ("BUY" if gap > 0 else "SELL") if trade and ok else "", "reduce": abs(want) < abs(have) and want * have >= 0,
                     "note": "" if ok else "not a Hyperliquid perpetual: skipped"})
    age = (time.time() - asof.timestamp()) / 86400
    if age > c["stale_days"]:
        problems.append(f"The prices are {age:.0f} days old (latest bar {asof:%Y-%m-%d}): update them in their market first. The limit is {c['stale_days']} days.")
    if pn["demo"]:
        problems.append("These are demo prices for: " + ", ".join(pn["demo"]) + ". Load the real market before trading on them." if live else "Demo prices: fine for trying the paper mode, meaningless as a record.")
    return {"rows": rows, "asof": asof.strftime("%Y-%m-%d"), "equity": round(equity, 2), "base": round(base, 2), "problems": problems, "block": bool(problems) and (live or age > c["stale_days"]),
            "name": bots.KINDS[c["kind"]]["name"], "demo": pn["demo"]}


def check(c, s, orders, equity, flatten=False):
    """The guard rails against a list of orders. Returns the reasons to refuse, empty when all clear. Flattening is only stopped by the halt of a mode it cannot reach."""
    out = []
    if c["mode"] == "mainnet" and not s["testnet_ok"]:
        out.append("Real-money mode is locked until an order has filled on the test network from this computer.")
    if c["mode"] != "paper" and node() is None:
        out.append("The live node is not running.")
    if flatten:
        return out
    if s["halted"]:
        out.append("Trading is halted. Release the halt first.")
    big = [o for o in orders if o["usd"] > c["max_order"] * 1.001 and not o.get("reduce")]          # an order that only shrinks a position is always allowed
    if big:
        out.append(f"{len(big)} order{'s are' if len(big) > 1 else ' is'} above the limit of {c['trade_pct']:g}% of the money a trade (${c['max_order']:,.0f}; largest ${max(o['usd'] for o in big):,.0f}).")
    today = s["orders_today"] if s["day"] == time.strftime("%Y-%m-%d") else 0
    if today + len(orders) > c["max_orders_day"]:
        out.append(f"That would make {today + len(orders)} orders today; the limit is {c['max_orders_day']}.")
    if s["day"] == time.strftime("%Y-%m-%d") and s["day_equity"] and equity < s["day_equity"] * (1 - c["daily_loss_pct"] / 100):
        out.append(f"Down {100 * (1 - equity / s['day_equity']):.1f}% today, past the daily loss stop of {c['daily_loss_pct']:g}%. No new orders until tomorrow.")
    return out


def batches():
    out = []
    try:
        names = sorted(os.listdir(_path("batches")), reverse=True)[:40]
    except OSError:
        names = []
    for n in names:
        b = _read(_path("batches", n), None)
        if isinstance(b, dict) and "id" in b:
            if b["status"] == "waiting" and time.time() > b["expires"]:
                b["status"] = "expired"
                _write(_path("batches", n), b)
            out.append(b)
    return out


def _new_batch(c, orders, status, why):
    b = {"id": f"{int(time.time() * 1000):x}", "at": int(time.time()), "expires": int(time.time()) + EXPIRES, "status": status, "mode": c["mode"], "why": why,
         "orders": [{"sym": o["sym"], "coin": o["coin"], "side": o["side"], "units": abs(o["units"]), "price": o["price"], "usd": round(o["usd"], 2), "reduce": bool(o.get("reduce"))} for o in orders]}
    _write(_path("batches", b["id"] + ".json"), b)
    log("batch " + status, id=b["id"], mode=c["mode"], orders=len(orders), usd=round(sum(o["usd"] for o in orders), 2), why=why)
    return b


def propose():
    """Work out today's orders and queue them for approval. Raises ValueError with every guard rail that says no."""
    c, s = config(), state()
    if any(b["status"] in ("waiting", "approved", "sent") for b in batches()):
        raise ValueError("There is already a batch waiting or being sent. Approve or reject it first.")
    sh = sheet(c, s)
    orders = [r for r in sh["rows"] if r["side"]]
    problems = (sh["problems"] if sh["block"] else []) + check(c, s, orders, sh["equity"])
    if problems:
        log("batch refused", reasons=problems)
        raise ValueError(" ".join(problems))
    if not orders:
        raise ValueError("Nothing to do: every position is within its band of the target.")
    return _new_batch(c, orders, "waiting", f"{sh['name']}, prices of {sh['asof']}")


def _fill_paper(c, s, b):
    """Fill a batch on the paper book at the prices it was prepared with."""
    book = s["paper"] or {"cash": c["capital"], "pos": {}}
    for o in b["orders"]:
        sign = 1 if o["side"] == "BUY" else -1
        book["pos"][o["sym"]] = book["pos"].get(o["sym"], 0.0) + sign * o["units"]
        book["cash"] -= sign * o["units"] * o["price"] + o["usd"] * bots.COMMON["cost_bps"] / 1e4
        if abs(book["pos"][o["sym"]]) < 1e-12:
            del book["pos"][o["sym"]]
    return book


def decide(bid, approve):
    """Approve or reject a waiting batch. Approving checks the guard rails again; a paper batch fills at once."""
    if not (isinstance(bid, str) and _ID.fullmatch(bid)):
        raise ValueError("No such batch.")
    b = next((x for x in batches() if x["id"] == bid), None)
    if b is None or b["status"] != "waiting":
        raise ValueError("That batch is not waiting any more (it expired, or was already decided).")
    c, s = config(), state()
    if not approve:
        b["status"] = "rejected"
    else:
        if b["mode"] != c["mode"]:
            raise ValueError("The mode changed since this batch was prepared. Reject it and prepare a new one.")
        flat = b["why"].startswith("Flatten")
        _, equity = account(c, s, {o["sym"]: o["price"] for o in b["orders"]})
        problems = check(c, s, b["orders"], equity if equity is not None else c["capital"], flatten=flat)
        if problems:
            log("approval refused", id=bid, reasons=problems)
            raise ValueError(" ".join(problems))
        day = time.strftime("%Y-%m-%d")
        if s["day"] != day:
            s.update(day=day, day_equity=equity, orders_today=0)
        s["orders_today"] += len(b["orders"])
        if c["mode"] == "paper":
            s["paper"], b["status"] = _fill_paper(c, s, b), "filled"
        else:
            b["status"] = "approved"                 # the live node takes it from here
        _write(_path("state.json"), s)
    _write(_path("batches", bid + ".json"), b)
    log("batch " + b["status"], id=bid, mode=b["mode"])
    return b


def halt(on):
    s = state()
    s["halted"] = bool(on)
    _write(_path("state.json"), s)
    if on:
        for b in batches():
            if b["status"] == "waiting":
                b["status"] = "expired"
                _write(_path("batches", b["id"] + ".json"), b)
    log("halt on" if on else "halt released")


def flatten():
    """Close every position: a batch that the press of the button itself approves. It ignores the size and count limits (getting out must always work)."""
    c, s = config(), state()
    sh = sheet(c, s)
    orders = [dict(r, side="SELL" if r["have"] > 0 else "BUY", units=-r["have"], usd=abs(r["have"]) * (r["price"] or 0), reduce=True) for r in sh["rows"] if r["have"] and r["price"] and (c["mode"] == "paper" or r["coin"])]
    if not orders:
        raise ValueError("There are no positions to close.")
    for b in batches():
        if b["status"] == "waiting":
            decide(b["id"], False)
    b = _new_batch(c, orders, "waiting", "Flatten everything")
    return decide(b["id"], True)


def view():
    """Everything the Live trader tab shows."""
    c, s = config(), state()
    try:
        sh = sheet(c, s)
    except ValueError as e:
        sh = {"rows": [], "problems": [str(e)], "block": True, "equity": None, "asof": "", "name": bots.KINDS[c["kind"]]["name"], "demo": []}
    try:
        with open(_path("log.jsonl")) as f:
            tail = [json.loads(x) for x in f.readlines()[-30:]][::-1]
    except (OSError, ValueError):
        tail = []
    n = node()
    return {"config": c, "state": {k: v for k, v in s.items() if k != "paper"}, "sheet": sh, "batches": batches()[:12], "log": tail, "limits": LIMITS,
            "node": None if n is None else {k: n.get(k) for k in ("mode", "equity", "positions", "error", "account", "at")}}


def start_node():
    """Start the live node for the saved mode, in a process of its own. Raises ValueError when it cannot work."""
    c = config()
    if c["mode"] == "paper":
        raise ValueError("Paper mode needs no live node: approved orders fill here.")
    key = {"testnet": "HYPERLIQUID_TESTNET_PK", "mainnet": "HYPERLIQUID_PK"}[c["mode"]]
    if not os.environ.get(key):
        raise ValueError(f"{key} is not set. Quit the app, run  export {key}=...  in the same terminal (an agent wallet's key, see below), and start the app again.")
    if c["mode"] == "mainnet" and not state()["testnet_ok"]:
        raise ValueError("Real-money mode is locked until an order has filled on the test network from this computer.")
    if not bots.nautilus.status()["installed"]:
        raise ValueError("NautilusTrader is not installed. python3 run.py installs it when it starts (it needs Python 3.12 or newer).")
    stop_node()
    os.makedirs(DIR, exist_ok=True)
    with open(_path("node.log"), "ab") as out:
        p = subprocess.Popen([sys.executable, "-m", "scanner.livenode", c["mode"]], cwd=os.path.dirname(bots.ROOT), stdout=out, stderr=out, start_new_session=True)
    _write(_path("node.pid"), {"pid": p.pid, "mode": c["mode"]})
    log("live node started", mode=c["mode"])


def stop_node():
    pid = _read(_path("node.pid"), {}).get("pid")
    if isinstance(pid, int):
        try:
            os.kill(pid, signal.SIGTERM)
            log("live node stopped")
        except OSError:
            pass
    for name in ("node.pid", "node.json"):
        try:
            os.remove(_path(name))
        except OSError:
            pass


def mark_testnet_ok():
    s = state()
    if not s["testnet_ok"]:
        s["testnet_ok"] = True
        _write(_path("state.json"), s)
        log("a test-network order filled: real-money mode unlocked")


if __name__ == "__main__":             # python -m scanner.live : offline self-check in a temporary folder, on made-up prices (no network, no orders)
    import tempfile

    import numpy as np
    import pandas as pd
    rng = np.random.default_rng(5)
    idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=400)
    close = pd.DataFrame({s: p * np.exp(np.cumsum(rng.normal(0.001, 0.02, 400))) for s, p in (("BTCUSDT", 60000.0), ("ETHUSDT", 3000.0), ("DOGEUSDT", 0.2), ("WEIRD", 5.0))}, index=idx)
    panel = {"close": close, "meta": {c: "crypto" for c in close}, "names": {}, "demo": [], "year": 365.0, "bench": close["BTCUSDT"], "bench_market": "crypto"}
    bots.panel = lambda mids, n, basket=None: dict(panel)
    with tempfile.TemporaryDirectory() as tmp:
        DIR = tmp
        c = config({"capital": 10000, "trade_pct": 99, "max_order": 1e9, "kind": "tsmom", "markets": ["crypto", "bot", 5], "params": {"lookback": 20}, "max_gross": 9, "band": "x", "mode": "nope"})
        assert c["capital"] == 10000 and c["trade_pct"] == 5 and c["max_order"] == 500 and config({"trade_pct": 0})["trade_pct"] == 1 and config({"trade_pct": 5})["max_order"] == 500 and c["max_gross"] == 1.0 and c["band"] == 0.2 and c["mode"] == "paper" and c["markets"] == ["crypto"]
        sh = sheet()
        assert len(sh["rows"]) == 4 and not sh["block"] and all(r["side"] and not r["reduce"] for r in sh["rows"]), sh
        assert all(abs(abs(r["want"]) * r["price"] - 500) < 1e-6 for r in sh["rows"])            # the rule wants a quarter of the money in each; every trade gets 5%
        b = propose()
        assert b["status"] == "waiting" and len(b["orders"]) == 4
        try:
            propose()
            raise AssertionError("a second batch must wait for the first")
        except ValueError:
            pass
        assert decide(b["id"], True)["status"] == "filled" and state()["orders_today"] == 4
        pos, eq = account(config(), state(), {s: float(close[s].iloc[-1]) for s in close})
        assert len(pos) == 4 and abs(eq - 10000) < 10000 * 0.002 and all(abs(abs(u) * float(close[k].iloc[-1]) - 500) < 1e-6 for k, u in pos.items()), eq                     # filled at the sheet's prices: only the cost is gone
        try:
            propose()
            raise AssertionError("positions are on target: nothing to do")
        except ValueError as e:
            assert "Nothing to do" in str(e)
        big = [{"usd": 501.0}, {"usd": 9000.0, "reduce": True}]            # every guard rail in turn; too big is refused unless it only shrinks a position
        assert "above the limit of 5% of the money" in " ".join(check(config(), state(), big, eq)) and not check(config(), state(), big[1:], eq)
        panel["close"] = close * [1.0, 1.0, 1.0, 3.0]            # one price jumps: the book is off target again
        s = state()
        s["day_equity"] = None                       # the loss stop has its own test below
        _write(_path("state.json"), s)
        for setup, word in ((lambda: config({"max_orders_day": 4}), "orders today"), (lambda: (config({"max_orders_day": 500}), halt(True)), "halted")):
            setup()
            try:
                propose()
                raise AssertionError(word)
            except ValueError as e:
                assert word in str(e), (word, str(e))
        halt(False)
        eq = account(config(), state(), {s: float(panel["close"][s].iloc[-1]) for s in close})[1]
        s = state()
        s["day_equity"] = eq * 2
        _write(_path("state.json"), s)
        try:
            propose()
            raise AssertionError("daily loss stop")
        except ValueError as e:
            assert "daily loss stop" in str(e)
        f = flatten()                                # getting out works through the loss stop
        assert f["status"] == "filled" and account(config(), state(), {})[0] == {}
        s = state()
        s["day_equity"] = None
        _write(_path("state.json"), s)
        assert config({"mode": "mainnet"})["mode"] == "paper"                    # locked: it cannot even be selected
        c = config()
        c["mode"] = "mainnet"                        # and if the file were edited by hand, every later step still refuses
        _write(_path("config.json"), c)
        assert "not running" in " ".join(sheet()["problems"]) and sheet()["block"]
        try:
            propose()
            raise AssertionError("mainnet must be locked")
        except ValueError as e:
            assert "locked" in str(e) and "live node is not running" in str(e)
        _write(_path("node.json"), {"at": time.time(), "mode": "testnet", "equity": 500, "positions": {"BTC": 0.001}})
        config({"mode": "testnet"})
        sh = sheet()
        assert sh["equity"] == 500 and sh["base"] == 500 and next(r for r in sh["rows"] if r["sym"] == "WEIRD")["note"] and not next(r for r in sh["rows"] if r["sym"] == "WEIRD")["side"]      # sized on what is there; no perpetual, no order
        b = propose()
        assert decide(b["id"], True)["status"] == "approved" and all(o["coin"] for o in b["orders"])          # waits for the live node
        for bad in ("../x", "", None, "zzzzzz"):
            try:
                decide(bad, True)
                raise AssertionError("bad batch id")
            except ValueError:
                pass
        c = config({"kind": "tsmom", "markets": ["crypto"], "params": {"lookback": 20}, "source": "agent-7"})
        assert c["source"] == "agent-7" and config({"kind": "tsmom", "markets": ["crypto"], "params": {"lookback": 20}, "capital": 50})["source"] == "agent-7"       # saving a guard rail keeps it
        assert config({"kind": "ma_cross", "markets": ["crypto"], "params": {}})["source"] == "" and config()["kind"] == "ma_cross" and sheet()["name"] == "Moving-average crossover"
        for k in bots.KINDS:                         # every rule can be traded: each gives an order sheet
            c = config({"kind": k, "markets": ["crypto"], "params": {"basket": ["BTCUSDT", "ETHUSDT"], "form": 150, "window": 30, "slow": 100, "lookback": 60}})
            assert c["kind"] == k and (view()["sheet"]["rows"] or k == "pairs"), k            # made-up prices hold no pair: the tab then shows why, and still draws
        try:
            config({"kind": "basket", "markets": ["crypto"], "params": {}})
            raise AssertionError("an empty basket must be refused")
        except ValueError:
            pass
        mark_testnet_ok()
        assert state()["testnet_ok"] and len(view()["log"]) > 5 and coin("BTCUSDT") == "BTC" and coin("BTC-USD") is None
    print("live ok: order sheet, paper fills, every guard rail, flatten, mainnet lock")
