---
tags: [bot]
---
# Bot · Cross-sectional momentum

**What it does.** Ranks all symbols by their return over the lookback (leaving out the latest few bars), owns the top half and shorts the bottom half in proportion to rank, so longs and shorts are equal in money. It re-ranks on a fixed schedule and holds in between.

**Built from:** [[8.3 Cross-sectional momentum]] · [[1.1 Simple return]]

**Code.** `weights_xsmom()` in `scanner/bots.py`. Run it from this market's Screens, Backtest and Paper deploy tabs.

**Be careful.** It needs a broad set of symbols to mean anything, and it mixes markets if you tick several: a ranking of stocks against currencies says little.

Judge it with [[The Backtest tab]]; follow it with [[The Paper deploy tab]]. Back to [[Quant Math index]].

---
Part of this market's quant notes. The selection of formulas, their numbering and the question "when does a bot use it" follow the [Quant Math reference](https://openvibes.si/quant-math) by Khairallah AL-Awady at OpenVibes, entry the ones linked above: read it there for the derivation and a worked example. The formula is standard; the wording here is this project's own. Not financial advice.
