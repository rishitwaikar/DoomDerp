---
tags: [bot]
---
# Bot · Z-score mean reversion

**What it does.** Looks at each symbol's log price against its own rolling average. When the price is more than the entry threshold of standard deviations below the average it buys; when it is that far above it shorts; it closes when the price is back inside the exit threshold. Each position is sized to the same yearly volatility, and the whole book never exceeds the capital.

**Built from:** [[3.1 Z-score]] · [[6.3 Spread z-score trading rule]] · [[2.3 EWMA volatility (RiskMetrics)]] · [[11.3 Volatility targeting]] · [[1.2 Log return]]

**Code.** `weights_zscore()` in `scanner/bots.py`. Run it from this market's Screens, Backtest and Paper deploy tabs.

**Be careful.** Mean reversion in single symbols is weak and can fail for a long time in a trending market: a falling price keeps looking 'cheap'. Check the t-statistic before believing it.

Judge it with [[The Backtest tab]]; follow it with [[The Paper deploy tab]]. Back to [[Quant Math index]].

---
Part of this market's quant notes. The selection of formulas, their numbering and the question "when does a bot use it" follow the [Quant Math reference](https://openvibes.si/quant-math) by Khairallah AL-Awady at OpenVibes, entry the ones linked above: read it there for the derivation and a worked example. The formula is standard; the wording here is this project's own. Not financial advice.
