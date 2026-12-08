"""DoomBot's research loop (the Agent tab): an AI agent proposes strategies, this app tests them.

The agent can be anything that can write a file into this folder (Claude Cowork, Claude Code, ...). It never runs code here
and needs no key and no network address: it drops a recipe (a small JSON file: an idea, one of the rules in scanner/bots.py,
markets, and the settings to sweep) into data/bot/lab/inbox/, and reads the verdict from data/bot/lab/outbox/. docs/AGENT.md is
written for the agent and copied into data/bot/lab/, so that folder is all an agent has to be given.
The limit: an agent that can write in that folder could also edit ledger.json. The lock on the newest bars keeps an honest
agent from fooling itself; it is not a defence against one that sets out to cheat.

Each recipe goes through DoomBT (scanner/doombt.py) on the history WITHOUT its newest bars. Those bars (HOLD) are locked: no
result on them is ever written until a recipe that passed is sent for its one final test, and only SLOTS final tests are run
per WINDOW. An agent that reads results and tries again would otherwise fit the test data by trial and error.
"""
import json
import os
import re
import shutil
import threading
import time

import numpy as np

from . import bots, doombt, markets

DIR = os.path.join(bots.DIR, "lab")
INBOX, OUTBOX, RUNS, DONE, LEDGER = (os.path.join(DIR, x) for x in ("inbox", "outbox", "runs", "done", "ledger.json"))
HOLD, SLOTS, WINDOW, P_FINAL = 0.15, 5, 30 * 86400, 0.05          # newest 15% of bars locked; 5 final tests per 30 days; 5% shared between them
STATE = {"running": None}
_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")


def _read(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError, RecursionError):
        return default


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump(doombt_safe(obj), f)
    os.replace(path + ".tmp", path)             # whole file or nothing: the agent never reads half a result


def doombt_safe(o):
    """NaN and infinity are not JSON: a reader in another language would choke on them."""
    if isinstance(o, float):
        return o if o == o and abs(o) != float("inf") else None
    if isinstance(o, dict):
        return {k: doombt_safe(v) for k, v in o.items()}
    return [doombt_safe(v) for v in o] if isinstance(o, (list, tuple)) else o


def ledger():
    led = _read(LEDGER, {})
    return {"runs": led.get("runs") if isinstance(led.get("runs"), list) else [], "finals": led.get("finals") if isinstance(led.get("finals"), list) else []}


def slots_left(led, now=None):
    return SLOTS - sum(1 for t in led["finals"] if t > (now or time.time()) - WINDOW)


def recipe(obj):
    """A recipe from an agent, checked: known keys only, plain types, sane sizes. Raises ValueError with a message the agent can act on."""
    if not isinstance(obj, dict):
        raise ValueError("A recipe is a JSON object: see docs/AGENT.md.")
    rid = obj.get("id")
    if not (isinstance(rid, str) and _ID.fullmatch(rid)):
        raise ValueError("'id' must be 1 to 40 characters of a-z, 0-9, - and _, starting with a letter or digit.")
    if obj.get("kind") not in doombt.RANGES:
        raise ValueError(f"'kind' must be one of: {', '.join(doombt.RANGES)}.")
    mids = [m for m in obj.get("markets") if isinstance(m, str) and m in markets.MARKETS and m != "bot"][:12] if isinstance(obj.get("markets"), list) else []
    if not mids:
        raise ValueError(f"'markets' must list at least one of: {', '.join(m for m in markets.MARKETS if m != 'bot')}.")
    return {"id": rid, "agent": str(obj.get("agent") or "")[:40], "builds_on": [x for x in (obj.get("builds_on") if isinstance(obj.get("builds_on"), list) else []) if isinstance(x, str) and _ID.fullmatch(x)][:5],
            "idea": str(obj.get("idea") or "")[:300], "kind": obj["kind"], "markets": mids, "params": obj.get("params") if isinstance(obj.get("params"), dict) else {},
            "sweep": obj.get("sweep") if isinstance(obj.get("sweep"), list) else [], "perms": int(doombt._num(obj.get("perms"), 200, 20, doombt.MAX_PERMS))}


def submit(obj):
    """Put a recipe or a final-test request in the inbox (the page and local tools use this; an agent may simply write the file)."""
    if isinstance(obj, dict) and isinstance(obj.get("final"), str) and _ID.fullmatch(obj["final"]):
        name, obj = f"final-{obj['final']}.json", {"final": obj["final"]}
    else:
        name, obj = recipe(obj)["id"] + ".json", obj
    _write(os.path.join(INBOX, name), obj)
    return name


def search(rec):
    """Steps 1 to 4 of DoomBT on the history without its locked bars. Returns (ledger entry, the full DoomBT result for the page)."""
    t0 = time.time()
    res = doombt.run(doombt.plan(rec["kind"], rec["markets"], rec["params"], rec["sweep"], perms=rec["perms"], hold=HOLD))
    res.update(runs=bots._trials("doombt_" + rec["kind"]), seconds=round(time.time() - t0))
    steps = res["checks"][1:]                                                   # [0] is "real prices": reported, not a stage
    failed = next((i + 1 for i, c in enumerate(steps) if not c["pass"]), None)
    entry = dict(rec, status="failed" if failed else "passed", stage=failed, at=int(time.time()), seconds=res["seconds"], demo=res["demo"], symbols=res["symbols"],
                 bars=res["bars"], to=res["to"], best=res["insample"]["params"], pf_in=res["insample"]["pf"], p_in=res["insample"]["p"],
                 pf_wf=res["walk"]["pf"], p_wf=res["walk"]["p"], total_wf=res["walk"]["total"], checks=steps)
    return entry, res


def final(entry, led, seed=None):
    """The one look at the locked bars: walk forward into them with settings picked on earlier bars only, then the same on shuffles
    of those bars. The pass mark is P_FINAL shared between the final tests of the last WINDOW, this one included."""
    pl = doombt.plan(entry["kind"], entry["markets"], entry["params"], entry["sweep"], perms=entry["perms"])
    close, combos, year, warm = pl["close"], pl["combos"], pl["year"], pl["warm"]
    start, rng = len(close) - int(len(close) * HOLD), np.random.default_rng(seed)
    wf, _ = doombt.walk(doombt.returns(close, entry["kind"], combos, year, ok=pl.get("ok")), warm, start, pl["step"])
    real = float(doombt.pf(wf))
    got = [float(doombt.pf(doombt.walk(doombt.returns(doombt.permute(close, start - 1, rng), entry["kind"], combos, year, ok=pl.get("ok")), warm, start, pl["step"])[0])) for _ in range(pl["perms"])]
    p, mark = (1 + sum(x >= real for x in got)) / (len(got) + 1), P_FINAL / (SLOTS - slots_left(led) + 1)
    return {"pf": round(real, 3), "total": round(float(np.prod(1 + wf) - 1) * 100, 1), "bars": len(wf), "from": close.index[start].strftime("%Y-%m-%d"),
            "to": close.index[-1].strftime("%Y-%m-%d"), "p": round(p, 4), "mark": round(mark, 4), "pass": bool(real > 1 and p <= mark), "at": int(time.time())}


def step():
    """Handle the oldest file in the inbox. Returns its name, or None when the inbox is empty."""
    try:
        names = sorted((n for n in os.listdir(INBOX) if n.endswith(".json")), key=lambda n: os.path.getmtime(os.path.join(INBOX, n)))
    except OSError:
        return None
    if not names:
        return None
    name, led = names[0], ledger()
    path, by_id = os.path.join(INBOX, name), {r["id"]: r for r in led["runs"]}
    obj = _read(path, None) if os.path.getsize(path) <= 65536 else None
    out = (re.sub(r"[^a-z0-9_-]", "", name[:-5].lower())[:50] or "unnamed") + ".error.json"          # a refusal never overwrites a result
    try:
        if isinstance(obj, dict) and "final" in obj:
            e = by_id.get(obj["final"])
            if not e or e["status"] != "passed":
                raise ValueError("Only a recipe that passed all four DoomBT steps can be sent for its final test.")
            if e.get("final"):
                raise ValueError("That recipe already had its final test. The locked bars are looked at once per recipe.")
            if slots_left(led) < 1:
                raise ValueError(f"No final tests left: {SLOTS} are allowed per {WINDOW // 86400} days, so the locked bars stay close to unseen.")
            STATE["running"] = e["id"] + " (final test)"
            e["final"] = final(e, led)
            led["finals"].append(e["final"]["at"])
            result, out = {"id": e["id"], "final": e["final"]}, e["id"] + ".final.json"
        else:
            rec = recipe(obj)
            if rec["id"] in by_id:
                raise ValueError("That id was already tested. Every recipe is a new try and needs a new id, so the count of tries stays honest.")
            STATE["running"] = rec["id"]
            entry, res = search(rec)
            out = rec["id"] + ".json"
            led["runs"].append(entry)
            _write(os.path.join(RUNS, rec["id"] + ".json"), res)
            result = dict({k: v for k, v in entry.items() if k not in ("params", "sweep")}, sweep=res["sweep"],
                          note=f"Tested on the history up to {res['to']}. The newest {HOLD:.0%} of bars are locked for a final test.")
    except Exception as e:  # noqa: one bad file must not stop the queue
        result = {"error": str(e) if isinstance(e, ValueError) else f"{type(e).__name__}: {e}"}
    STATE["running"] = None
    _write(LEDGER, led)
    _write(os.path.join(OUTBOX, out), result)
    os.makedirs(DONE, exist_ok=True)
    os.replace(path, os.path.join(DONE, f"{int(time.time())}-{out}"))
    return name


def watch(every=5):
    """Run forever in a background thread: write the menu of rules for the agent, then work through the inbox."""
    os.makedirs(INBOX, exist_ok=True)
    try:                                             # the agent's instructions inside its own folder, so that is the only folder it needs to be given
        shutil.copyfile(os.path.join(os.path.dirname(bots.ROOT), "docs", "AGENT.md"), os.path.join(DIR, "AGENT.md"))
    except OSError:
        pass
    _write(os.path.join(DIR, "rules.json"), {"rules": {k: {"name": bots.KINDS[k]["name"], "what": bots.KINDS[k]["desc"], "settings": bots.KINDS[k]["params"],
                                                         "sweep_examples": [{"p": p, "lo": lo, "hi": hi, "steps": 4} for p, lo, hi in rg]} for k, rg in doombt.RANGES.items()},
                                             "common_settings": bots.COMMON, "markets": [m for m in markets.MARKETS if m != "bot"], "locked_share": HOLD, "final_tests": SLOTS, "per_days": WINDOW // 86400})
    while True:
        if not step():
            time.sleep(every)


def status():
    led = ledger()
    try:
        queued = max(0, sum(1 for n in os.listdir(INBOX) if n.endswith(".json")) - bool(STATE["running"]))          # the one being run is still in the inbox
    except OSError:
        queued = 0
    return {"runs": led["runs"][::-1][:500], "tested": len(led["runs"]), "queued": queued, "running": STATE["running"], "slots": max(0, slots_left(led)), "of": SLOTS,
            "days": WINDOW // 86400, "hold": HOLD, "folder": "data/bot/lab"}


def run_of(rid):
    return _read(os.path.join(RUNS, rid + ".json"), None) if isinstance(rid, str) and _ID.fullmatch(rid) else None


if __name__ == "__main__":             # python -m scanner.lab : offline self-check in a temporary folder, on made-up prices (no network)
    import tempfile

    import pandas as pd
    rng, idx = np.random.default_rng(11), pd.bdate_range("2018-01-01", periods=1500)

    def made(trend):
        cols = {}
        for k in range(6):
            e, m = rng.normal(0, 0.01, 1500), np.zeros(1500)
            for i in range(1, 1500):
                m[i] = trend * m[i - 1] + e[i]
            cols[f"S{k}"] = 100 * np.exp(np.cumsum(m))
        return pd.DataFrame(cols, index=idx)
    data = {"us": made(0.25), "uk": made(0.0)}              # "us" trends, "uk" is noise
    doombt.prices = lambda kind, mids, p: (data[mids[0]], {"year": 252.0, "demo": [], "ok": data[mids[0]].notna()})
    with tempfile.TemporaryDirectory() as tmp:
        DIR = tmp
        INBOX, OUTBOX, RUNS, DONE, LEDGER = (os.path.join(DIR, x) for x in ("inbox", "outbox", "runs", "done", "ledger.json"))
        bots.DIR = tmp
        sweep = [{"p": "lookback", "lo": 5, "hi": 60, "steps": 4}]
        assert step() is None
        for i, (rid, mid) in enumerate((("trend-1", "us"), ("noise-1", "uk"))):
            submit({"id": rid, "agent": "scout", "builds_on": ["a", "Bad Id", 3], "idea": "x" * 999, "kind": "tsmom", "markets": [mid, "bot", 7], "sweep": sweep, "perms": 120, "extra": 1})
            os.utime(os.path.join(INBOX, rid + ".json"), (i, i))
        for name, body in (("bad1.json", "{nope"), ("bad2.json", "[1]"), ("BAD 3.json", json.dumps({"id": "Up/..", "kind": "tsmom"})), ("bad4.json", json.dumps({"id": "p", "kind": "pairs", "markets": ["us"]})),
                           ("dup.json", json.dumps({"id": "trend-1", "kind": "tsmom", "markets": ["us"], "sweep": sweep})), ("final-noise-1.json", json.dumps({"final": "noise-1"})),
                           ("final-zz.json", json.dumps({"final": "zz"}))):
            with open(os.path.join(INBOX, name), "w") as f:
                f.write(body)
        while step():
            pass
        led, o = ledger(), lambda n: _read(os.path.join(OUTBOX, n), None)
        t, n = led["runs"]
        assert (t["id"], t["status"], n["id"], n["status"]) == ("trend-1", "passed", "noise-1", "failed") and len(t["idea"]) == 300 and t["markets"] == ["us"] and (t["agent"], t["builds_on"]) == ("scout", ["a"]), (t["checks"], n["status"])
        assert t["bars"] == 1275 and t["to"] == idx[1274].strftime("%Y-%m-%d") and run_of("trend-1")["bars"] == 1275 and run_of("../x") is None        # the newest 15% never reached the search
        assert all("error" in o(x + ".error.json") for x in ("bad1", "bad2", "bad3", "bad4", "dup", "final-noise-1", "final-zz")) and "sweep" in o("trend-1.json")
        assert not os.listdir(INBOX) and len(os.listdir(DONE)) == 9 and slots_left(led) == SLOTS
        submit({"final": "trend-1"})
        step()
        f = ledger()["runs"][0]["final"]
        assert f["bars"] == 225 and f["from"] == idx[1275].strftime("%Y-%m-%d") and f["mark"] == 0.05 and f["pass"] and o("trend-1.final.json")["final"] == f, f
        submit({"final": "trend-1"})
        step()
        assert "already" in o("final-trend-1.error.json")["error"] and o("trend-1.final.json")["final"] == f and slots_left(ledger()) == SLOTS - 1
        led = ledger()
        led["finals"] += [time.time()] * 4 + [time.time() - WINDOW - 9]            # four more recent final tests, and one too old to count
        led["runs"].append(dict(t, id="trend-2", final=None))
        _write(LEDGER, led)
        submit({"final": "trend-2"})
        step()
        assert "No final tests left" in o("final-trend-2.error.json")["error"] and status()["slots"] == 0 and status()["tested"] == 3
        for bad in ({}, {"id": "a"}, {"id": "a", "kind": "tsmom"}, {"id": "a", "kind": "tsmom", "markets": ["bot"]}, "x", None):
            try:
                submit(bad)
                raise AssertionError(f"{bad} must be refused")
            except ValueError:
                pass
    print(f"lab ok: trend passed (final p {f['p']:.3f}), noise failed at step {n['stage']}, slots and bad files handled")
