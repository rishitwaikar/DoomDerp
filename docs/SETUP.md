# Setting up and extending DoomTerminal

How to connect real data sources on your own computer, and recipes for making the app your own. Each one says **what exists**, **what to change**, and **how to check it**, with
exact file and function names, so a person or a coding assistant reading this folder can follow it without guessing.

## Start here: let an AI assistant do the editing

You do not have to make these changes by hand. **Point an AI coding assistant at this folder, wherever you installed
it, and let it work inside the folder to tailor the app to your needs.** With [Television](#15-television) running, the
same assistant can also put its results on the Television tab.

1. Open the project folder in an assistant that can read and edit files and run commands: Claude Code, Cursor,
   GitHub Copilot, Codex, or any similar tool. (In a terminal: `cd` into the folder and start the assistant there.)
2. Ask it to read `README.md` and this file first. Every recipe below names the exact files and functions, so it does
   not have to guess.
3. Say what you want in plain words: "add the Tokyo exchange as a market", "connect my broker's positions to the
   Portfolio tab", "add a bot that buys 52-week highs", "make a blue theme".
4. Have it run `bash tests/selfcheck.sh` and start the app with `SCANNER_MOCK=1 python3 run.py` to check its work
   on made-up data before you use real data.

Two cautions. Your keys and tokens live in `data/settings.json`: tell the assistant not to print, copy or commit
anything from `data/`. And [section 0](#0-your-data-your-responsibility) applies to whatever it connects for you.

Ground rules that hold everywhere:

- The backend is plain Python in `scanner/`; every route is in `app.py`; the page is `static/index.html` + `static/app.js`
  (no build step: edit, save, reload the browser).
- Anything fetched from the internet should go through the shared rate limiter (`ENGINE.side_limiter()` in `app.py`)
  and be cached in `data/`, which is git-ignored.
- Secrets (API keys, tokens) live only in `data/settings.json`. Add the key's name to `SECRETS` in `scanner/engine.py`
  and it is never sent back to the browser.
- `SCANNER_MOCK=1 python3 run.py` runs everything on made-up data: use it while you build.
- `bash tests/selfcheck.sh` runs the offline self-checks. A new module with real logic should end with its own
  `if __name__ == "__main__":` check and be added to that list.

Contents: [Your data, your responsibility](#0-your-data-your-responsibility) · [Screens](#1-screens-add-your-own-screen) · [Portfolio](#2-portfolio-connect-your-broker) ·
[Insiders](#3-insiders-real-data-on-your-own-computer) · [Credit](#4-credit-real-gauges-on-your-own-computer) ·
[Search](#5-search-deeper-financials) · [Notes](#6-notes-how-the-graph-connects) · [Telegram](#7-telegram) ·
[Themes](#8-a-different-theme) · [Backtests](#9-backtest-strategies) · [AI providers](#10-ai-providers) ·
[Live data](#11-live-data) · [Markets](#12-markets-the-menu-at-the-top-and-adding-your-own) ·
[OpenBB](#13-openbb-prices-credit-and-insiders) · [Bots](#14-doombot-add-a-bot)

---

## 0. Your data, your responsibility

**This repository contains code only. It ships no market data, no filings and no economic series**, and it runs no
server that hands data to anyone. The only figures in the folder are the made-up demo data.

When you turn a data source on, **your own copy of the app, on your own computer, asks that source directly**, with
your own connection and (where one is needed) your own API key, and keeps the result in the git-ignored `data/`
folder for your personal use. Nothing passes through the authors of this project, and nothing you download is sent
anywhere else. That means:

- You are the user of each source, and you are the one who agrees to its terms: Yahoo Finance, Binance,
  FRED (the Federal Reserve Bank of St. Louis; a free API key and its terms of use; some series there belong to third
  parties such as index providers and carry their own conditions), the SEC's EDGAR system (public filings; it asks for
  fair, rate-limited access), and OpenBB and any provider you reach through it.
- Do not commit or publish anything from `data/`. Sharing your screenshots, exports or a hosted copy of the app can
  amount to redistributing someone else's data: check that source's terms before you do.
- The steps in this guide are instructions for connecting to public services yourself. They are not a licence to any
  data, and not legal advice. If you plan to use the data commercially or to redistribute it, read the terms or ask a
  lawyer.

The software itself is provided "as is", without warranty, under the Apache License 2.0 (see `LICENSE`, sections 7
and 8).

---

## 1. Screens: add your own screen

**What exists.** The Screens tab has two chips, *Ranks* and *Stage Analysis*. Each stock is one "row": a dict built by
`compute_row()` in `scanner/metrics.py` (price, returns, dollar volume, 52-week figures, `st` = its stage) plus the
1–99 ranks added by `rank_universe()`. The browser gets all rows from `GET /api/results` and filters and sorts them
itself. Stage Analysis is the worked example of a screen: its rules are in `scanner/stage.py`.

**To add a screen** (say, "Pullbacks": stocks in Stage 2 that are 8–20% off their high):

1. **Compute what you need, once per stock.** If your screen needs a new figure, add it to the dict returned by
   `compute_row()` (you have the full daily OHLCV arrays there). Keep it a plain number, boolean or small dict.
   For anything bigger, add a module like `scanner/stage.py` with an `analyse(df)` function and call it from `compute_row()`.
2. **Add the chip.** In `static/app.js`, `syncFilters()` builds the chips from a list of `[id, label, tooltip]`:
   add `["pullback", "Pullbacks", "Stage 2 stocks 8–20% below their high"]`.
3. **Add its columns.** `COLS` in `static/app.js` maps a view id to its table columns; each column is
   `{k: sort key, l: heading, tip, cell: r => "<td>…</td>"}`. Add `COLS.pullback = [...]`, reusing entries from the others.
4. **Add its filter.** In `passes(r)`, add `if (S.view === "pullback" && !(r.st?.stage === "2" && r.from_high >= 8 && r.from_high <= 20)) return false;`
5. **Pick its default sort** in `setView()` (the line that sets `S.sort`).
6. Optional: in the drawer, `openDrawer()` asks `/api/stock` for the chart; pass `stage: true` there for your view if
   you want the moving averages drawn, as the Stage Analysis view does.

**Check it.** Run with `SCANNER_MOCK=1`, press Full scan, click your chip. If you changed `compute_row()`, the new
field only appears after the next scan (results are stored in `data/results.json`).

The same row dicts feed Telegram blocks and backtests, so a figure you add here is available there too.

## 2. Portfolio: connect your broker

**What exists.** The Portfolio tab turns a list of positions into a **beta-weighted delta** (how many SPY shares the
whole account behaves like), a what-if table and hedge ideas. The maths is in `scanner/portfolio.py`:
`analyse(items, closes)` and `hedge_plan()`. Positions are typed in by hand and saved to `data/portfolio.json` as

```json
[{"und": "AAPL", "kind": "stock", "qty": 100, "avg": 182.50, "opened": "2026-09-14"},
 {"und": "SPY", "kind": "put", "qty": -2, "avg": 6.10, "strike": 540, "exp": "2027-03-19"}]
```

`kind` is `stock`, `call` or `put`; `qty` is shares or contracts, negative when short (or send a positive `qty` with
`"side": "short"`). `avg` (entry price per share) and `opened` (entry date) are optional and drive the profit-and-loss columns. `Host.portfolio()` in `app.py`
loads that file, validates it with `portfolio.clean()` and calls `analyse()`.

**To pull positions from your broker instead:**

1. Add `scanner/broker.py` with one function, `positions(settings) -> list`, that calls your broker's API (most have a
   read-only "list positions" endpoint and an official Python client) and returns the list shape above. Map option
   symbols to `und` / `kind` / `strike` / `exp`; convert futures or crypto to whatever underlying you want to beta-weight.
2. Store the credentials: add keys such as `broker_token` to `DEFAULT_SETTINGS` and `SECRETS` in `scanner/engine.py`,
   accept them in the `/api/settings` handler in `app.py`, and add input fields to the Settings section of
   `static/index.html` (copy the "AI assistant" card and its three lines in `static/app.js`).
3. In `Host.portfolio()`, use `broker.positions(eng.load_settings())` when a token is saved, and fall back to the
   file otherwise. Keep the call to `portfolio.clean()`: it is the validation at the boundary.
4. Better deltas: `analyse()` estimates option deltas from the stock's realised volatility. If your broker returns
   live deltas or implied volatility, pass them through on each item and use them in `analyse()` where `bs()` is called.

**Keep it read-only.** Use a read-only token where the broker offers one, and do not add order placement: the app's
local web server has no login. **Check it:** `python -m scanner.portfolio` still passes, and the tab shows your positions.

To hedge against something other than SPY (BTC for a crypto book, a sector ETF), change the benchmark ticker in
`Host.portfolio()` / `analyse()` and the `ETF_BETA` table.

## 3. Insiders: real data on your own computer

**What exists.** The tab is hidden by default and shows made-up trades from `demo()` in `scanner/insiders.py`.

**The quick way: OpenBB.** Set Settings → Data source to OpenBB ([section 13](#13-openbb-prices-credit-and-insiders); `run.py` has already
installed it), then tick **Insiders** under Settings → Tabs. The tab now shows real open-market
purchases and sales by company insiders, taken from the companies' public filings through OpenBB's `sec` provider.
No key is needed. It covers your watchlist plus the 25 strongest liquid stocks of the last scan, loaded in the
background and cached for a day (`data/insiders/`); type any other ticker to load that one. Awards, option
exercises and gifts are left out (`from_records()` in `scanner/insiders.py`). There are no Congress trades: OpenBB
has no feed for them.

**Your own source instead.** The page only needs this payload from `GET /api/insiders` (see `app.py`):

```
corp:      [ticker, filed, traded, owner, title, "P" or "S", shares, price, value, shares_after, source]
congress:  [ticker, filed, traded, member, district, "P" or "S", amount_low, amount_high, owner, asset, doc_id]
```

Dates are `YYYY-MM-DD` strings; "P" is a purchase, "S" a sale; Congress amounts are the reported range.

1. Choose a source: an open-source library such as [edgartools](https://github.com/dgunning/edgartools), or a data
   vendor's API. Read its terms and rate limits first, and identify yourself where it asks you to.
2. Write a loader that returns corp (and, if you have them, congress) rows and pass them to `payload()` in
   `scanner/insiders.py`; `scanner/obbdata.py` (`Insiders`) is the model for fetching in the background and caching.
3. Call it in the `/api/insiders` route in `app.py`, next to the OpenBB branch.

**Check it:** `python -m scanner.insiders` passes; the stat row, "Cluster buys", "Biggest buyers" and the trades
table all fill from your rows with no change to the page.

## 4. Credit: real gauges on your own computer

**What exists.** Hidden by default. The **ticker lookup is real** (Yahoo annual statements → `ratios()` in
`scanner/credit.py`). The two **gauges are example figures** returned by `gauges()`.

**The quick way: OpenBB + FRED.**

1. Get a free API key from FRED (the St. Louis Fed's data service): create an account on its website and request a
   key. Its terms of use apply to you.
2. Paste the key into **Settings → Data source → FRED API key**.
3. Set Settings → Data source to OpenBB and tick **Credit** under Settings → Tabs.

The gauges are then built by `live_gauges()` in `scanner/credit.py` from five series fetched by
`scanner/obbdata.py`: `BAA10Y` (Baa corporate yield minus the 10-year Treasury), `BAMLH0A0HYM2` and `BAMLC0A0CM`
(high-yield and investment-grade spreads), `DFII10` (10-year real yield) and `DGS10`. They are cached for 12 hours
in `data/credit_gauges.json`. If the key or a provider is missing, the tab says why and shows the example gauges.
The two spread series belong to an index provider and FRED may only offer a few years of them: the percentile
shown is against whatever history you receive.

**Your own source instead.** Each gauge is

```python
{"key": "credit", "name": "Corporate credit", "what": "Baa corporate yield minus 10-year Treasury", "unit": "pts",
 "value": 1.75, "asof": "2026-12-04", "pct": 22, "since": "1986", "label": "Fair to rich", "note": "…",
 "extra": [{"name": "High-yield spread", "value": 3.10, "pct": 12}]}
```

`pct` is where today's value sits in its own history (0–100). Build a `{series id: pandas Series}` dict from your
source and pass it to `live_gauges()`, or return your own list in the same shape from the `/api/credit` route.

**Check it:** `python -m scanner.credit` passes; the gauge cards show your values and a bar at `pct`.

## 5. Search: deeper financials

Out of the box the Search tab shows what Yahoo carries: about five quarters and four years of income statements.
For 8 to 12 quarters and 5 years as filed, DoomTerminal uses [edgartools](https://github.com/dgunning/edgartools)
(MIT, free, no key), an open-source library that reads the SEC's public company-filings database.

1. `python3 run.py` installs it from `requirements-edgar.txt` (Python 3.11 or newer). If that failed, run
   `.venv/bin/pip install edgartools`.
2. In **Settings → Data source**, type your name and e-mail under **SEC identity** and press Save. The SEC asks every
   program that reads its filings to say who is asking; it is sent only to sec.gov, from your computer, and saved only
   in `data/settings.json`. Leave it blank to keep this switched off.
3. Search a US stock: the financials table now says "SEC filings via edgartools". The **Value** tab also switches: P/E,
   price/book, margin and free-cash-flow yield are worked out from the last four filed quarters (cash flow: the last
   filed year) at the latest scan price; EV/EBITDA, dividend yield and debt/equity stay Yahoo's.
4. The **Insiders** tab (tick it under Settings → Tabs) shows real trades too: with OpenBB as the data source it uses
   OpenBB's SEC route, otherwise edgartools reads each company's ten latest Form 4 filings (about 20 requests a
   company, in the background, cached for a day). If the SEC has nothing usable for a
   ticker (foreign and OTC companies often), the table falls back to Yahoo and the reason is listed under the result.

You are the one downloading from the SEC, under your own name and its fair-access rules (edgartools keeps under the
SEC's request limit). DoomTerminal includes no SEC data and none of edgartools' code. The code is `scanner/filings.py`:
`CONCEPTS` maps each row of the table to the accounting concepts that carry it, so add a concept there if a company
reports under a different one. Fourth quarters are worked out as the year minus its three filed quarters and marked `≈`.

**Check it:** `python -m scanner.filings` passes (it tests the parsing on a made-up company, without the network).

## 6. Notes: how the graph connects

**What exists.** `vault/` is a folder of Markdown files (it also opens as an Obsidian vault). `scanner/vault.py`
turns it into the graph the Notes tab draws; `static/notes/notes.js` draws it.

How notes become stars and lines:

| You write | What happens |
|---|---|
| A file `vault/Playbook/Earnings gaps.md` | One node titled "Earnings gaps", in the group "Playbook" (the top folder), coloured by group |
| `[[Earnings gaps]]` in another note | A line between the two notes. `[[Title\|shown text]]` and `[[Title#heading]]` work too |
| The words "Earnings gaps" in another note's text, without brackets | Also a line: titles of 4+ letters are matched as whole words |
| A ticker-named note, `vault/Tickers/NVDA.md` | Linked from every note that contains `NVDA` or `$NVDA` exactly (upper-case, up to 5 letters) |
| `[[Something]]` with no such note | Nothing: unresolved links are ignored, so no ghost nodes appear |
| A note with no links at all (a stray) | It is tied to the best-connected note in its own folder (or in the whole vault), so nothing floats away |
| A note named `index`, `log`, `agents` or `vault health` | Never linked: hub notes would connect everything to everything |
| `- [[NVDA]] why` in `vault/Watchlist.md` | NVDA is on the watchlist: highlighted in the graph, listed in the left-edge panel and in the Telegram `watchlist` block |
| `#tags` and `tags: [a, b]` in front matter | Read and kept on the node (`tags`), not drawn |

Bigger stars have more links; brighter stars were edited recently (2 days, then 30 days).

**A structure that gives a useful graph:** one note per stock in `Tickers/`, one per setup or rule in `Playbook/`,
dated entries in `Journal/` that mention tickers and playbook titles in plain text. The mentions connect themselves.

**Things you can change:**

- Group colours: `GROUP_COL` in `static/notes/notes.js`. A folder not listed gets one of the `EXTRA` colours.
- Which folders rank higher when the AI assistant looks for notes: `FOLDER_W` in `scanner/vault.py`.
- Draw tags as hub nodes: in `Vault.graph()` the loop `for i, n in enumerate(nodes[:0])` is switched off; change
  `nodes[:0]` to `nodes[:n_real]`.
- Let strays float: delete the block under the comment "nothing floats" in `Vault.graph()`.
- Show unresolved links as faint nodes: where the comment says "unresolved link", append a node with
  `"group": "unresolved", "path": None` and link to it (the page already styles that group).
- The folders offered by the **+** button: the `<select id="nnFolder">` in `static/notes/index.html`.
- The scenery (stars, Milky Way, shooting stars): `static/notes/sky.js`.

**Check it:** edit a note and reload `/notes`; the graph rebuilds whenever a file changes.

## 7. Telegram

**What exists.** `scanner/telegram.py`: a bot you create yourself, paired to one chat, that sends **scheduled
messages** and answers **commands**. Both are lists of **blocks** plus free text, assembled in Settings → Telegram.

**Set it up:** in Telegram, talk to `@BotFather`, send `/newbot`, copy the token into Settings → Telegram → Connect,
then send the 6-digit code the page shows to your new bot. Tick blocks, set times and days, Save. The app must be
running for messages to go out, and they use the last scan, so run *Update prices* first for fresh numbers.

**Add a block** (the only code you normally write):

```python
# scanner/telegram.py
def b_gaps(host):
    rows = [r for r in host.engine.rows() if (r.get("chg") or 0) >= 8 and (r.get("dvol_m") or 0) >= 5]
    return "*Up 8% or more today*\n" + ("\n".join(f"{r['t']} {r['chg']:+.1f}%" for r in rows[:15]) or "None.")

BLOCKS["gaps"] = ("Stocks up 8% or more today", b_gaps)
```

`host` gives you `host.engine.rows()` (every stock's row), `host.engine.results["market"]` (indexes, VIX, breadth),
`host.vault` (your notes), `host.portfolio()` and `host.events(days)`. Return text; `*bold*` and `` `code` `` are
converted. The block appears as a tick-box in Settings by itself, for schedules and commands alike.

**Other changes:** example schedules and commands are `EXAMPLE_SCHEDULES` / `EXAMPLE_COMMANDS`. A command that takes
an argument (`/stock NVDA`) needs a branch in `Telegram.answer()`, which receives the whole message text. To send a
message from anywhere in the backend: `TG.send("text")` in `app.py`. Messages on an event rather than a clock
(a stock crossing a level) belong at the end of `Engine._publish()`, which runs after every scan.

**Check it:** *Preview* in Settings shows a message without sending it; `python -m scanner.telegram` checks the scheduler.

## 8. A different theme

**What exists.** `static/style.css` holds layout and a neutral default palette as CSS variables. `static/doomterminal.css`
is loaded after it and only overrides colours, fonts and corner shapes. The Notes page has its own palette. Two themes ship:
**EvilCharts** (the default: black with green and red, rounded cards, pill tabs, the Geist typeface) and **Doomterminal**
(amber on black, square).

**To make a new theme:**

1. Copy `static/doomterminal.css` (or `static/evilcharts.css`) to `static/mytheme.css` and change the variables at the top:
   `--page` (background), `--surface`, `--surface-2`, `--line`, `--ink` (text), `--ink-2`, `--muted`, `--accent`,
   `--good` / `--bad` / `--warn` (and their `-mark` / `-soft` variants), `--s1`…`--s7` (chart series).
   Everything on the page, including the SVG charts, reads these.
2. Load it: see step 5. With no theme stylesheet at all you get the plain default palette (it follows the system
   light/dark setting).
3. Candle colours on the canvas chart come from `--good-mark` / `--bad-mark`; the moving-average colours are
   `MA_COL` in `static/app.js`; the daily-moves heat squares are the two `rgba(...)` colours in `dailyMoves()`.
4. Notes page: the `:root` variables at the top of `static/notes/notes.css` (`--bg`, `--text`, `--cyan` = accent,
   `--line`…) and the `UI` and `GROUP_COL` objects at the top of `static/notes/notes.js`.
5. The switcher is **Settings → Theme**. It stores the choice in the browser and sets `<html data-theme="...">`
   and loads exactly one theme stylesheet (the small script at the top of `static/index.html`):
   `static/evilcharts.css` or `static/doomterminal.css`. To add yours, add its name to that script and an `<option>` to
   the `#s_theme` select. The Notes page takes its theme from the `:root[data-theme="evil"]` block at the end of
   `static/notes/notes.css` (the accent is the `--acc` variable, as `r,g,b`) and the `EVIL` lines in `notes.js`.
   The Geist fonts are in `static/fonts/` with their licence.

**Check it:** reload; no restart needed for CSS.

## 9. Backtest strategies

Backtests for every market live in one place: **DoomBot → Backtest**, so each strategy is put through
the same tests (significance, the honest range of its Sharpe ratio, how many variants were tried, costs). The two
strategies that used to sit in each market's own Backtest tab are bots there now: "Near one-year highs" and
"Benchmark above its 200-bar average". Tick the market you want to test them on.

The tab is a pipeline of three stages: DoomBT decides whether the result is real, the backtest report describes it,
and NautilusTrader replays it order by order ([section 14](#14-doombot-add-a-bot)). The report carries a **health check** of nine points: real
prices (not demo data); profit after costs; a t-statistic of 3 or more; a record long enough for a Sharpe t-statistic
of 2; a Sharpe ratio still positive at the low end of its range; a 95% chance the true Sharpe is above zero; not the
product of many tries; positive alpha against the benchmark; and a worst fall no deeper than three years of its
return. The gates and thresholds are `scorecard()` in `scanner/bots.py`: change them there.

To add a strategy, write a bot: [section 14](#14-doombot-add-a-bot). The scan caches hold about two years;
the Backtest tab's **Download 10 years of history** button fetches more for the ticked markets' bot symbols.

## 10. AI providers

`scanner/assistant.py`: a provider is a function `(key, model, base, system, msgs) -> text` registered in `PROVIDERS`.
Anything that speaks the OpenAI chat-completions format already works through the "OpenAI-compatible" provider and a
base URL. What the model sees is built in `build_prompt()`; the instructions are `SYSTEM`.

**The three switches** (Notes, Scanner, Internet) in the Notes chat are sent to `POST /api/notes/ask` as `notes`,
`scanner` and `web`. Notes controls the vault search in `assistant.ask()`; Scanner adds `scanner_context()` from
`app.py` (edit that function to send more or fewer figures); Internet passes `web=True` to the provider function,
which switches on that provider's own web search tool. A provider you add takes the same `web` argument: use it if
the service has a search tool, or raise `ValueError` with a clear message if it does not.

## 11. Live data

**What exists.** Everything runs on Yahoo Finance: daily bars that are final after the close, intraday values that
can lag, and option quotes delayed about 15 minutes. There is no live feed in the app, and there cannot be a free
one: **real-time prices only come from a brokerage API or a paid market-data service or exchange feed, each with
its own API key.** If you have one (most brokers give API access to funded accounts), this is how to wire it in.

How prices flow today, so you know where to plug in:

- `ENGINE.prices` (in `scanner/engine.py`) is a dict `{ticker: DataFrame}` of daily bars with the columns
  `Open, High, Low, Close, Volume` and a date index. Today's bar is simply the last row.
- `Engine._publish()` turns those bars into the rows every tab reads (`data/results.json`, served by `/api/results`).
- The page polls `/api/status` and reloads its data whenever a scan's phase changes to `done`.

**To add live prices:**

1. **Write the feed.** Add `scanner/live.py` with one function:

   ```python
   def quotes(tickers, settings):
       """{ticker: {"open": …, "high": …, "low": …, "last": …, "volume": …}} for today, from your provider."""
   ```

   Call your provider's batch-quote endpoint (ask for many symbols per request) or keep a websocket open and return
   its latest snapshot. Map the provider's symbol format to the app's (`BRK-B`, not `BRK.B` or `BRK/B`).
2. **Store the key.** Add `live_api_key` (and whatever else the provider needs) to `DEFAULT_SETTINGS` and `SECRETS`
   in `scanner/engine.py`, accept it in the `/api/settings` handler in `app.py`, and add the input to Settings
   (copy the "AI assistant" card in `static/index.html` and its lines in `static/app.js`).
3. **Patch today's bar and republish.** Add a method to `Engine`:

   ```python
   def apply_quotes(self, quotes):
       today = pd.Timestamp.today().normalize()
       for t, q in quotes.items():
           df = self.prices.get(t)
           if df is not None and q.get("last"):
               df.loc[today, ["Open", "High", "Low", "Close", "Volume"]] = [q["open"], q["high"], q["low"], q["last"], q["volume"]]
       st = load_settings()
       self.side_limiter()                      # _publish reports the request count, so a limiter must exist
       universe = self._universe(st)
       self._publish([u["ticker"] for u in universe if u["ticker"] not in sources.BENCHMARKS],
                     {u["ticker"]: u for u in universe}, st, 1, "live")
       self._set(phase="live")
   ```

   Writing to `df.loc[today]` adds the row if it is not there yet and overwrites it if it is, so calling this every
   few minutes is safe. Include SPY, QQQ, IWM, DIA and `^VIX` in what you fetch so the Market tab moves too.
4. **Run it on a timer.** In `app.py`, start a daemon thread that, while a `live_on` setting is true and the market
   is open (a weekday between 9:30 and 16:00 New York time: use `zoneinfo.ZoneInfo("America/New_York")`), calls
   `live.quotes(...)` then `ENGINE.apply_quotes(...)` every few minutes, and skips a turn when `ENGINE.status["running"]`
   is true so it never collides with a scan.
5. **Let the page follow.** In `pollStatus()` in `static/app.js`, add `"live"` to the list of phases that trigger
   `loadResults()`, and poll every 5 seconds while live is on. Add an on/off button next to the scan buttons.
6. **Options.** Live option chains come from the same kind of provider. `scanner/options.py` only needs
   `sources.fetch_expirations()` and `sources.fetch_chain()` to return the shapes their docstrings describe:
   swap the Yahoo calls inside those two functions for your provider's and the designer works unchanged.

**Keep in mind.** Stay inside your provider's rate limits and its rules on showing or redistributing data (most
licences are for your personal display only). Use read-only credentials. Recomputing every stock takes a moment,
so a refresh every one to five minutes is the sensible range; for tick-by-tick charts of one stock, stream that
symbol straight to the browser instead of republishing the whole market.

**Check it.** With the market open, the header's "Last scan" time moves on by itself, a stock's day change matches
your broker's screen, and `bash tests/selfcheck.sh` still passes.

## 12. Markets: the menu at the top, and adding your own

**What exists.** The **Markets** menu next to the title switches the whole app between markets. Four are built in:

| Market | Symbols | Prices from | Benchmarks (the first one is *the* benchmark) |
|---|---|---|---|
| US Stock Market | every US-listed stock (Nasdaq's public list) | Yahoo Finance | SPY, QQQ, DIA, IWM, plus the VIX |
| Crypto | the 150 most-traded coins quoted in USDT, re-read on each Full scan | Binance's public market-data API (no key) | BTCUSDT, ETHUSDT |
| Commodities | 28 futures: metals, energy, grains, softs, livestock | Yahoo Finance (`GC=F`, `CL=F`, …) | gold, crude oil, copper |
| Forex | 34 pairs: majors, crosses, emerging | Yahoo Finance (`EURUSD=X`, …) | US Dollar Index, EUR/USD, USD/JPY |

Picking a market saves the choice in `data/settings.json` and restarts the app on that market's own data. Each
market keeps its own price cache (`data/`, `data/crypto/`, `data/forex/`, …), its own notes (`vault/`,
`vault-crypto/`, …), its own portfolio and its own saved filters, so nothing mixes. A market you have never loaded
opens on demo data with a **Load the real market** button, exactly like the first run.

Outside US stocks the tabs are **Notes, Screens, Market, Calendar, Portfolio and Search**, each on that
market's data: ranks and stage analysis over its symbols; the Market tab's cards, breadth and group table; the Portfolio's exposure measured in units of its benchmark (no option positions); and Search
showing a price summary, because there is no company behind a coin, a future or a currency pair. Options, Insiders
and Credit only exist for US stocks. The Calendar shows the same US macro dates everywhere (they move every market).

Everything about a market is one entry in `MARKETS` in **`scanner/markets.py`**; the file's docstring lists every key.

### Add your own market (example: UK stocks, the FTSE)

1. Open `scanner/markets.py`. There is a ready-made entry called `"_ftse_example"`. Remove the leading underscore
   (`"ftse_example"`, or rename it `"ftse"`): entries starting with `_` are switched off. The key becomes the folder
   name for its data (`data/ftse/`) and notes (`vault-ftse/`), so use lower-case letters, digits and `_` only.
2. Edit the entry:
   ```python
   "ftse": {"name": "UK Stocks (FTSE)",          # the label in the menu
            "stocks": True,                       # company shares: turns on fundamentals and the full Search tab
            "tabs": BASIC_TABS,                   # which tabs to show (ALL_TABS adds Options, Insiders, Credit)
            "source": "Yahoo Finance", "unit": "units",
            "bench": [["^FTSE", "FTSE 100"], ["^FTMC", "FTSE 250"]],     # Market-tab cards; the first is the benchmark
            "vix": None,                          # a Yahoo volatility index symbol, or None
            "symbols": [("SHEL.L", "Shell", "Energy"), ("AZN.L", "AstraZeneca", "Health Care"), ...]},
   ```
   `symbols` is `(symbol, name, group)`: use the symbol exactly as Yahoo writes it (London `.L`, Frankfurt `.DE`,
   Paris `.PA`, India `.NS` / `.BO`, Tokyo `.T`, Hong Kong `.HK`, Sydney `.AX`, Toronto `.TO`). The group is what the
   Market tab's table and the Industry filter use. Put in as many as you like; breadth needs at least 20.
3. Restart the app. The market is in the menu; pick it, press **Load the real market**.

That is the whole job for any exchange Yahoo carries, and for any fixed list (an ETF watchlist, bond ETFs, ADRs).

### A list that is fetched instead of typed

Give the entry a `"universe"` function instead of (or as well as) `"symbols"`. It receives the rate limiter, the
settings and a log function, and returns rows `{"ticker", "name", "sector", "industry", "mcap", "price", "ipo"}`.
`crypto_universe()` in the same file is the model: one request to Binance, filtered by `pick_usdt()`. For an index's
members, read a CSV you keep in the folder or call your data vendor's "constituents" endpoint.

### A price source that is not Yahoo

Give the entry a `"history"` function: `history(symbol, limiter, start, period)` returns a daily DataFrame with
`Open, High, Low, Close, Volume` columns and a plain date index, or `None`. `start` is a date when the engine only
wants the missing days; otherwise `period` is `"2y"`, `"10y"` or `"max"`. `binance_history()` is the model
(`klines_to_df()` turns the exchange's rows into the DataFrame). Call `limiter.acquire()` before each request and
`limiter.throttled()` when the service says slow down. Another exchange (Coinbase, Kraken, OKX, Bybit), a broker or
a paid vendor all fit this one function. `ohlcv_frame()` in `scanner/sources.py` converts most providers' tables.

### Things to know

- **Symbols.** Outside the US market the app keeps dots in symbols (`SHEL.L`) and allows `=` and `^`. The pattern
  is `TICKER` in `app.py`; keep it strict, it is what stops arbitrary text reaching the data layer.
- **Calendar time.** A market's `"year"` key is the number of daily bars in a year: 252 by default (exchanges
  closed at weekends), **365 for Crypto**, which trades every day. Everything yearly follows it: the return windows
  (1W / 1M / 3M / 6M / 12M = year/52, /12, /4, /2, 1), 12-1 momentum, 52-week highs and lows, the backtests' look-back
  and their yearly return, volatility and Sharpe figures, and the Portfolio tab's betas. The stage analysis and the
  moving averages are named in days (50 / 150 / 200) and stay as they are.
- **Money.** Figures are in each instrument's own quote currency. The Portfolio tab adds values as they are, so
  USD/JPY (in yen) next to EUR/USD (in dollars) needs converting before the total means anything. Currency pairs
  report no volume on Yahoo, so the "$ volume" rank is empty for Forex.
- **Benchmark.** Backtests compare against the first benchmark, and "X above its 200-day SMA" holds that
  benchmark. Benchmarks that are also in the symbol list (Bitcoin, gold) appear in the screens; pure indexes do not.
- **Binance availability.** `api.binance.com` is tried first, then `api.binance.us`, because the first is not
  offered in every country. If neither answers where you are, point `BINANCE` at another exchange and adapt
  `crypto_universe()` and `binance_history()`.
- **Demo data** for a market uses its real symbols with made-up prices (`SCANNER_MOCK=1`).

**Check it.** `python3 -m scanner.markets` runs the offline self-check (it also verifies every entry is well formed).
Then pick the market, load it, and open one symbol: if the chart is right, the ranks, stage analysis, breadth and
backtests follow, because they are all computed from the same bars.

Trading rules, data licences and the legal status of digital assets differ by country. Adapting the tool is your
choice and your responsibility; nothing in it is investment advice.

## 13. OpenBB: prices, Credit and Insiders

**What exists.** [OpenBB](https://github.com/openbq-org/OpenBB) is a separate open-source package that reaches many
data providers through one Python interface. It is optional and **not bundled**: you install it yourself, on your
own computer, and it fetches data for you directly from each provider (see [section 0](#0-your-data-your-responsibility)).
With **Settings → Data source → OpenBB** the app uses it for three things:

| What | OpenBB provider | Key needed |
|---|---|---|
| Daily price history (scans, charts, backtests, Portfolio betas) for every market without its own `"history"` function: US stocks, commodities, forex, your own Yahoo-based markets. Crypto stays on Binance. | the one you type in Settings (`yfinance`, `nasdaq`, `fmp`, `polygon`, …) | depends on the provider |
| Credit tab gauges ([section 4](#4-credit-real-gauges-on-your-own-computer)) | `fred` | a free FRED API key (Settings → Data source) |
| Insiders tab ([section 3](#3-insiders-real-data-on-your-own-computer)) | `sec` | none |

The stock list, fundamentals, option chains, the Credit tab's ticker lookup and the Search tab still use Yahoo directly.

**How to run it:**

1. `python3 run.py` installs OpenBB for you on the first run, after the app's own packages (`requirements-openbb.txt`:
   `openbb` and `openbb-yfinance`; a large download, several minutes, once). If that fails the app still starts on
   Yahoo and tells you; to retry, delete `.venv/.obb_hash` and run it again. OpenBB needs Python 3.10 or newer.
   `openbb` brings the `fred`, `sec` and `nasdaq` providers among others; FMP, Polygon, Tiingo and the rest are
   separate extensions: add a line such as `openbb-fmp` to `requirements-openbb.txt`, or run
   `.venv/bin/pip install openbb-fmp` (Windows: `.venv\Scripts\pip`).
2. In **Settings → Data source** pick **OpenBB**, leave the provider as `yfinance` (the safe choice) and press
   **Save**. The app restarts itself to load OpenBB (up to a minute the first time) and the page carries on. If the
   provider is missing, the card says which package to install and prices stay on Yahoo.
3. For the Credit gauges only: paste your free FRED API key into the **FRED API key** box in the same card and press
   Save. It is stored in `data/settings.json` on your computer and handed to OpenBB when the app starts. Keys for
   other providers go in OpenBB's own file, `~/.openbb_platform/user_settings.json`
   (`{"credentials": {"fmp_api_key": "..."}}`).
4. Under **Settings → Tabs** tick **Insiders** and **Credit**. Press **Full scan** so the price cache is rebuilt
   from the new source. The header shows `OpenBB (yfinance)`.

To go back, pick **Yahoo Finance (built in)** and Save. To check OpenBB by itself:
`.venv/bin/python -c "from openbb import obb; print(obb.sec.insider_trading('AAPL', limit=5).to_df())"`.

**How it works.** OpenBB builds its command tree the first time it is imported, and that only works in a program's
main thread: so `run.py` imports it once after installing, and `app.py` loads the chosen source at start (which is why
Save restarts the app). `use_openbb()` in `scanner/sources.py` picks the price call once; `_openbb_history()` makes it
through the shared rate limiter and `ohlcv_frame()` turns the result into the app's DataFrame.
`scanner/obbdata.py` holds the FRED and insider calls. Both OpenBB layouts are handled: version 5 has one namespace
per provider (`obb.yfinance.equity.price.historical`, `obb.nasdaq.equity.historical`, `obb.fred.economy.fred_series`, `obb.sec.insider_trading`),
version 4 has one command with a `provider=` argument (`obb.equity.price.historical`, `obb.economy.fred_series`,
`obb.equity.ownership.insider_trading`).

**Certificates.** `app.py` points Python at the `certifi` certificate bundle at start, because a python.org install
on macOS has no root certificates of its own and every HTTPS request would otherwise fail with
`CERTIFICATE_VERIFY_FAILED`.

**Things to know.** Symbols are passed as the app has them (Yahoo style). Other providers write some differently
(`BRK.B`, no `^VIX`, no `GC=F`): those symbols come back empty, so the VIX card may disappear and non-US markets
generally need the `yfinance` provider. Prices use each provider's default adjustment (usually splits only), while
the built-in Yahoo path adjusts for dividends too, so run a **Full scan** after switching.

**To go further** (fundamentals, filings, news, crypto or currency endpoints through OpenBB): follow the same
pattern. Look up the command in OpenBB's documentation, call it inside `fetch_info()` (`scanner/sources.py`),
`scanner/research.py` or a market's `"history"` function, and map the fields.

### The OpenBB tab

With OpenBB as the data source, every market gets an **OpenBB** tab. It asks your OpenBB install which commands it
has (`scanner/obbx.py` walks them once per start, about half a minute in the background) and lets you run any of them:
pick a source and a command, fill in the fields OpenBB describes, press Run. Results show as a table, a chart of any
numeric column and a CSV download; a result with `strike`, `dte` and `implied_volatility` columns is also drawn as a
3D surface.

- The buttons under **Start here** are the `FEATURED` list at the top of `scanner/obbx.py`: `(title, command,
  parameters)`. Add your own there.
- Sources that need a key (BLS, EIA, FRED, Congress) are listed as locked until the key is in OpenBB's own
  `~/.openbb_platform/user_settings.json`. They are `NEEDS_KEY` in the same file.
- A source can refuse your network or change its address (Cboe's delayed quotes answer "403" from some connections).
  The tab shows the source's own error; there is nothing to fix on your side except trying another source.
- Your computer asks each source directly, under that source's terms and limits. DoomTerminal ships none of the data.

**Check it:** `python -m scanner.obbx` passes (it tests the listing and the table conversion on a stand-in, offline).

## 14. DoomBot: add a bot

**What exists.** **DoomBot** (the 🤖 button at the top right) runs rule-based bots on daily bars from the price caches of the other
markets (it downloads nothing itself). Tabs: **Backtest** (AI agents' hypotheses, then the pipeline DoomBT → backtest report → NautilusTrader, see below), **Screens** (what each bot would hold today),
**Live trader** (orders you approve, see below) and **Notes** (98 notes on the maths, seeded from
`docs/bot-notes/` into `vault-bot/`).

- `scanner/quant.py`: the formulas, each a small tested function.
- `scanner/bots.py`: the bots, the engine and the report. Its docstring explains the design.
- `static/bot.js`: the two tabs. Routes are `/api/bot/*` in `app.py`.

The structure follows the [Quant Math reference](https://openvibes.si/quant-math) by Khairallah AL-Awady at
OpenVibes; the numbers in the code comments are its entries.

**A bot is one function**: closes in, target weights out.

```python
def weights_mybot(close, p, year):
    """close: DataFrame of daily closes (dates x symbols). p: the parameters. year: bars per year.
    Return (weights, rows): weights is a DataFrame like close, each value the share of capital to hold
    (negative = short); rows is one dict per symbol for the Screens tab."""
    high = close.rolling(int(p["lookback"])).max()
    pos = (close >= high).astype(float)                       # long while at a new high
    w = _cap_gross(pos.div(pos.sum(axis=1).clip(lower=1), axis=0))
    rows = [{"sym": c, "ind": (close[c].iloc[-1] / high[c].iloc[-1] - 1) * 100, "ind_name": "vs high %", "vol": None,
             "signal": "Long" if pos[c].iloc[-1] else "Flat", "why": "long while at its highest close of the lookback"} for c in close]
    return w, rows
```

1. Add the function to `scanner/bots.py` and register it in `KINDS` with a name, a one-line description, its
   default `params` and the notes it builds on. Add a label for any new parameter to `PARAM_LABELS`, and its warm-up
   length to `_warmup()`.
2. Use only data up to each bar: rolling windows and `.shift()` are safe. The engine earns yesterday's weights on
   today's return, and the self-check (`python -m scanner.bots`) proves each bot gives the same past results when the
   history is cut short. A bot that fails that check is looking at the future.
3. Nothing else changes: the tabs and the report pick it up from `KINDS`.

**Things to know.** Bots only move when prices do: update a market's prices in that market. Fills are at the close
with a flat cost, which is optimistic. Sections 13 to 15 of the reference (order books, market making, option bots)
need live exchange feeds or option data the bots do not have, so they are notes only; NautilusTrader
is the open-source project to look at for real execution and market making. Bots and backtests never place an order;
only the Live trader does, and only batches you approve.

**Agent: let an AI agent do the research.** `scanner/lab.py` watches `data/bot/lab/inbox/` while the app runs. An agent
(Claude Cowork, Claude Code, anything that can write a file in this folder) reads [`docs/AGENT.md`](AGENT.md), writes
recipes there (signed with its `agent` name, and `builds_on` naming the recipes it grew from, so several agents can work together), and reads verdicts from `data/bot/lab/outbox/`. A recipe is data, never code: one rule, markets, and
the settings to sweep. Each goes through DoomBT on the history without its newest 15% of bars (`HOLD`). Those bars
are only used by a final test, which a recipe that passed can be sent for once; `SLOTS` (5) final tests run per
`WINDOW` (30 days) and share a 5% pass mark. `data/bot/lab/ledger.json` is the record of every try. To start: give
your agent the folder `data/bot/lab/` only (the app copies `AGENT.md` into it) and tell it "Read AGENT.md, then research
trading strategies with DoomBot." An agent with write access there could also edit the ledger: the lock protects an
honest agent from fooling itself, not against one that sets out to cheat.

**Live trader.** `scanner/live.py` holds everything that needs no exchange: `sheet()` (the order sheet), `check()`
(the guard rails; add your own there; `sheet()` also caps every position at `trade_pct`, 1 to 5% of the money, whatever the rule asks for), `propose()` / `decide()` (a batch waits for approval, and approval checks again),
`halt()`, `flatten()` and the paper book. Its files are in `data/live/` (git-ignored): `config.json`, `state.json`,
`batches/`, `log.jsonl`. `scanner/livenode.py` is the only code that can send an order: a NautilusTrader `TradingNode`
with the Hyperliquid adapter, started from the tab as its own process. Every few seconds it looks for a batch with the
status `approved` in its own mode, marks it `sent` before anything goes out (so a crash cannot send it twice), takes a
last look at each order (`vet()`: live price within 2% of the approved price, size within the limit) and submits market
orders; a flatten batch is sent reduce-only. Keys come from the environment (`HYPERLIQUID_TESTNET_PK`, `HYPERLIQUID_PK`,
and `HYPERLIQUID_ACCOUNT_ADDRESS` for an agent wallet) or, with a browser wallet, from `data/live/agent-<mode>.json`:
`live.wallet_new()` makes a trade-only key there (mode 0600), the page asks the wallet to sign Hyperliquid's
`ApproveAgent` message (`typed()` in `static/live.js`), `live.wallet_done()` posts the signature, and `start_node()`
hands the key to the live node's environment. The key is never sent to the page or written to the log. Real money is refused until `state.json`
records a filled test-network order. For another venue, copy `livenode.py` and swap the adapter; `live.coin()` maps this
app's symbols to the venue's. The live node's connection, order submission and fill handling have not been run against
Hyperliquid by the author: treat the first test-network session as the test.

**The universe, the stability checks and combining.** `universe()` in `scanner/bots.py` returns every symbol that was
ever among a market's `n` most traded, plus a true/false table `ok` saying when: it is re-picked on the first bar of
each month from the `RANK` bars of dollar volume before it. Every weights function takes `ok` as its fourth argument
and must not hold a symbol where it is false (`_elig()` does the check; the self-check proves it for each rule). A new
rule that ranks or selects symbols must apply it before ranking. `report()` adds the Sharpe of each third of the record
and of calm, normal and rough benchmark markets; `scorecard()` wants all of them above zero. `compare()` runs the rules
in `COMBINE` on the same bars; `weights_combo()` adds their books. "Download 10 years of history" now fetches three
times `n` symbols per market, so the older months have a wider field to pick from: press it again after updating.

**Outside series.** `scanner/series.py` keeps `data/bot/lab/series/<name>.csv` (lines `YYYY-MM-DD,number`).
`log_daily()` runs the feeds in `FEEDS` once a day from a background thread; each returns how many series it wrote and
fails on its own. To add a feed, write `feed_x(get=_get)` that calls `save(name, {date: value}, title, source)` and
register it in `FEEDS`; pass `lag=` (days the source takes to publish), so a rule never uses a number before it was out.
`layers()` there turns the newest numbers into at most 24 arrows and labels per layer for the globe; add a layer by
adding a block to it (`static/flows.js` draws whatever it returns). `weights_outside()` in `scanner/bots.py` reads a series one bar late and holds the universe long
or short on its z-score. `scanner/globe.py` starts God's Eye View (`npm run dev` in `gods-eye-view/`, port 8767) with
`GEV_EMBED_FRAME_ANCESTORS` set to this app's address, and `static/flows.js` moves it by posting `gev:view` messages.

**Stage 3, NautilusTrader.** `replay()` in `scanner/nautilus.py` takes the weights a rule produced and trades them
inside a NautilusTrader simulated exchange: one market order per position change, filled at the next bar's open, in
whole lots, with the cost charged on every fill, and no re-trade until a position is 20% off target (`band`). It
reports the ending money next to this app's own result on the same bars. Every symbol is a simple US-dollar stand-in
instrument; define real instruments there before trusting fills to the cent.

**Stage 1, DoomBT: is an optimised rule real, or fitted noise?** `scanner/doombt.py` puts a
rule through four steps, after the Monte Carlo permutation tests published by
[neurotrader888](https://github.com/neurotrader888/mcpt):

1. **In-sample excellence.** Sweeps one or two settings over the first part of the history and keeps the best by
   profit factor (what the up bars made divided by what the down bars lost, after costs).
2. **In-sample permutation test.** Shuffles that history (the daily moves in a random order, the same order for every
   symbol) and sweeps again, 200 times by default. The p-value is the share of shuffles on which the sweep did as
   well. Pass mark: 1%.
3. **Walk-forward test.** Re-picks the settings every 21 bars on past bars only and trades the next stretch.
4. **Walk-forward permutation test.** Shuffles only the unseen bars and walks forward again. Pass mark: 5%.

It works on every rule in `RANGES` at the top of the file (not pairs or the basket). To make your own bot sweepable,
add a line there: `"my_bot": [("lookback", 20, 250)]`. A run is combinations × shuffles × 2 backtests in a background
thread, capped at 40,000. Two years of cache is thin: use **Download 10 years of history** on the Backtest tab first.
The walk-forward bars are only unseen once, so the tab counts your runs per rule.

**Check it:** `python -m scanner.quant && python -m scanner.bots && python -m scanner.doombt`, then run your bot in the Backtest tab on demo data.

## 15. Television

[Television](https://github.com/telepath-computer/television) (MIT, by Telepath) is a display for AI agents. DoomTerminal
runs it inside the **Television** tab and feeds it pages.

**Set it up**

1. Install [Node.js](https://nodejs.org) 22.12 or newer (`node --version`).
2. Run `python3 run.py`. It installs the npm package `@telepath-computer/television` into this folder's `node_modules/`.
   Nothing is installed system-wide. To retry a failed install, delete `.venv/.tv_hash` and run it again.
3. Open the **Television** tab and press **Start Television** (or tick "Start it together with DoomTerminal" in
   Settings → Television). DoomTerminal runs the server as its own child process and stops it on quit. Its home, with the
   channels and the access token, is `data/television/`.
4. To watch it elsewhere, copy the connect link from Settings → Television into Television's Mac app or a browser.

If you installed Television yourself before (`npm install -g`, `tv serve --persist`), run `tv stop` first: two servers
cannot share the port, and the error lands in `data/television/doomterminal-server.log`.

**What DoomTerminal sends**

- **Answers** from the tab's chat box, as HTML pages in `data/television/artifacts/`. `visual_cards()` in `app.py` picks
  the symbols a question names (a ticker in capitals or after `$`, or the first word of a company's name) and
  `symbol_card()` in `scanner/television.py` draws them from the scan: price line, return bars, metric tiles,
  fundamentals and insider trades. Insider trades appear on the US market when OpenBB is the data source or an SEC
  identity is saved; on demo data they are example trades and the page says so.
- **Screens** snapshots, from the Send to Television button.
- **The live app**, by its local address (Mac app only).

**Change it**

- Add a tile or a chart: edit `symbol_card()`. `tiles()`, `svg_line()` and `svg_bars()` are the building blocks, and
  the page's colours are `PAGE_CSS` at the top of that section.
- Another channel name: `CHANNEL` at the top of `scanner/television.py`.
- Let your own agent write to it: `node_modules/.bin/tv --home data/television skills install <skills folder>`, then
  ask the agent to use the television skill. It sees the same DoomTerminal channel.
- Clear the channel: Settings → Television → Clear the DoomTerminal channel. Television forgets the artifacts; the files stay.

**Check it:** `python -m scanner.television` passes (it runs against a stand-in `tv` command, so it never touches a
Television you use).

