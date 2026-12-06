---
tags: [bot]
---
# The Paper deploy tab

Starts a bot on the latest cached bar with pretend money and follows it forward. Nothing is sent to a broker or an exchange.

- It is replayed from its start date each time the tab loads, so it moves only when you update prices in its markets.
- 'What it is doing right now' lists each position, since when, and the rule that will close it; and what it is watching.
- Risk of today's book: [[4.3 Portfolio variance]] and [[12.1 Parametric (normal) VaR]].
- Kill switch: it goes flat for good if its fall from a high passes 1.5 times the worst fall of its own backtest ([[10.3 Maximum drawdown]]).
- Fills are at the close with a flat cost, the optimistic case: see [[13.6 Slippage and implementation shortfall]] and [[17.1 Round-trip cost]].

Back to [[Quant Math index]].

---
Part of this market's quant notes. The selection of formulas, their numbering and the question "when does a bot use it" follow the [Quant Math reference](https://openvibes.si/quant-math) by Khairallah AL-Awady at OpenVibes, entry the ones linked above: read it there for the derivation and a worked example. The formula is standard; the wording here is this project's own. Not financial advice.
