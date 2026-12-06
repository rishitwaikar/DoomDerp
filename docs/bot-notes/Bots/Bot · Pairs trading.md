---
tags: [bot]
---
# Bot · Pairs trading

**What it does.** Inside each ticked market it takes the most correlated pairs, fits a hedge ratio by regression, and keeps a pair only if the gap between the two passes the stationarity test and closes half a gap within 60 bars. It then trades the gap: long one and short the other when it is stretched, flat when it is normal. Pairs are fixed when the bot is deployed.

**Built from:** [[4.2 Pearson correlation]] · [[5.1 OLS regression]] · [[6.2 Engle–Granger cointegration]] · [[6.1 Augmented Dickey–Fuller test]] · [[6.4 Half-life of mean reversion]] · [[6.3 Spread z-score trading rule]] · [[16.6 Walk-forward validation]]

**Code.** `weights_pairs()` in `scanner/bots.py`. Run it from this market's Screens, Backtest and Paper deploy tabs.

**Be careful.** A pair that passed the tests on past data can simply stop being a pair. The hedge ratio is fixed (see [[9.2 Update step]] for the upgrade), and the test used is the simple form of Dickey-Fuller.

Judge it with [[The Backtest tab]]; follow it with [[The Paper deploy tab]]. Back to [[Quant Math index]].

---
Part of this market's quant notes. The selection of formulas, their numbering and the question "when does a bot use it" follow the [Quant Math reference](https://openvibes.si/quant-math) by Khairallah AL-Awady at OpenVibes, entry the ones linked above: read it there for the derivation and a worked example. The formula is standard; the wording here is this project's own. Not financial advice.
