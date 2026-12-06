---
tags: [bot]
---
# Bot · Time-series momentum

**What it does.** Long what has risen over the lookback, short what has fallen, every position at the same yearly volatility.

**Built from:** [[8.2 Time-series momentum with vol scaling]] · [[11.3 Volatility targeting]] · [[2.3 EWMA volatility (RiskMetrics)]] · [[1.2 Log return]]

**Code.** `weights_tsmom()` in `scanner/bots.py`. Run it from this market's Screens, Backtest and Paper deploy tabs.

**Be careful.** The classic lookback is twelve months; the default here is 126 bars because the scan cache holds about two years. Trend rules suffer sharp reversals.

Judge it with [[The Backtest tab]]; follow it with [[The Paper deploy tab]]. Back to [[Quant Math index]].

---
Part of this market's quant notes. The selection of formulas, their numbering and the question "when does a bot use it" follow the [Quant Math reference](https://openvibes.si/quant-math) by Khairallah AL-Awady at OpenVibes, entry the ones linked above: read it there for the derivation and a worked example. The formula is standard; the wording here is this project's own. Not financial advice.
