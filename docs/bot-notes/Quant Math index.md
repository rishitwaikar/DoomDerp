---
tags: [quant-math, index]
---
# Quant Math index

The maths behind the bots in this market, one note per formula, in seventeen groups. Each note says what the formula is, when a bot uses it, and where it is in this app.

- [[01 Returns]]: How a price change becomes a number you can add up.
- [[02 Volatility and variance]]: How much a return wobbles, and how to keep that estimate current.
- [[03 Mean, z-score and significance]]: Is the pattern larger than the noise around it?
- [[04 Covariance and correlation]]: How two return series move together.
- [[05 Regression, beta and alpha]]: Splitting a return into the part a factor explains and the rest.
- [[06 Stationarity, cointegration and pairs]]: Prices drift; some differences between prices keep coming back.
- [[07 Mean reversion - Ornstein–Uhlenbeck]]: The textbook model of a gap that is pulled back to its average.
- [[08 Momentum and trend]]: What has been rising tends to keep rising for a while.
- [[09 Kalman filter]]: An estimate that corrects itself with every new observation.
- [[10 Performance metrics]]: Return measured against the risk taken to get it.
- [[11 Kelly criterion and position sizing]]: How much to put on, once you know the direction.
- [[12 Risk - VaR and expected shortfall]]: How bad is a bad day, and how bad are the days beyond it?
- [[13 Order book microstructure and execution]]: Very short horizons: the order book is the signal, the cost of trading is the opponent.
- [[14 Market making - Avellaneda–Stoikov]]: Quoting both sides without letting inventory run away.
- [[15 Options - Black–Scholes and the Greeks]]: One model of price movement, and what it says an option is worth.
- [[16 Backtesting without fooling yourself]]: A backtest can be rerun until it looks good. These measure how much of it is luck.
- [[17 Fees, slippage and latency]]: The toll on every trade.

The bots: [[Bot · Z-score mean reversion]] · [[Bot · Pairs trading]] · [[Bot · Moving-average crossover]] · [[Bot · Time-series momentum]] · [[Bot · Cross-sectional momentum]]

The tabs: [[The Backtest tab]] · [[The Paper deploy tab]]

More: [[Further reading]] · [[Going further]]

## Where this comes from

These notes would not exist without the [Quant Math reference](https://openvibes.si/quant-math) by **Khairallah AL-Awady** at **OpenVibes**: the choice of formulas, their order and numbering, and the habit of asking of each one "when does a bot use it?" are taken from that page. It has the derivations, worked examples and code for every entry, and a reading list of the original papers. The formulas are standard mathematics; the explanations in these notes and the code in `scanner/quant.py` and `scanner/bots.py` were written for this project. Nothing here is financial advice.
