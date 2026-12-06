# DoomDerp Stock Screener

A local dashboard for stocks or digital assets that runs on your own computer, in your browser, on free data.
No account, no API key, no cloud: prices, fundamentals and option chains come from Yahoo Finance.

It only listens on `127.0.0.1`. Nothing in it can place a trade.

![Screens: ranks, the stock panel with daily moves and fundamentals](docs/screens.png)

| Market | Options | Notes |
|---|---|---|
| ![Market](docs/market.png) | ![Options](docs/options.png) | ![Notes](docs/notes.png) |

*Screenshots show the built-in demo data (`SCANNER_MOCK=1`).*

## Start it

You need Python 3.9 or newer (`python3 --version`).

```bash
git clone https://github.com/rishitwaikar/DoomDerp.git && cd DoomDerp
python3 run.py
```

`run.py` is a short, standard-library-only launcher: the first time it creates a private environment (`.venv`) and
installs `yfinance`, `pandas`, `numpy` and `requests`, then it starts the app and opens **http://127.0.0.1:8765**.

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

## Tabs

| Tab | What it does | Data |
|---|---|---|
| **Notes** | Your Markdown notes (`vault/`) as a 3D graph. Search, add notes, keep a watchlist, and ask an AI model about your notes with your own API key. | local files |
| **Screens** | Two views. **Ranks**: every stock ranked 1–99 on returns over 1, 3, 6, 12 months, 12-1 momentum and dollar volume; tick the ranks to sort by. **Stage Analysis**: the four-stage cycle on daily bars. Click a stock for its chart, daily moves % and fundamentals. | Yahoo |
| **Market** | SPY, QQQ, DIA, IWM against their 10 / 21 / 50 / 200-day SMAs, the VIX, breadth (share of stocks above their 20 / 50 / 200-day SMAs), industries. | Yahoo |
| **Calendar** | CPI, jobs, FOMC, holidays, mega-cap earnings and the earnings of your top stocks. | official schedules in `scanner/events.py`, Yahoo |
| **Insiders** *(hidden by default)* | A layout with made-up example trades, ready for you to plug a real source into `scanner/insiders.py`. | example data |
| **Backtest** | Two plain strategy templates against SPY (stocks near 52-week highs; SPY above its 200-day SMA), on the scan's prices or a 10-year download. | Yahoo |
| **Credit** *(hidden by default)* | One company's textbook credit ratios, plus two gauges that show example figures only. | Yahoo, example data |
| **Options** | Position designer: pick a strategy, edit the legs, see the payoff, break-evens, chance of profit and Greeks, with the price chart and strikes underneath. | Yahoo option chains |
| **Portfolio** | Type in your positions; get the beta-weighted delta (how many SPY shares it all behaves like) and ways to hedge it. | Yahoo |
| **Search** | One ticker: financials, estimates, headlines, short interest, holders, analyst changes, with the source of each section. | Yahoo |

Tabs can be shown or hidden in **Settings → Tabs**; Insiders and Credit start hidden.

## Good to know about the data

- Yahoo Finance is reached through [yfinance](https://github.com/ranaroussi/yfinance), an unofficial library. It is meant
  for personal use, it can break when Yahoo changes something (update it with `.venv/bin/pip install -U yfinance`), and you are
  responsible for following Yahoo's terms. Option quotes are delayed about 15 minutes.
- There is no live feed: real-time prices only come from a brokerage or market-data API with your own key.
  [The guide](docs/EXTENDING.md#11-live-data) shows where to plug one in.
- All Yahoo requests share one limiter: a steady rate with jitter, an hourly cap, and automatic cool-downs when Yahoo
  answers "Too Many Requests". Three speeds in Settings.
- The stock list comes from Nasdaq's public screener (Yahoo's screener as fallback).
- Everything downloaded is cached in `data/`, which is git-ignored. Delete the folder to start fresh.
- Already have daily prices? Save them as `data/prices.pkl.import` (a pickled `{ticker: DataFrame}` with Open, High, Low, Close, Volume columns and a date index). The next start uses it and computes every tab from it without the full download.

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

## Make it yours

**[docs/EXTENDING.md](docs/EXTENDING.md)** has step-by-step recipes, written for people and for coding assistants:
add your own screen, connect a broker to the Portfolio tab, replace the example data in Insiders and Credit, get
deeper financials in Search, understand how notes connect in the graph, build Telegram blocks, make a new theme,
add backtests and AI providers, and connect live prices from a broker or data service.

**Not only US stocks.** The engine just needs a list of symbols and daily bars, so the same screener can run on
crypto and other digital assets, or on shares listed on any exchange in the world, once you adapt it to what you
trade: [Other markets](docs/EXTENDING.md#12-other-markets-crypto-and-stocks-on-any-exchange) lists exactly what to change.

## Layout

```
run.py                 launcher (creates .venv, installs requirements, starts app.py)
app.py                 local web server and every /api route
scanner/
  sources.py           Nasdaq stock list, Yahoo prices / fundamentals / option chains, mock data
  engine.py            the scan: download, cache, metrics, settings
  metrics.py           one row of figures per stock, percentile ranks, index and VIX summaries
  stage.py             stage analysis on daily bars (thresholds at the top of the file)
  breadth.py           share of stocks above their moving averages
  backtest.py          strategies: add a score function and register it in STRATEGIES
  options.py           Yahoo chain -> implied volatility, deltas, the designer's data
  portfolio.py         beta-weighted delta and hedge ideas
  credit.py            company credit ratios (Yahoo), example gauges
  research.py          the Search tab
  insiders.py          example insider trades (replace with a real source)
  events.py            the calendar's official dates (update yearly)
  vault.py             the notes folder as a graph, keyword search
  assistant.py         the AI providers (Anthropic, OpenAI-compatible, Gemini)
  telegram.py          the bot, blocks, schedules
static/                the dashboard: plain HTML, CSS and JavaScript, no build step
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

Fixes and new recipes for [docs/EXTENDING.md](docs/EXTENDING.md) are welcome as pull requests. Please run
`bash tests/selfcheck.sh` first, and never commit anything from `data/` (it is git-ignored for a reason: it holds
your keys and tokens).

## Acknowledgements

This project stands on other people's work:

- [yfinance](https://github.com/ranaroussi/yfinance) (Apache 2.0) for access to Yahoo Finance data.
- [pandas](https://pandas.pydata.org/), [NumPy](https://numpy.org/) and [Requests](https://requests.readthedocs.io/).
- [three.js](https://threejs.org/) and [3d-force-graph](https://github.com/vasturiano/3d-force-graph) (MIT) for the Notes graph;
  their licences are in [`static/notes/vendor/LICENSES.txt`](static/notes/vendor/LICENSES.txt).
- [edgartools](https://github.com/dgunning/edgartools) (MIT), the library the guide recommends for deeper financials. It is not bundled.
- Nasdaq's public stock screener for the list of US stocks.
- Stan Weinstein, whose four-stage model of a stock's cycle the Stage Analysis screen approximates.

**Not affiliated.** This project is not affiliated with, endorsed by or sponsored by Yahoo, Nasdaq, Telegram, Anthropic,
OpenAI, Google or any other company named here. All trademarks belong to their owners. Market data belongs to its
providers: it is fetched to your own computer for your personal use, and you are responsible for following each
provider's terms of service. Nothing here is investment advice.

## Contributors

- [Claude](https://claude.com) (Anthropic), pair programmer

Donations (ETH or any ERC-20 token): `0xdBE933EB25EC9708f08e3B5c0a92B5F4b1e7671f`

## License and attribution

Apache License 2.0, see [LICENSE](LICENSE).

You may use, change and redistribute this, including commercially and for other markets or asset classes (crypto,
futures, FX, other countries). If you do, the license requires you to **keep the [NOTICE](NOTICE) file**, which credits
the original project, keep the copyright notices, and say which files you changed. A visible credit such as
"based on DoomDerp Stock Screener" with a link to this repository in your README or about page is appreciated.

