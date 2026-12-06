---
tags: [bot]
---
# The Backtest tab

Replays a bot's rule on the cached daily prices of the markets you tick. Yesterday's weights earn today's return ([[16.1 No look-ahead - trade on the next bar]]) and every change of weight pays a cost ([[17.2 Annual cost drag from turnover]]).

What it reports, and the note behind each figure:

- Return a year: [[1.3 Compounding and annualized return (CAGR)]]
- Volatility a year: [[2.2 Annualizing volatility (square-root-of-time)]]
- Sharpe, with its honest range: [[10.1 Sharpe ratio]]
- the range itself: [[16.3 Standard error of the Sharpe ratio]]
- Sortino: [[10.2 Sortino ratio]]
- Worst fall: [[10.3 Maximum drawdown]]
- Calmar: [[10.4 Calmar ratio]]
- t-statistic: [[3.3 t-statistic of the mean]]
- Sharpe t-statistic: [[3.4 t-stat of a Sharpe ratio]]
- Chance the true Sharpe is above zero: [[16.4 Probabilistic Sharpe ratio]]
- How many times you have tried: [[16.2 Multiple testing]]
- Beta: [[5.2 Beta]]
- Alpha: [[5.3 CAPM and Jensen's alpha]]
- Explained by the benchmark: [[5.4 R²]]
- Information ratio: [[10.5 Information ratio]]
- Kelly ceiling: [[11.2 Kelly for continuous returns]]
- Cost of the swings: [[1.4 Volatility drag]]
- Bad day, 1 in 20: [[12.2 Historical VaR]]
- Average of the worst days: [[12.3 Expected shortfall (CVaR)]]
- Turnover and its cost: [[17.1 Round-trip cost]]

It still flatters: it uses today's list of symbols, closing prices with no spread or impact ([[13.6 Slippage and implementation shortfall]]), and about two years of history. Back to [[Quant Math index]].

---
Part of this market's quant notes. The selection of formulas, their numbering and the question "when does a bot use it" follow the [Quant Math reference](https://openvibes.si/quant-math) by Khairallah AL-Awady at OpenVibes, entry the ones linked above: read it there for the derivation and a worked example. The formula is standard; the wording here is this project's own. Not financial advice.
