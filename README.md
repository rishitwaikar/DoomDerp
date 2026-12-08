# DoomTerminal

*Support DoomTerminal:* donations in ETH or any ERC-20 token to `0xdBE933EB25EC9708f08e3B5c0a92B5F4b1e7671f`

**An open-source market terminal that runs on your own computer.** Six markets, DoomBot (an AI agent proposes
strategies and each one is tested against shuffled histories), an honest backtest scorecard, an options designer, a 3D volatility surface, value analysis, a notes graph with an AI assistant,
about 1,100 data commands from some twenty public sources through OpenBB, and a built-in
[Television](https://github.com/telepath-computer/television) where answers arrive as pages with charts. It opens in your
browser, uses free data, and needs no account and no API key.

It only listens on `127.0.0.1`. Nothing in it can place a trade.

![Screens: every stock ranked, with the chart, daily moves and fundamentals of the one you click](docs/screens.png)

| Volatility surface | DoomBot backtest scorecard | Notes graph |
|---|---|---|
| ![Volatility](docs/volatility.png) | ![DoomBot backtest](docs/bot-backtest.png) | ![Notes](docs/notes.png) |
| **Value analysis** | **Options designer** | **OpenBB data** |
| ![Value](docs/value.png) | ![Options](docs/options.png) | ![OpenBB](docs/openbb.png) |
| **Market breadth** | **Commodities** | **Portfolio hedging** |
| ![Market](docs/market.png) | ![Commodities](docs/commodities.png) | ![Portfolio](docs/portfolio.png) |

*These screenshots show the built-in demo data (`SCANNER_MOCK=1`): made-up companies and prices. The Television one below is a real scan.*

## New: Television, answers as pages with charts

![Television inside DoomTerminal: a question answered as a page with the scanner's price chart, returns, fundamentals and insider trades](docs/television.png)

The whole page from that screenshot, as DoomTerminal wrote it to Television. First the cards drawn from the scan:

![The scanner's cards for NVDA: metrics, price line, returns, fundamentals and insider trades](docs/television-answer-1.png)

Then the written answer with its sources:

![The written answer: what happened, three threads, what to watch, sources](docs/television-answer-2.png)

The **Television** tab puts [Television](https://github.com/telepath-computer/television) inside DoomTerminal. Television is
a separate open-source program by Telepath: a visual space where an AI agent places documents, tables and pages for you.

- **Ask, and the answer becomes a page.** The chat box under it uses DoomTerminal's assistant (your AI provider and key, with
  the Notes, Scanner and Internet switches). Each answer is saved to Television as a page, and DoomTerminal adds charts from
  its own scan for every symbol you name: the price line, returns over five periods, rank and stage, fundamentals, and
  insiders' buying against selling. Name no symbol and you get the market's leaders instead. Nothing is drawn that the
  scan does not have.
- **Send to Television** (Screens) puts the rows on screen there as a table your agent can read and build on.
- **Your own agent can use it too.** Claude Code, Codex and others drive Television directly once its skill is installed:
  `node_modules/.bin/tv --home data/television skills install <your agent's skills folder>`.
- **Self-contained.** With Node.js 22.12 or newer, `python3 run.py` installs Television into this folder's `node_modules/`.
  Start it from the tab or **Settings → Television**; it stops when DoomTerminal quits, and its channels and access token live
  in `data/television/`. Nothing is installed system-wide or as a background service.
- **Mac app or a browser:** paste the connect link from Settings → Television. It contains the access token, so keep it
  to yourself. "Put DoomTerminal on Television (live)" needs the Mac app; a browser cannot show one web page inside another there.

Television sends anonymous usage statistics to its makers by default;
`node_modules/.bin/tv --home data/television telemetry disable` turns that off. [Setting it up](docs/SETUP.md#15-television) has the details.

## Start it

You need Python 3.9 or newer (`python3 --version`); 3.12 or newer gets you every optional part.

```bash
git clone https://github.com/rishitwaikar/DoomTerminal.git && cd DoomTerminal
python3 run.py
```

`run.py` is a short, standard-library-only launcher. The first time, it creates a private environment (`.venv`),
installs `yfinance`, `pandas`, `numpy` and `requests`, and then tries four optional packages. Each is a large download,
tried once, and the app starts without any that fail:

| Optional package | What it adds | Needs Python |
|---|---|---|
| [OpenBB](https://github.com/openbq-org/OpenBB) | the OpenBB tab, real Insiders and Credit data, another route for prices | 3.10 |
| [edgartools](https://github.com/dgunning/edgartools) | financials, value ratios and insider trades from SEC filings | 3.11 |
| [NautilusTrader](https://github.com/nautechsystems/nautilus_trader) | stage 3 of DoomBot's backtest pipeline | 3.12 |
| [Television](https://github.com/telepath-computer/television) | the Television tab (an npm package, into `node_modules/`) | Node.js 22.12, not Python |

Then it starts the app and opens **http://127.0.0.1:8765**.

**The first time, you see demo data**: a few hundred made-up companies with made-up prices, so every tab works
within seconds and you can click around. A bar at the top says so. Press **Load the real market** there when you are
ready: the app switches to Yahoo Finance and downloads about 2 years of daily prices for every US stock (15 to 30
minutes at the default speed, once: every request is rate-limited on purpose). After that, **Update prices** only
fetches the missing days. In a hurry, or just testing? **Quick test** (and the **Quick scan** button in the
header) downloads only the 200 largest companies, which takes a minute or two.

- Something not loading? `python3 run.py --check` tests the stock list, prices and option chains in about 5 requests.
- Quit with Ctrl+C. Another port: `PORT=9000 python3 run.py`.
- Back to the demo at any time: `SCANNER_MOCK=1 python3 run.py` (Windows: `set SCANNER_MOCK=1` first). Demo files live in
  `data/demo/` and never mix with real data.
- Switching market or data source restarts the app. With OpenBB on, that takes up to a minute; the page waits and reloads itself.

## Markets

The menu next to the title switches the whole app. Each market has its own symbols, price cache, notes, portfolio and
benchmarks, and opens on demo data until you press **Load the real market**.

| Market | What is scanned | Prices |
|---|---|---|
| US Stock Market | every US-listed stock | Yahoo Finance |
| UK Stock Market (FTSE) | about 80 large London-listed companies | Yahoo Finance |
| Indian Stock Market (NSE) | about 70 large NSE-listed companies | Yahoo Finance |
| Crypto | the 150 most-traded USDT pairs | Binance public API |
| Commodities | 28 futures (metals, energy, grains, softs, livestock) | Yahoo Finance |
| Forex | 34 currency pairs | Yahoo Finance |

Adding your own (another exchange, a watchlist, another crypto venue) is one entry in `scanner/markets.py`:
[the guide](docs/SETUP.md#12-markets-the-menu-at-the-top-and-adding-your-own) walks through it.

## DoomBot

![DoomBot's Backtest tab: the agents' board and the pipeline settings](docs/agent.png)

The 🤖 button at the top right opens DoomBot (press it again to go back to your market). It runs rule-based strategies
on the daily prices of the markets you tick. **All backtesting lives here**, so every strategy from every market faces
the same tests. No order is ever sent on its own: the only place orders leave from is the Live trader tab, one batch at a
time, after you press Approve.

DoomBot has four tabs besides Notes and Television. **Backtest** is where strategies are judged; **Screens** shows what a
rule would hold today and why; **Live trader** and **Flows** are described below.

**The universe is chosen as of each date.** Every rule trades the most-traded symbols of a market as they stood then:
the list is re-picked on the first bar of each month from the dollar volume before it, so today's winners are never
handed to the past. One gap remains and is said on every report: a company that left the market before your price
cache began is not in the cache at all (that needs a paid point-in-time database).

**Rules can be combined.** "Compare the rules" on the Backtest tab shows how alike the rules' daily results are and
what a mix at equal risk would have done; the rule "Several rules combined" then tests and trades any mix. The health
check also asks whether a rule made money in the early, middle and late third of its record, and in calm, normal and
rough markets alike.

![Compare the rules: how alike their daily results are, and what a mix would have done](docs/compare.png)

**Agents.** The top of the Backtest tab is a live board of hypotheses from AI agents. Give Claude Cowork,
Claude Code or any agent that can write files access to the folder `data/bot/lab/` (that folder only) and tell it to read
`AGENT.md` there (a copy of [`docs/AGENT.md`](docs/AGENT.md)). Several can work at
once: each signs its recipes, reads what the others found and builds on it. A recipe is a small file (an idea, one rule,
markets, the settings to sweep) dropped into an inbox; DoomBot tests it and writes the verdict to an outbox. No agent
runs code here or needs a key. The newest 15% of the price history is locked: nothing is reported on it until a recipe
that passed is sent for its one final test, and only five final tests run per 30 days, so agents that keep trying
cannot fit the test data.

**Flows and outside series.** The Flows tab keeps one number a day from the world beyond prices, each in a small
file under `data/bot/lab/series/`: ships and tankers through 28 chokepoints (IMF PortWatch, back to 2019), aircraft in
the air (OpenSky), strong earthquakes (USGS), who abroad holds US Treasuries (US Treasury), every country's official gold (IMF), what
speculators hold in futures on gold, oil, currencies and bonds (CFTC), the share of the world's news that matches
searches of yours (GDELT, with the newest headlines a click away), the moon, and any `name.csv` you or an agent put there. The app logs them once a day; no key is needed. The rule "Follow an
outside series" turns any of them into a signal, and DoomBT says whether its link to prices is more than chance. Most
are not: the more series you try, the likelier a lucky one. The same tab can show
[God's Eye View](https://github.com/bilawalsidhu/gods-eye-view) by Bilawal Sidhu (open source, MIT) as a live 3D globe
of aircraft, ships and earthquakes, and DoomTerminal draws its own layers on it as arrows and labels: who bought and
sold Treasuries, which central banks added gold, where speculators moved their futures bets, and which chokepoints
are running below normal. Clone it into this folder and the tab starts and frames it (steps on the tab; it
needs Node.js 24.14 or newer and is never bundled here).

![God's Eye View inside the Flows tab: three months of Treasury buying and selling drawn as arrows into and out of Washington](docs/globe.png)

![Flows: who bought and sold US Treasuries, and the series furthest from their own recent past](docs/flows.png)

**The pipeline.** Press **Run pipeline** (or click any agent's hypothesis) and three engines look at the strategy in turn:

1. **DoomBT: is it real?** Sweeps the settings on the early history, repeats the sweep on shuffled histories, walks
   forward on bars the sweep never saw, and repeats that on shuffled bars. It draws the fan of shuffled runs against the
   real one and gives a p-value for each test.
2. **Backtest report: what would holding it be like?** The best settings on the whole history, after costs: return,
   worst fall, t-statistics, an honest range for the Sharpe ratio, alpha against the benchmark, and a nine-point health check.
3. **NautilusTrader: does it survive real orders?** The same positions traded order by order in
   [NautilusTrader](https://github.com/nautechsystems/nautilus_trader): filled at the next bar's open, in whole lots, with
   a fee on every fill. The difference from stage 2 is what real order handling costs the rule.

**Live trader.** The third tab turns a strategy into orders you approve. It shows the order sheet (where the strategy
wants each position, where it is, and the order between), checks every batch against your guard rails (money to trade
with, 1 to 5% of it at most in any one trade, most orders a day, a daily loss stop, a limit on how old the prices may be), and then waits: a batch
does nothing until you press Approve, and expires after 15 minutes. There is a halt and a flatten-everything button, and
every action is logged.

- **Paper** mode fills approved batches on pretend money at the latest cached close: a forward record of the strategy.
- **Hyperliquid test network** and **real money** go through a NautilusTrader live node in a process of its own, for
  crypto perpetuals. Connect a browser wallet (MetaMask, Rabby) and sign one message: the app makes a trade-only agent
  key on your computer (git-ignored, never shown or logged) and Hyperliquid accepts it for your account. It can place
  and cancel orders and cannot withdraw; your wallet's own key never leaves the wallet. Or set an agent wallet's key
  as an environment variable, and nothing is stored at all. Real money stays locked until an order has filled on
  the test network from your computer.
- A hypothesis from the agents that passes its final test appears here with a **Trade this** button; a rule chosen by
  hand is marked as not proven.

Real money can be lost, including all of it. A strategy that passed every test can still lose, perpetuals can be
liquidated, and this software comes with no warranty. The Hyperliquid path has been checked up to building the live node;
**no order has ever been sent by the author of this code**, so run it on the test network first and compare the result
with the order sheet. See [the guide](docs/SETUP.md#14-doombot-add-a-bot).

![Live trader: a batch of orders waiting for approval, above the order sheet](docs/live.png)

**Eight rules** to build from: z-score mean reversion, pairs trading, moving-average crossover, time-series momentum,
cross-sectional momentum, stocks near one-year highs, the benchmark above its 200-bar average, and buy-and-hold of a
basket you list. **Notes** opens with 98 notes on the maths behind all of it.

![DoomBT: the real optimised run in red against the same sweep on shuffled histories](docs/doombt.png)

![Stage 3: the same positions traded order by order in NautilusTrader, next to the simple engine's result](docs/nautilus.png)

## Tabs

The US stock market has every tab. Other markets show the ones their data supports.

| Tab | What it does | Markets | Data |
|---|---|---|---|
| **Television** | Television's own interface with a chat box: answers become pages with charts from the scan. Needs Node.js; hide it in Settings → Tabs. | all | the scan, your AI provider |
| **Notes** | Your Markdown notes as a 3D graph. Search, add notes, keep a watchlist, and ask an AI model about your notes, the scan or the web, with your own API key. | all | local files |
| **Screens** | **Ranks**: every symbol ranked 1–99 on returns over 1, 3, 6, 12 months, 12-1 momentum and dollar volume. **Stage Analysis**: the four-stage cycle on daily bars. Click a row for its chart, daily moves and fundamentals. | all markets | Yahoo, Binance |
| **Market** | The benchmarks against their moving averages, the volatility index, breadth, and groups. | all markets | Yahoo, Binance |
| **Calendar** | CPI, jobs, FOMC, holidays, and earnings of your top stocks. | all markets | schedules in `scanner/events.py`, Yahoo |
| **Value** | A list of stocks against six plain cheapness and safety checks, with a sample portfolio (an example, not a recommendation). **Backtest on DoomBot** tests the list as an equal-money basket. | US, UK, India | Yahoo; SEC filings on US |
| **Options** | Position designer: pick a strategy, edit the legs, see the payoff, break-evens, chance of profit and Greeks. | US | Yahoo option chains |
| **Volatility** | A map of the most-traded stocks coloured by how much each has moved lately, by sector. On the US market, also one stock's implied-volatility surface in 3D with its term structure and skew. | US, UK, India | the scan's prices; Yahoo option chains |
| **Portfolio** | Type in your positions; get the beta-weighted delta and ways to hedge it. | all markets | Yahoo |
| **OpenBB** | Lists and runs every command of the OpenBB packages on your computer. Without any key: the SEC, the CFTC, the US Treasury, Federal Reserve banks, the ECB, the IMF, the OECD, FINRA, Deribit, TMX, Fama-French, USDA and JODI. Results are a table, a chart and a CSV; option surfaces are drawn in 3D. | all markets, with OpenBB as the data source | OpenBB |
| **Insiders** *(hidden by default)* | Company insiders' open-market purchases and sales. Example trades until the data source is OpenBB or an SEC identity is saved in Settings. | US | example data, or SEC filings through OpenBB or edgartools |
| **Credit** *(hidden by default)* | One company's textbook credit ratios, plus market gauges. Example figures until the data source is OpenBB with your own free FRED key. | US | Yahoo, or FRED through OpenBB |
| **Search** | One ticker: financials, estimates, headlines, short interest, holders, analyst changes. With an SEC identity saved in Settings, financials come from company filings (8 to 12 quarters). | all markets | Yahoo; SEC filings on US |

Tabs can be shown or hidden in **Settings → Tabs**.

## Good to know about the data

- Yahoo Finance is reached through [yfinance](https://github.com/ranaroussi/yfinance), an unofficial library. It is meant
  for personal use, it can break when Yahoo changes something (update it with `.venv/bin/pip install -U yfinance`), and you are
  responsible for following Yahoo's terms. Option quotes are delayed about 15 minutes.
- There is no live feed: real-time prices only come from a brokerage or market-data API with your own key.
  [The guide](docs/SETUP.md#11-live-data) shows where to plug one in.
- All Yahoo requests share one limiter: a steady rate with jitter, an hourly cap, and automatic cool-downs when Yahoo
  answers "Too Many Requests". Three speeds in Settings.
- The stock list comes from Nasdaq's public screener (Yahoo's screener as fallback).
- Crypto uses Binance's public market-data endpoints (`api.binance.com`, then `api.binance.us`); no key, but it is not offered in every country.
- Optional: **Settings → Data source** can route daily prices through [OpenBB](https://github.com/openbq-org/OpenBB) and any provider it supports, and makes the Credit gauges (FRED, with your own free key) and the Insiders tab (company filings) real. `run.py` installs it for you; nothing uses it until you switch it on: see [the guide](docs/SETUP.md#13-openbb-prices-credit-and-insiders).
- Two themes in **Settings → Theme**: EvilCharts (the default: black, green and red) and Doomterminal (amber on black). The screenshots above show EvilCharts.
- **No data is shipped with this project.** Every source is contacted from your own computer, under that source's terms, and what you download stays in `data/`. See [Your data, your responsibility](docs/SETUP.md#0-your-data-your-responsibility).
- Everything downloaded is cached in `data/`, which is git-ignored. Delete the folder to start fresh.
- Already have daily prices? (Only ever use a file you made yourself: a pickle file can run code when it is opened.) Save them as `data/prices.pkl.import` (a pickled `{ticker: DataFrame}` with Open, High, Low, Close, Volume columns and a date index). The next start uses it and computes every tab from it without the full download.

## Optional: an AI assistant in the Notes tab

Settings → AI assistant: pick a provider, paste your own API key and type the model name.

| Provider | Covers |
|---|---|
| Anthropic | Claude |
| OpenAI-compatible | OpenAI, and with a base URL: OpenRouter, Groq, xAI, Mistral, a local Ollama (no key needed) and others |
| Google | Gemini |

In the Notes tab, type a question and press **Ask AI**. The app picks the best-matching notes with a plain keyword
ranking, sends them with your question to that provider only, and shows the answer with the notes it used. The key
stays in `data/settings.json` and usage is billed to your account with the provider. Add a provider in
`scanner/assistant.py` (one function, registered in `PROVIDERS`).

Three switches next to the question box decide what the model may use, each on its own: **Notes** (your best-matching
notes are sent with the question), **Scanner** (figures from the last scan: the market summary, the strongest symbols
and any symbol you name) and **Internet** (the provider's own web search; works with Anthropic, OpenAI itself and
Gemini, and the provider may bill searches separately). With all three off it is a plain chat.

## Optional: Telegram messages you build yourself

Settings → Telegram: create a bot with **@BotFather**, paste its token, send the pairing code to the bot. Then assemble:

- **Scheduled messages**: a time, the days, and the blocks to include (market summary, strongest stocks, movers,
  new Stage 2 advances, your watchlist, your portfolio's hedge, the calendar), plus any text of your own.
- **Commands**: `/anything` answered with the blocks you tick.

Three example schedules and five example commands are there to edit or delete. **Preview** shows what a message would
say right now. Only the paired chat is ever answered. The app must be running for messages to go out.

To add a block, write one function in `scanner/telegram.py` and register it in `BLOCKS`:

```python
def b_gaps(host):
    rows = [r for r in host.engine.rows() if (r.get("chg") or 0) >= 8]
    return "*Up 8% or more today*\n" + "\n".join(r["t"] for r in rows[:15])

BLOCKS["gaps"] = ("Stocks up 8% or more today", b_gaps)
```

It shows up in Settings by itself.

## Set it up and make it yours

**The quickest way to tailor it: point an AI coding assistant at this folder.** Open the folder, wherever you
installed it, in an assistant that can read and edit files and run commands (Claude Code, Cursor, Copilot, Codex or
similar), tell it to read `README.md` and `docs/SETUP.md`, and say what you want changed. The code and the guide are
written to be followed that way.


**[docs/SETUP.md](docs/SETUP.md)** has step-by-step instructions, written for people and for coding assistants:
turn on real Credit data (FRED) and Insiders data (company filings) on your own computer through OpenBB, add your own
market or screen, connect a broker to the Portfolio tab, get deeper financials in Search, understand how notes
connect in the graph, build Telegram blocks, make a new theme, add backtests and AI providers, and connect live
prices from a broker or data service.

**Not only US stocks.** The Markets menu already covers crypto, commodities and forex, and
[Markets](docs/SETUP.md#12-markets-the-menu-at-the-top-and-adding-your-own) shows how to add any other exchange.

## Layout

```
run.py                 launcher (creates .venv, installs requirements, starts app.py)
app.py                 local web server and every /api route
scanner/
  markets.py           the Markets menu: US, UK and Indian stocks, crypto (Binance), commodities, forex; add your own here
  sources.py           Nasdaq stock list, Yahoo prices / fundamentals / option chains, optional OpenBB prices, mock data
  engine.py            the scan: download, cache, metrics, settings
  metrics.py           one row of figures per stock, percentile ranks, index and VIX summaries
  stage.py             stage analysis on daily bars (thresholds at the top of the file)
  breadth.py           share of stocks above their moving averages
  quant.py             DoomBot's maths: returns, volatility, significance, regression, risk, backtest honesty
  bots.py              DoomBot: eight rule-based bots, and their backtest engine
  lab.py               DoomBot's agents board: recipes from an AI agent, the locked bars and the final tests
  series.py            Flows: the outside series, their daily log and the four feeds
  globe.py             Flows: starts and stops God's Eye View from its own folder
  live.py              DoomBot's Live trader: the order sheet, the guard rails, the approval queue, the paper book
  livenode.py          the NautilusTrader live node that sends approved batches to Hyperliquid (optional, a process of its own)
  doombt.py            DoomBT: sweep, permutation tests and walk-forward on top of the bots' engine
  nautilus.py          a rule's positions traded order by order in NautilusTrader (optional)
  value.py             the Value tab: six checks and the sample portfolios
  filings.py           financials and value ratios from SEC filings through edgartools (optional)
  options.py           Yahoo chain -> implied volatility, deltas, the designer's data
  portfolio.py         beta-weighted delta and hedge ideas
  credit.py            company credit ratios (Yahoo), the gauges (example, or built from FRED series)
  obbdata.py           Credit and Insiders through OpenBB (optional)
  obbx.py              the OpenBB tab: lists and runs every installed OpenBB command (optional)
  research.py          the Search tab
  insiders.py          example insider trades, and the mapper for real ones
  events.py            the calendar's official dates (update yearly)
  vault.py             the notes folder as a graph, keyword search
  assistant.py         the AI providers (Anthropic, OpenAI-compatible, Gemini)
  telegram.py          the bot, blocks, schedules
  television.py        sends a screen or the live app to Television through its tv command (optional)
static/                the dashboard: plain HTML, CSS and JavaScript, no build step (two themes, fonts/)
docs/SETUP.md          connecting data sources yourself, and every extension recipe
docs/bot-notes/        DoomBot's starter notes (copied into vault-bot/ on first use)
vault/                 your notes (git-ignored except the two starter notes)
tests/selfcheck.sh     offline self-checks of the maths
```

Run the checks with `bash tests/selfcheck.sh` (no network needed).

## Limits

- This is a screening and learning tool, **not investment advice**. Check the chart, the filings and real quotes before you act.
- Backtests use today's stock list, so delisted companies are missing and results are flattered.
- Stage analysis thresholds are simple approximations of something chartists judge by eye.
- Option Greeks in the Portfolio tab are Black-Scholes estimates from realised volatility.
- The calendar's macro dates are typed in from the agencies' schedules and need updating when those change.

## Forking and contributing

Forks are welcome: that is the point of the license. Fork it on GitHub, change what you like, and if you publish
your version (for stocks or any other market):

1. keep `LICENSE` and `NOTICE` in the repository,
2. say in your README that it is based on this project, and
3. note which parts you changed.

Fixes and new recipes for [docs/SETUP.md](docs/SETUP.md) are welcome as pull requests. Please run
`bash tests/selfcheck.sh` first, and never commit anything from `data/` (it is git-ignored for a reason: it holds
your keys and tokens).

## Acknowledgements

**DoomTerminal would not have been possible without:**

- **[OpenVibes](https://openvibes.si) and Khairallah AL-Awady ([@eng_khairallah1](https://x.com/eng_khairallah1))**, whose [Quant Math reference](https://openvibes.si/quant-math) is the
  backbone of DoomBot: which formulas a trading bot needs, in what order, and when it uses each one. The 70 quant
  notes, `scanner/quant.py` and `scanner/bots.py` follow its structure and numbering; the wording and code were written
  for this project, and every note links back to the entry it follows. Read the original for the derivations.
- **[OpenBB](https://github.com/openbq-org/OpenBB)**, the open data platform behind the optional data source, the real Credit gauges and the Insiders tab.
- **[EvilCharts](https://github.com/legions-developer/evilcharts)**, whose look the default theme is modelled on.
- **The authors of the papers** these methods come from, among them Kelly, Thorp, Engle, the RiskMetrics group, Rockafellar and
  Uryasev, Gatev, Goetzmann and Rouwenhorst, Moskowitz, Ooi and Pedersen, Avellaneda and Stoikov, Cont, Kukanov and Stoikov,
  Bouchaud, Lo, and Bailey and López de Prado. DoomBot's "Further reading" note lists them.

This project also stands on:

- [yfinance](https://github.com/ranaroussi/yfinance) (Apache 2.0) for access to Yahoo Finance data.
- [pandas](https://pandas.pydata.org/), [NumPy](https://numpy.org/) and [Requests](https://requests.readthedocs.io/).
- [three.js](https://threejs.org/) and [3d-force-graph](https://github.com/vasturiano/3d-force-graph) (MIT) for the Notes graph;
  their licences are in [`static/notes/vendor/LICENSES.txt`](static/notes/vendor/LICENSES.txt).
- [edgartools](https://github.com/dgunning/edgartools) (MIT) by Dwight Gunning, which reads company filings from the SEC's EDGAR system for the Search tab's deeper financials, the Value tab's ratios and, without OpenBB, the Insiders tab. It is optional: `run.py` installs it from PyPI on your computer, no copy is in this repository, and it only runs once you save your own SEC identity in Settings.
- [NautilusTrader](https://github.com/nautechsystems/nautilus_trader) (LGPL-3.0) by Nautech Systems, behind stage 3 of DoomBot → Backtest. Optional and installed by `run.py` the same way; DoomTerminal calls it and includes none of its code.
- [mcpt](https://github.com/neurotrader888/mcpt) (MIT) by neurotrader888: the Monte Carlo permutation tests that DoomBT, stage 1 of DoomBot → Backtest, follows. The method only; none of its code is included.
- [God's Eye View](https://github.com/bilawalsidhu/gods-eye-view) (MIT) by Bilawal Sidhu and Halfpixel: the live 3D globe on DoomBot → Flows. DoomTerminal starts it from its own folder, frames its embed mode and draws the money layers on it through its view messages. None of its code is included; you clone it yourself.
- The feeds behind the Flows series: [IMF PortWatch](https://portwatch.imf.org), the [OpenSky Network](https://opensky-network.org), the [USGS](https://earthquake.usgs.gov), the US Treasury's TIC data, the IMF's reserves data, the [CFTC](https://publicreporting.cftc.gov) and the [GDELT Project](https://www.gdeltproject.org). Read on your own computer under each one's terms; none of their data ships here.
- The [Quant Guild Library](https://github.com/romanmichaelpaolucci/Quant-Guild-Library) by Roman Paolucci: its lectures prompted the point-in-time universe, the stability checks and the combined rule. Ideas only; none of its text or code is included.
- [Television](https://github.com/telepath-computer/television) (MIT) by Telepath, the agent-facing display that DoomTerminal can send its screens to. Optional, not bundled: `run.py` installs it from npm into this folder when Node.js is present.
- Nasdaq's public stock screener for the list of US stocks.
- OpenBB (above), which can be chosen as the price source. It is optional: `run.py` installs it from PyPI on your computer, no copy is in this repository, and its licence is in its own repository.
- Binance's public market-data API for crypto prices.
- EvilCharts (above) is MIT-licensed; no code from it is included.
- [Geist](https://github.com/vercel/geist-font) by Vercel (SIL Open Font License 1.1), the default theme's typeface; the fonts and their licence are in [`static/fonts/`](static/fonts/OFL.txt).
- FRED (Federal Reserve Bank of St. Louis) and the SEC's EDGAR system, which OpenBB can reach for the Credit and Insiders tabs. This product can use the FRED API but is not endorsed or certified by the Federal Reserve Bank of St. Louis.
- Stan Weinstein, whose four-stage model of a stock's cycle the Stage Analysis screen approximates.

**Not affiliated.** This project is not affiliated with, endorsed by or sponsored by Yahoo, Nasdaq, Binance, OpenBB, Telegram, Anthropic,
OpenAI, Google or any other company named here. All trademarks belong to their owners. Market data belongs to its
providers: it is fetched to your own computer for your personal use, and you are responsible for following each
provider's terms of service. Nothing here is investment advice.

## Contributors

- [Claude](https://claude.com) (Anthropic), pair programmer
## License and attribution

Apache License 2.0, see [LICENSE](LICENSE).

You may use, change and redistribute this, including commercially and for other markets or asset classes (crypto,
futures, FX, other countries). If you do, the license requires you to **keep the [NOTICE](NOTICE) file**, which credits
the original project, keep the copyright notices, and say which files you changed. A visible credit such as
"based on DoomTerminal" with a link to this repository in your README or about page is appreciated.

