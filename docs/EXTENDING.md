# Extending DoomDerp Stock Screener

Recipes for making the app your own. Each one says **what exists**, **what to change**, and **how to check it**, with
exact file and function names, so a person or a coding assistant reading this folder can follow it without guessing.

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

Contents: [Screens](#1-screens-add-your-own-screen) · [Portfolio](#2-portfolio-connect-your-broker) ·
[Insiders](#3-insiders-replace-the-example-data) · [Credit](#4-credit-replace-the-example-gauges) ·
[Search](#5-search-deeper-financials) · [Notes](#6-notes-how-the-graph-connects) · [Telegram](#7-telegram) ·
[Themes](#8-a-different-theme) · [Backtests](#9-backtest-strategies) · [AI providers](#10-ai-providers) ·
[Live data](#11-live-data) · [Other markets](#12-other-markets-crypto-and-stocks-on-any-exchange)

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

## 3. Insiders: replace the example data

**What exists.** The tab is hidden by default and shows made-up trades from `demo()` in `scanner/insiders.py`.
The page only needs this payload from `GET /api/insiders` (see `app.py`):

```
corp:      [ticker, filed, traded, owner, title, "P" or "S", shares, price, value, shares_after, source]
congress:  [ticker, filed, traded, member, district, "P" or "S", amount_low, amount_high, owner, asset, doc_id]
```

Dates are `YYYY-MM-DD` strings; "P" is a purchase, "S" a sale; Congress amounts are the reported range.

**To make it real:**

1. Choose a source. In the US, company insiders and members of Congress must disclose their trades, and the
   disclosures are public. An open-source library such as [edgartools](https://github.com/dgunning/edgartools)
   returns insider transactions as tables; several data vendors offer the same by API. Read the source's terms of
   use and rate limits first, and identify yourself where it asks you to.
2. Write `load(days, ticker=None)` in `scanner/insiders.py` that returns the same dict as `demo()` (`corp`, `congress`,
   `names`, `info`, `meta`, `status`) without the `"demo": True` flag, and cache what you download under `data/`.
   Keep only open-market purchases and sales: grants, option exercises and tax withholding say little.
3. Call `load()` instead of `demo()` in the `/api/insiders` route, and remove the red "Example data" line
   (`insStatusText` in `static/app.js`) and the "(example data only)" wording in `static/index.html`.
4. Un-hide the tab by default: remove `"insiders"` from `tabs_off` in `DEFAULT_SETTINGS` (`scanner/engine.py`).

**Check it:** the stat row, "Cluster buys", "Biggest buyers" and the trades table all fill from your rows with no
change to the page.

## 4. Credit: replace the example gauges

**What exists.** Hidden by default. The **ticker lookup is real** (Yahoo annual statements → `ratios()` in
`scanner/credit.py`). The two **gauges are example figures** returned by `gauges()`. Each gauge is

```python
{"key": "credit", "name": "Corporate credit", "what": "Baa corporate yield minus 10-year Treasury", "unit": "pts",
 "value": 1.75, "asof": "2026-12-04", "pct": 22, "since": "1986", "label": "Fair to rich", "note": "…",
 "extra": [{"name": "High-yield spread", "value": 3.10, "pct": 12}]}
```

`pct` is where today's value sits in its own history (0–100); `label` is your wording for it.

**To make them real:**

1. Find a public source of daily credit spreads and real yields (central-bank and statistics-office data portals
   publish these as CSV; check their terms). Download each series into a pandas Series, cache it as CSV in `data/`,
   and refresh at most every few hours.
2. In `gauges()`, compute `value` (latest), `asof`, `pct = round((series < value).mean() * 100)` and `since`, and
   drop `"demo": True`. Return `"y10"` (the 10-year government yield) so the ticker lookup can show earnings yield
   next to it.
3. Remove the "Example data" paragraph above `#crGauges` in `static/index.html`, and remove `"credit"` from
   `tabs_off` in `DEFAULT_SETTINGS`.

**Check it:** `python -m scanner.credit` still passes; the gauge cards show your values and a bar at `pct`.

## 5. Search: deeper financials

Out of the box the Search tab shows what Yahoo carries: about five quarters and four years of income statements.
For 8 to 12 quarters as filed, plug in [edgartools](https://github.com/dgunning/edgartools) (MIT, free, no key;
it reads the public company-filings database and asks you to identify yourself with an e-mail address).

1. Add `edgartools` to `requirements.txt`, and an `edgar_identity` string to `DEFAULT_SETTINGS` in `scanner/engine.py`,
   saved from a text field in Settings through the `/api/settings` handler in `app.py`.
2. In `scanner/research.py` add `filed_financials(ticker, identity)`: `from edgar import Company, set_identity`;
   `set_identity(identity)`; read the annual and quarterly income statements from `Company(ticker).get_financials()`
   (check the edgartools documentation for current method names) and take revenue, diluted and basic EPS, net income,
   gross profit and operating income per period.
3. Build `series = {"rev": (quarterly, annual), "eps_d": …, "eps_b": …, "ni": …, "gp": …, "oi": …}`, each side a dict
   `{"YYYY-MM-DD" period end: number}`, exactly as `yahoo_statements()` does, and return
   `_assemble(series, derived, source="Company filings via edgartools")`. Fourth quarters are usually not filed on
   their own: derive them as the fiscal year minus the first three quarters and list those period ends in `derived`,
   so the table marks them with `≈`.
4. In `research()`, replace `fin = None` with a `try:` that calls `filed_financials(...)` when an identity is saved and
   keeps `None` on any error or when fewer than four quarters come back. The Yahoo fallback below already handles `None`.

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

**What exists.** `static/style.css` holds layout and a neutral default palette as CSS variables. `static/doomderp.css`
is loaded after it and only overrides colours, fonts and corner shapes. The Notes page has its own palette.

**To make a new theme:**

1. Copy `static/doomderp.css` to `static/mytheme.css` and change the variables at the top:
   `--page` (background), `--surface`, `--surface-2`, `--line`, `--ink` (text), `--ink-2`, `--muted`, `--accent`,
   `--good` / `--bad` / `--warn` (and their `-mark` / `-soft` variants), `--s1`…`--s7` (chart series).
   Everything on the page, including the SVG charts, reads these.
2. Point `static/index.html` at it: replace the `doomderp.css` `<link>`. Delete the link entirely to see the plain
   default palette (it follows the system light/dark setting).
3. Candle colours on the canvas chart come from `--good-mark` / `--bad-mark`; the moving-average colours are
   `MA_COL` in `static/app.js`; the daily-moves heat squares are the two `rgba(...)` colours in `dailyMoves()`.
4. Notes page: the `:root` variables at the top of `static/notes/notes.css` (`--bg`, `--text`, `--cyan` = accent,
   `--line`…) and the `UI` and `GROUP_COL` objects at the top of `static/notes/notes.js`.
5. A theme switcher, if you want one: add a `theme` setting (`DEFAULT_SETTINGS`, `/api/settings`), and in
   `Handler._static()` serve `index.html` with the chosen stylesheet name substituted.

**Check it:** reload; no restart needed for CSS.

## 9. Backtest strategies

In `scanner/backtest.py`, a strategy is a function `score(ctx, i)` returning one number per stock on rebalance day
`i` (higher = better, `NaN` = not eligible), registered in `STRATEGIES`. `ctx["c"]` is a days × stocks matrix of
closes. The engine holds the top N from each month-end, equal weight, with your cost. Read the caveats in the tab:
today's stock list means survivorship bias.

## 10. AI providers

`scanner/assistant.py`: a provider is a function `(key, model, base, system, msgs) -> text` registered in `PROVIDERS`.
Anything that speaks the OpenAI chat-completions format already works through the "OpenAI-compatible" provider and a
base URL. What the model sees is built in `build_prompt()`; the instructions are `SYSTEM`.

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

## 12. Other markets: crypto and stocks on any exchange

**The screener is not tied to US stocks.** It ships looking at US-listed shares because that is where its default
stock list comes from, but the engine only needs two things: a list of symbols and daily bars for each. Give it
those and the same Screens, Market, Backtest, Notes, Telegram and Portfolio tabs work for **crypto and other digital
assets, and for shares listed on any exchange in the world**, as long as you adapt the parts below to what you trade.

Yahoo Finance already carries most of it, under its own symbol style:

| Market | Example symbols on Yahoo |
|---|---|
| Crypto / digital assets | `BTC-USD`, `ETH-USD`, `SOL-USD`, `ETH-BTC` |
| London, Frankfurt, Paris | `SHEL.L`, `SAP.DE`, `MC.PA` |
| India (NSE / BSE) | `RELIANCE.NS`, `TCS.BO` |
| Tokyo, Hong Kong, Sydney, Toronto | `7203.T`, `0700.HK`, `BHP.AX`, `SHOP.TO` |
| Indexes, FX, futures | `^FTSE`, `^N225`, `EURUSD=X`, `GC=F` |

For anything Yahoo does not carry, or for exchange-grade crypto data, use the exchange's or a data vendor's API
instead (see [Live data](#11-live-data)); the steps are the same.

**What to change:**

1. **The symbol list.** `load_universe()` in `scanner/sources.py` returns a list of
   `{"ticker", "name", "sector", "industry", "mcap", "price", "ipo"}`. Replace its body with your own list: read a
   CSV you maintain, call an exchange's "list markets" endpoint, or hard-code a few dozen symbols to start. `sector`
   and `industry` are only used for grouping (for crypto, use categories such as "Layer 1", "DeFi", "Stablecoin").
2. **Symbol clean-up. Do not skip this.** Two helpers assume US tickers and rewrite dots to dashes (`BRK.B` → `BRK-B`):
   `to_yahoo()` in `scanner/sources.py` and `ticker()` with its `TICKER` pattern in `app.py`. For exchange suffixes
   (`.L`, `.NS`, `.T`) remove the `.replace(".", "-")` in both; for FX and futures also allow `=` in the `TICKER`
   pattern. Keep the pattern strict: it is what stops arbitrary text reaching the data layer.
3. **Benchmarks.** `BENCHMARKS` in `scanner/sources.py` is `["SPY", "QQQ", "IWM", "DIA"]`: the Market tab's index
   cards, and the scan refuses to finish without `SPY`. Swap in your market's indexes (`^FTSE`, `^NSEI`, or `BTC-USD`
   and `ETH-USD` for crypto), then update the same symbols where they are named: the "couldn't download SPY" check
   in `Engine._run()`, the card names and order in `renderMarket()` (`static/app.js`), the Telegram `b_market` block,
   and the benchmark in `scanner/backtest.py` (`prices.get("SPY")`).
4. **The fear gauge.** `VIX = "^VIX"` in `scanner/engine.py` is a US equity-volatility index. Point it at your
   market's equivalent, or set the Market tab's VIX card aside; its thresholds (20 / 30) live in `vix_summary()`.
5. **Portfolio beta.** Beta-weighted delta is measured against SPY: change the benchmark in `Host.portfolio()` /
   `portfolio.analyse()` and the `ETF_BETA` table to hedge against BTC, an index future or a local index.
6. **Calendar time.** Several figures assume about 252 trading days a year and gaps at weekends: the return windows
   in `compute_row()` (21 / 63 / 126 / 252 bars), the 150-day stage average, `stats()` in the backtester, and the
   volatility annualisation in `scanner/options.py` and `scanner/portfolio.py`. Crypto trades 365 days: either keep
   the windows as "bars" (simplest, and consistent) or scale them by 365/252. Stocks last traded more than 10 days
   ago are dropped in `_publish()` (`stale_cut`).
7. **Filters and money.** Minimum price and market cap in Settings, the `$` signs and "M / B" formats in
   `static/app.js`, and the dollar-volume filter are in the quote currency of whatever you load. Mixing currencies in
   one scan makes the dollar-volume rank meaningless: scan one currency at a time, or convert.
8. **Tabs that are US-only.** The Calendar's macro dates (`scanner/events.py`) are US releases; Yahoo's option
   chains cover US-listed underlyings; fundamentals do not exist for crypto (the drawer simply shows "no
   fundamentals"). Hide what does not apply in Settings → Tabs, or replace the data with your market's.

**Check it.** Start small: put ten symbols in `load_universe()`, press **Full scan**, and open one in the drawer.
If the chart is right, the ranks, stage analysis, breadth and backtests follow, because they are all computed from
the same bars.

Trading rules, data licences and the legal status of digital assets differ by country. Adapting the tool is your
choice and your responsibility; nothing in it is investment advice.
