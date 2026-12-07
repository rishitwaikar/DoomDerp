"""OpenBB tab: every command of the installed OpenBB packages, browsable and runnable from the page.

OpenBB (github.com/openbq-org/OpenBB) reaches about twenty public data sources through one interface: the SEC, Cboe, the CFTC, the
US Treasury, the Federal Reserve banks, the ECB, the IMF, the OECD, FINRA, Deribit, TMX, Fama-French and more. Rather than one
hand-written tab per source, this module lists what your OpenBB install offers and runs what you pick, on your computer.
Nothing here downloads on its own, and DoomTerminal ships none of the data: each source has its own terms.
"""
import inspect
import json
import math
import re
import threading
import time

SKIP = {"user", "system", "coverage", "reference", "account"}                    # OpenBB's own settings: not data
# providers that only answer with a key, and the credential that unlocks them (free keys; they go in OpenBB's own settings file)
NEEDS_KEY = {"bls": "bls_api_key", "eia": "eia_api_key", "uscongress": "congress_gov_api_key", "fred": "fred_api_key"}
# a short list to start from: (title, command, parameters). Every other command is in the list below it on the page.
FEATURED = [
    ("Who is long and short gold futures (CFTC Commitments of Traders)", "cftc.cot", {"code": "088691"}),
    ("Find a future's CFTC code", "cftc.cot_search", {"query": "crude"}),
    ("Bitcoin option volatility surface, in 3D (Deribit)", "deribit.options.surface", {"symbol": "BTC", "raw": True}),
    ("Bitcoin futures curve (Deribit)", "deribit.futures.curve", {"symbol": "BTC"}),
    ("Short interest of a stock (FINRA)", "finra.equity.shorts.short_interest", {"symbol": "AAPL"}),
    ("Shares that failed to deliver (SEC)", "sec.equity_ftd", {"symbol": "AAPL"}),
    ("What a fund holds (SEC 13F)", "sec.form_13f", {"symbol": "BRK-A"}),
    ("Factor returns: market, size, value (Fama-French)", "famafrench.factors", {}),
    ("US Treasury note auctions", "ustreasury.treasury_auctions", {"security_type": "note"}),
    ("US public debt, day by day", "ustreasury.debt_to_penny", {}),
    ("Euro-area yield curve (ECB)", "ecb.yield_curve", {}),
    ("Inflation nowcast (Cleveland Fed)", "federal_reserve.cleveland.inflation_nowcast", {}),
    ("Leading indicator by country (OECD)", "oecd.composite_leading_indicator", {}),
    ("Consumer prices by country (IMF)", "imf.cpi", {}),
    ("World oil stocks by country (JODI)", "jodi.oil.stocks", {}),
    ("A Canadian stock's quote (TMX)", "tmx.equity.quote", {"symbol": "SHOP"}),
    ("Option volatility surface of a US stock, in 3D (Cboe; refuses some networks)", "cboe.options.surface", {"symbol": "AAPL", "raw": True}),
]
_TREE, _LOCK = None, threading.Lock()


def _obb():
    from openbb import obb
    return obb


STATE = {"error": None, "started": False}


def warm():
    """Walk OpenBB's commands in the background (it loads every package: about half a minute), once."""
    def go():
        try:
            tree()
        except Exception as e:  # noqa
            STATE["error"] = f"{type(e).__name__}: {str(e)[:300]}"
    with _LOCK:
        if not STATE["started"]:
            STATE["started"] = True
            threading.Thread(target=go, daemon=True).start()


def ready():
    return _TREE is not None


def have_key(name):
    try:
        return bool(getattr(_obb().user.credentials, name, None))
    except Exception:  # noqa
        return False


def tree(root=None):
    """{command path: bound method} for every data command, found by walking the object OpenBB builds (v4 and v5 layouts alike)."""
    global _TREE
    if root is None and _TREE is not None:
        return _TREE
    out = {}

    def walk(o, path, depth):
        for a in dir(o):
            if a.startswith("_") or (not path and a in SKIP):
                continue
            try:
                v = getattr(o, a)
            except Exception:  # noqa: a router whose package failed to load
                continue
            p = f"{path}.{a}" if path else a
            if inspect.ismethod(v):
                out[p] = v
            elif depth < 5 and type(v).__module__.split(".")[0].startswith("openbb") and not inspect.isroutine(v) and not inspect.isclass(v):
                walk(v, p, depth + 1)
    walk(root if root is not None else _obb(), "", 0)
    if root is None:
        _TREE = out
    return out


def _plain(v):
    return v if isinstance(v, (str, int, float, bool)) or v is None else None


def describe(path, cmds=None):
    """What the page needs to draw a form for one command: its one-line summary and its parameters."""
    fn = (cmds or tree())[path]
    params = []
    for name, p in inspect.signature(fn).parameters.items():
        if name in ("provider", "kwargs", "args") or p.kind in (p.VAR_KEYWORD, p.VAR_POSITIONAL):
            continue
        meta = next((m for m in getattr(p.annotation, "__metadata__", ()) if getattr(m, "description", None)), None)
        choices = re.findall(r"'([^']+)'", str(p.annotation)) if "Literal[" in str(p.annotation) else []
        params.append({"name": name, "required": p.default is p.empty, "default": None if p.default is p.empty else _plain(p.default),
                       "help": " ".join(str(meta.description).split())[:300] if meta else "", "choices": choices[:40]})
    doc = inspect.getdoc(fn) or ""         # getdoc: older Pythons keep the source indentation in __doc__
    listed = doc.split("Parameters\n", 1)[-1].split("\nReturns", 1)[0] if "Parameters\n" in doc else ""
    have = {p["name"] for p in params} | {"provider"}
    # most commands take their real parameters as **kwargs and only describe them in the docstring: "name : type" then indented help
    for name, kind, text in re.findall(r"^(\w+) : ([^\n]+)\n((?:[ \t]+[^\n]*\n?)*)", listed, re.M) if any(p.kind is p.VAR_KEYWORD for p in inspect.signature(fn).parameters.values()) else ():
        if name not in have:
            params.append({"name": name, "required": False, "default": None, "help": " ".join(text.split())[:300],
                           "choices": re.findall(r"'([^']+)'", text.split("Choices for", 1)[1])[:40] if "Choices for" in text else []})
    return {"path": path, "summary": " ".join(doc.split("\n\n")[0].split())[:400], "params": params}


def catalog(have_key=lambda name: False, cmds=None):
    """Providers and their commands for the left-hand list. A provider that needs a key you have not saved is listed as locked."""
    cmds = cmds or tree()
    groups = {}
    for p in sorted(cmds):
        groups.setdefault(p.split(".")[0], []).append(p)
    return {"groups": [{"id": g, "commands": c, "locked": NEEDS_KEY[g] if g in NEEDS_KEY and not have_key(NEEDS_KEY[g]) else None} for g, c in groups.items()],
            "featured": [{"title": t, "path": p, "params": a} for t, p, a in FEATURED if p in cmds], "total": len(cmds)}


def _cell(v):
    """One table cell as something JSON can carry: numbers stay numbers, NaN becomes empty, everything else is text."""
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    try:
        if v != v:                     # NaT and friends
            return None
    except Exception:  # noqa
        pass
    s = str(v)
    return s[:10] if re.fullmatch(r"\d{4}-\d\d-\d\d[ T]00:00:00(\+00:00)?", s) else s[:300]


def table(result, limit=3000):
    """An OpenBB result (or anything else a command returned) as {"columns", "rows", "total"}; text when it is not a table."""
    try:
        if isinstance(result, list) and result and all(isinstance(x, dict) for x in result):     # some commands answer with plain rows
            import pandas as pd
            result = pd.DataFrame(result)
        df = result if hasattr(result, "itertuples") else result.to_df()
    except Exception:  # noqa: not tabular (a document, a number, a nested answer)
        raw = getattr(result, "results", result)
        return {"columns": [], "rows": [], "total": 0, "text": json.dumps(raw, default=str, indent=1)[:20000]}
    if list(df.index.names) != [None] or not str(df.index.dtype).startswith("int"):
        df = df.reset_index()
    cols = [str(c) for c in df.columns]
    rows = [[_cell(v) for v in r] for r in df.head(limit).itertuples(index=False, name=None)]
    return {"columns": cols, "rows": rows, "total": int(len(df))}


def run(path, params, limiter=None, cmds=None):
    """Run one command with the parameters typed on the page. Only commands found by tree() can be called, with plain values."""
    cmds = cmds or tree()
    if path not in cmds:
        raise ValueError("Unknown OpenBB command.")
    known = {p["name"] for p in describe(path, cmds)["params"]}
    args = {}
    for k, v in (params or {}).items() if isinstance(params, dict) else ():
        if k in known and isinstance(v, (str, int, float, bool)) and v != "":
            v = v.strip() if isinstance(v, str) else v
            args[k] = (True if v.lower() == "true" else False if v.lower() == "false" else int(v) if re.fullmatch(r"-?\d+", v) and not v.startswith("0") else v) if isinstance(v, str) else v
    if limiter is not None:
        limiter.acquire()
    t0 = time.time()
    out = table(cmds[path](**args))
    return dict(out, path=path, args=args, seconds=round(time.time() - t0, 1))


if __name__ == "__main__":             # python -m scanner.obbx : offline self-check on a stand-in for OpenBB (no network, OpenBB not needed)
    import pandas as pd

    class Leaf:
        def cot(self, id: str, limit: int = 5, provider=None, **kwargs):
            """Positions of traders.

            Parameters
            ----------
            provider : str | None
                Who to ask.
            measure : str
                Which columns. (provider: cftc)
                Choices for cftc: 'all', 'positions'

            Returns
            -------
            OBBject
                results : list
            """
            return pd.DataFrame({"date": pd.to_datetime(["2026-01-02", "2026-01-09"]), "long": [1.5, float("nan")], "id": [id, id]}).head(limit)

        def doc(self):
            return {"a": 1}

    class Root:
        user, cftc = Leaf(), Leaf()
    Leaf.__module__ = Root.__module__ = "openbb_fake"
    cmds = tree(Root())
    assert set(cmds) == {"cftc.cot", "cftc.doc"}, cmds                   # "user" is settings, not data
    d = describe("cftc.cot", cmds)
    assert d["summary"] == "Positions of traders." and [(p["name"], p["required"], p["default"]) for p in d["params"]] == [("id", True, None), ("limit", False, 5), ("measure", False, None)] and d["params"][2]["choices"] == ["all", "positions"]
    r = run("cftc.cot", {"id": "088691", "limit": "1", "provider": "evil", "__class__": "x"}, cmds=cmds)
    assert r["args"] == {"id": "088691", "limit": 1}, r["args"]           # unknown names are dropped; a leading zero means a code, not a number
    assert r["columns"] == ["date", "long", "id"] and r["rows"] == [["2026-01-02", 1.5, "088691"]] and r["total"] == 1
    assert run("cftc.cot", {"id": "x"}, cmds=cmds)["rows"][1][1] is None  # NaN must not reach the page: it is not valid JSON
    assert table([{"a": 1, "b": "x"}, {"a": 2}])["rows"] == [[1, "x"], [2, None]]
    assert run("cftc.doc", None, cmds=cmds)["text"].replace(" ", "").replace("\n", "") == '{"a":1}'
    try:
        run("user.cot", {}, cmds=cmds)
        raise AssertionError("settings must not be callable")
    except ValueError:
        pass
    c = catalog(cmds={"cftc.cot": 1, "bls.cpi": 1, "fred.x": 1}, have_key=lambda n: n == "fred_api_key")
    assert [(g["id"], g["locked"]) for g in c["groups"]] == [("bls", "bls_api_key"), ("cftc", None), ("fred", None)] and [f["path"] for f in c["featured"]] == ["cftc.cot"]
    print("obbx ok")
