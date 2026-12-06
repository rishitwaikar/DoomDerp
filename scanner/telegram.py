"""Optional Telegram bot (Settings > Telegram): scheduled messages and commands that YOU assemble from building blocks.

Setup: create a bot with @BotFather, paste its token in Settings, then send the 6-digit pairing code to the bot.
Only the paired chat is ever answered. Nothing here can place a trade.

A message is a list of blocks (BLOCKS below) plus optional free text. Add a block: write a function that takes the
host (see app.py: .engine, .vault, .portfolio(), .events()) and returns Markdown-ish text, and register it in BLOCKS.
The Settings page picks it up by itself.
"""
import html
import random
import re
import threading
import time
from datetime import datetime

import requests

API = "https://api.telegram.org"
WATCH_LINE = re.compile(r"\[\[([A-Z^][A-Z0-9]{0,11}(?:[-.=][A-Z0-9.]{1,5})?)\]\]")     # [[NVDA]], [[BRK-B]], [[BTCUSDT]], [[EURUSD=X]], [[SHEL.L]]


# ---------------------------------------------------------------- blocks: host -> text
def _sgn(x, d=1):
    return "–" if x is None else f"{x:+.{d}f}%"


def b_market(host):
    m = (host.engine.results or {}).get("market") or {}
    if not m.get("indexes"):
        return "*Market*\nNo scan yet."
    out = ["*Market*"]
    for s, x in m["indexes"].items():
        out.append(f"{s} {x['price']:.2f} ({_sgn(x['chg'], 2)}) · {'above' if (x.get('d50') or 0) >= 0 else 'below'} 50-day, "
                   f"{'above' if (x.get('d200') or 0) >= 0 else 'below'} 200-day")
    v, b = m.get("vix"), m.get("breadth") or {}
    if v:
        out.append(f"VIX {v['last']:.2f} ({v['chg']:+.2f}) · {v['band']}")
    if b.get("pct50") is not None:
        out.append(f"Breadth: {b['pct20']}% above 20-day · {b['pct50']}% above 50-day · {b['pct200']}% above 200-day")
    return "\n".join(out)


def _table(title, rows, key, n=10):
    rows = [r for r in rows if r.get(key) is not None]
    return f"*{title}*\n" + ("\n".join(f"{r['t']} ${r['price']:.2f} · {_sgn(r.get(key), 0)}" for r in rows[:n]) or "Nothing to show.")


def b_ranks(host):
    liquid = [r for r in host.engine.rows() if (r.get("dvol_m") or 0) >= 5 and (r.get("price") or 0) >= 5]
    return _table("Strongest over 3 months ($5M+ a day)", sorted(liquid, key=lambda r: -(r.get("m3") or -999)), "m3")


def b_movers(host):
    liquid = [r for r in host.engine.rows() if (r.get("dvol_m") or 0) >= 5 and r.get("chg") is not None]
    s = sorted(liquid, key=lambda r: -r["chg"])
    return _table("Biggest gainers today", s, "chg", 5) + "\n\n" + _table("Biggest losers today", s[::-1], "chg", 5)


def b_stage(host):
    rows = [r for r in host.engine.rows() if (r.get("st") or {}).get("stage") == "2A" and (r.get("dvol_m") or 0) >= 2]
    rows.sort(key=lambda r: r["st"]["days"])
    return "*New Stage 2 advances (daily bars)*\n" + ("\n".join(f"{r['t']} ${r['price']:.2f} · day {r['st']['days']} · {_sgn(r['st']['ext'])} vs 150-day" for r in rows[:10]) or "None right now.")


def b_watchlist(host):
    rows = {r["t"]: r for r in host.engine.rows()}
    tick = WATCH_LINE.findall(host.vault.read_rel("Watchlist.md") or "")
    return "*Watchlist*\n" + ("\n".join(f"{t} ${rows[t]['price']:.2f} ({_sgn(rows[t]['chg'], 2)})" if t in rows else f"{t} (not in the last scan)"
                                        for t in dict.fromkeys(tick)) or "Empty. Add lines like `- [[NVDA]] why` to Watchlist.md in your vault.")


def b_portfolio(host):
    p = host.portfolio()
    if p.get("error") or not p.get("positions"):
        return "*Portfolio*\n" + (p.get("error") or "No positions entered (Portfolio tab).")
    t = p["totals"]
    usd = lambda x: ("-" if x < 0 else "+") + f"${abs(x):,.0f}"
    return (f"*Portfolio*\nBehaves like {t['bwd']:+g} {t['bench']} {t['unit']} ({usd(t['bwd_dollars'])} of market exposure).\n"
            + "\n".join(f"Market {w['move']:+d}%: {usd(w['pl'])}" for w in p["whatif"]) + f"\nHedge idea: {p['hedges'][0]['title']}")


def b_calendar(host):
    today = datetime.now().date().isoformat()
    ev = [e for e in host.events(4) if e.get("date", "") >= today and e.get("impact") in ("high", "medium")][:8]
    return "*Next few days*\n" + ("\n".join(f"{e['date'][5:]} {e.get('time') or ''} {e.get('label') or e.get('title') or ''}".strip() for e in ev) or "Nothing scheduled.")


BLOCKS = {"market": ("Market: indexes, VIX, breadth", b_market), "ranks": ("Strongest stocks over 3 months", b_ranks),
          "movers": ("Today's biggest gainers and losers", b_movers), "stage": ("New Stage 2 advances", b_stage),
          "watchlist": ("Your watchlist (vault/Watchlist.md)", b_watchlist), "portfolio": ("Portfolio: beta-weighted delta and a hedge", b_portfolio),
          "calendar": ("Economic events in the next few days", b_calendar)}

# Shown in Settings the first time, as examples to edit or delete. Times are in the time zone chosen there.
EXAMPLE_SCHEDULES = [
    {"id": "ex1", "name": "Before the open", "time": "09:15", "days": [0, 1, 2, 3, 4], "blocks": ["market", "calendar", "watchlist"], "text": "", "on": False},
    {"id": "ex2", "name": "Midday check", "time": "12:30", "days": [0, 1, 2, 3, 4], "blocks": ["market", "movers"], "text": "", "on": False},
    {"id": "ex3", "name": "After the close", "time": "16:20", "days": [0, 1, 2, 3, 4], "blocks": ["market", "stage", "portfolio"], "text": "Run a scan to refresh the numbers.", "on": False},
]
EXAMPLE_COMMANDS = [{"name": "market", "blocks": ["market"], "text": ""}, {"name": "screens", "blocks": ["ranks"], "text": ""},
                    {"name": "stage", "blocks": ["stage"], "text": ""}, {"name": "watchlist", "blocks": ["watchlist"], "text": ""},
                    {"name": "hedge", "blocks": ["portfolio"], "text": ""}]


def compose(host, blocks, text=""):
    parts = []
    for b in blocks or []:
        if b in BLOCKS:
            try:
                parts.append(BLOCKS[b][1](host))
            except Exception as e:  # noqa: one broken block must not lose the message
                parts.append(f"*{BLOCKS[b][0]}*\n(failed: {e})")
    if str(text or "").strip():
        parts.append(str(text).strip())
    return "\n\n".join(parts) or "(empty message: tick at least one block or add text)"


def clean_schedules(items):
    """Validate what the Settings page sends."""
    out = []
    for s in (items or [])[:40]:
        tm = str(s.get("time") or "")
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", tm):
            continue
        out.append({"id": re.sub(r"\W", "", str(s.get("id") or ""))[:16] or f"s{random.randrange(10**8)}", "name": str(s.get("name") or "")[:60], "time": tm,
                    "days": sorted({int(d) for d in (s.get("days") or []) if str(d).isdigit() and 0 <= int(d) <= 6}),
                    "blocks": [b for b in (s.get("blocks") or []) if b in BLOCKS], "text": str(s.get("text") or "")[:2000], "on": bool(s.get("on"))})
    return out


def clean_commands(items):
    out = []
    for c in (items or [])[:40]:
        name = re.sub(r"[^a-z0-9_]", "", str(c.get("name") or "").lower().lstrip("/"))[:32]
        if name and name not in ("help", "start"):
            out.append({"name": name, "blocks": [b for b in (c.get("blocks") or []) if b in BLOCKS], "text": str(c.get("text") or "")[:2000]})
    return out


def to_html(md):
    """The little Markdown the blocks use (*bold*, `code`) as Telegram HTML."""
    t = html.escape(md, quote=False)
    t = re.sub(r"\*([^*\n]+)\*", r"<b>\1</b>", t)
    return re.sub(r"`([^`\n]+)`", r"<code>\1</code>", t)


def due(s, now, sent):
    """Should schedule s fire at datetime `now`? `sent` maps id -> the date it last fired."""
    return bool(s.get("on")) and now.weekday() in s.get("days", []) and now.strftime("%H:%M") == s.get("time") and sent.get(s["id"]) != now.date()


class Telegram:
    def __init__(self, host, load_settings, save_settings):
        self.host, self._load, self._save_st = host, load_settings, save_settings
        self.pair_code, self.offset, self._sent = None, 0, {}
        self.status = {"state": "off", "msg": ""}
        threading.Thread(target=self._loop, daemon=True).start()

    @property
    def cfg(self):
        return self._load().get("telegram") or {}

    def _store(self, cfg):
        st = self._load()
        st["telegram"] = cfg
        self._save_st(st)

    def paired(self):
        return bool(self.cfg.get("token") and self.cfg.get("chat_id"))

    def info(self):
        tok = self.cfg.get("token") or ""
        return {"configured": bool(tok), "paired": self.paired(), "token_hint": ("…" + tok[-4:]) if tok else "",
                "pair_code": self.pair_code if tok and not self.paired() else None, **self.status}

    def set_token(self, token):
        token = token.strip()
        if not re.fullmatch(r"\d{6,12}:[A-Za-z0-9_-]{30,}", token):
            raise ValueError("That does not look like a bot token (it should look like 123456789:AA…).")
        self._store({"token": token})
        me = self._call("getMe")                     # raises if the token is wrong
        self.pair_code = f"{random.SystemRandom().randrange(10**6):06d}"
        self.status = {"state": "pairing", "msg": f"Bot @{me.get('username')} connected. Send it the code {self.pair_code}."}

    def off(self):
        self._store({})
        self.pair_code, self.status = None, {"state": "off", "msg": ""}

    def _call(self, method, params=None, timeout=20):
        try:
            r = requests.post(f"{API}/bot{self.cfg['token']}/{method}", data=params or {}, timeout=timeout)
            d = r.json()
        except (requests.RequestException, ValueError) as e:
            raise RuntimeError(f"can't reach Telegram ({type(e).__name__})") from None      # never echo the URL: it holds the token
        if not d.get("ok"):
            raise RuntimeError(d.get("description") or "Telegram error")
        return d.get("result")

    def send(self, text, chat_id=None):
        chat_id = chat_id or self.cfg.get("chat_id")
        if not chat_id:
            return False
        parts, cur = [], ""
        for ln in to_html(text).split("\n"):          # Telegram's limit is 4,096 characters: split between lines
            if cur and len(cur) + len(ln) + 1 > 3900:
                parts.append(cur)
                cur = ""
            cur = (cur + "\n" + ln) if cur else ln[:3900]
        for part in parts + [cur]:
            self._call("sendMessage", {"chat_id": chat_id, "text": part, "parse_mode": "HTML", "disable_web_page_preview": "true"})
        return True

    # ---------------------------------------------------------------- commands
    def answer(self, text):
        st = self._load()
        cmd = text.strip().split()[0].lstrip("/").split("@")[0].lower() if text.strip() else ""
        cmds = {c["name"]: c for c in st.get("tg_commands") or []}
        if cmd in cmds:
            return compose(self.host, cmds[cmd]["blocks"], cmds[cmd]["text"])
        return "*Commands*\n" + ("\n".join("/" + n for n in cmds) or "None yet: add some in Settings > Telegram.") + "\n/help"

    def _handle(self, upd):
        msg = upd.get("message") or {}
        chat, text = (msg.get("chat") or {}).get("id"), (msg.get("text") or "").strip()
        if not chat or not text:
            return
        cfg = self.cfg
        if not cfg.get("chat_id"):
            if self.pair_code and text == self.pair_code:
                self._store(dict(cfg, chat_id=chat))
                self.pair_code, self.status = None, {"state": "on", "msg": "Paired."}
                self.send("Paired with the stock screener. Send /help for commands.", chat)
            return                                    # anyone else: silence
        if chat == cfg["chat_id"]:
            self.send(self.answer(text), chat)

    def _loop(self):
        while True:
            try:
                if not self.cfg.get("token"):
                    time.sleep(5)
                    continue
                if self.paired() and self.status["state"] != "on":
                    self.status = {"state": "on", "msg": ""}
                for upd in self._call("getUpdates", {"offset": self.offset, "timeout": 20}, timeout=30) or []:
                    self.offset = upd["update_id"] + 1
                    self._handle(upd)
                self.tick()
            except Exception as e:  # noqa
                self.status = dict(self.status, msg=str(e)[:200])
                time.sleep(15)

    def tick(self, now=None):
        """Send any scheduled message whose minute has come (called at least every 20 seconds while a bot is connected)."""
        st = self._load()
        if not self.paired():
            return
        if now is None:
            try:
                from zoneinfo import ZoneInfo
                now = datetime.now(ZoneInfo(st.get("tg_timezone") or "America/New_York"))
            except Exception:  # noqa: unknown zone name
                now = datetime.now()
        for s in st.get("tg_schedules") or []:
            if due(s, now, self._sent):
                self._sent[s["id"]] = now.date()
                self.send(compose(self.host, s["blocks"], s["text"]))


if __name__ == "__main__":             # python -m scanner.telegram : offline self-check
    s = clean_schedules([{"time": "09:15", "days": [0, "4", 9], "blocks": ["market", "nope"], "on": 1}, {"time": "25:00"}])[0]
    assert s["days"] == [0, 4] and s["blocks"] == ["market"] and s["on"]
    mon = datetime(2026, 12, 7, 9, 15)
    assert due(s, mon, {}) and not due(s, mon, {s["id"]: mon.date()}) and not due(s, mon.replace(minute=16), {}) and not due(s, mon.replace(day=8), {})
    assert clean_commands([{"name": "/My-Cmd!", "blocks": ["stage"]}, {"name": "help"}]) == [{"name": "mycmd", "blocks": ["stage"], "text": ""}]
    assert to_html("*a<b*") == "<b>a&lt;b</b>"

    class H:
        class engine:
            results = None
            rows = staticmethod(lambda: [])
    assert "No scan yet" in compose(H, ["market"], "hello") and compose(H, ["market"], "hello").endswith("hello")
    print("telegram ok")
