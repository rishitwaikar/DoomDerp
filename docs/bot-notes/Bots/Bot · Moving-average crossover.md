---
tags: [bot]
---
# Bot · Moving-average crossover

**What it does.** Long every symbol whose fast exponential average is above its slow one, short every symbol where it is below. Positions are sized to the same yearly volatility and spread evenly.

**Built from:** [[8.1 Moving averages (SMA and EMA)]] · [[11.3 Volatility targeting]] · [[2.3 EWMA volatility (RiskMetrics)]]

**Code.** `weights_ma_cross()` in `scanner/bots.py`. Run it from this market's Screens, Backtest and Paper deploy tabs.

**Be careful.** It is always in the market, long or short, and loses steadily while prices move sideways.

Judge it with [[The Backtest tab]]; follow it with [[The Paper deploy tab]]. Back to [[Quant Math index]].

---
Part of this market's quant notes. The selection of formulas, their numbering and the question "when does a bot use it" follow the [Quant Math reference](https://openvibes.si/quant-math) by Khairallah AL-Awady at OpenVibes, entry the ones linked above: read it there for the derivation and a worked example. The formula is standard; the wording here is this project's own. Not financial advice.
