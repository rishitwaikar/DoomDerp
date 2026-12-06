"""The maths the Bot market's bots are built from: returns, volatility, significance, co-movement, regression,
stationarity, performance, sizing, risk and backtest honesty.

Plain numpy / pandas, written for this project. The selection of formulas and the question each one answers for a
trading bot follow the "Quant Math" reference by Khairallah AL-Awady at OpenVibes (https://openvibes.si/quant-math),
which is the place to read the derivations. Each function names the numbered entry there it corresponds to; the same
entries are notes in the Bot market's Notes tab (docs/bot-notes/). The formulas themselves are standard.

Conventions: "returns" are simple per-bar returns unless a name says log; `year` is bars per year.
"""
import math

import numpy as np
import pandas as pd


def simple_returns(prices):                                  # 1.1  P_t / P_(t-1) - 1: these add ACROSS assets (portfolio = sum of w_i * R_i)
    p = np.asarray(prices, float)
    return p[1:] / p[:-1] - 1


def log_returns(prices):                                     # 1.2  ln(P_t / P_(t-1)): these add OVER TIME
    return np.diff(np.log(np.asarray(prices, float)))


def cagr(returns, year=252):                                 # 1.3  the constant yearly growth that gives the same end value
    r = np.asarray(returns, float)
    growth = float(np.prod(1 + r)) if len(r) else 0.0
    return growth ** (year / len(r)) - 1 if growth > 0 else None


def vol_drag(returns, year=252):                             # 1.4 mean minus half the variance; 11.2 Kelly leverage = mean / variance
    r = np.asarray(returns, float)
    mu, var = r.mean() * year, r.var(ddof=1) * year
    return {"mean": mu, "drag": 0.5 * var, "growth": mu - 0.5 * var, "kelly": mu / var if var > 0 else None}


def volatility(returns, year=None):                          # 2.1 sample standard deviation; 2.2 times sqrt(year) to annualise
    r = np.asarray(returns, float)
    s = float(np.std(r, ddof=1)) if len(r) > 1 else 0.0
    return s * math.sqrt(year) if year else s


def ewma_vol(returns, lam=0.94):                             # 2.3  var_t = lam * var_(t-1) + (1 - lam) * r_(t-1)^2: uses only earlier bars
    r = np.nan_to_num(np.asarray(returns, float))
    var = np.empty_like(r)
    var[0] = r[:20].var() if len(r) > 1 else 0.0
    for t in range(1, len(r)):
        var[t] = lam * var[t - 1] + (1 - lam) * r[t - 1] ** 2
    return np.sqrt(var)


def rolling_z(series, window=60):                            # 3.1  how many standard deviations from its own rolling mean
    s = pd.Series(series, dtype=float)
    return (s - s.rolling(window).mean()) / s.rolling(window).std()


def t_stat(x):                                               # 3.2 standard error = sd / sqrt(n); 3.3 t = mean / standard error
    x = np.asarray(x, float)
    se = x.std(ddof=1) / math.sqrt(len(x)) if len(x) > 1 else 0.0
    return float(x.mean() / se) if se > 0 else None


def sharpe(returns, year=252):                               # 10.1 mean / sd, annualised, no risk-free rate
    r = np.asarray(returns, float)
    sd = r.std(ddof=1) if len(r) > 1 else 0.0
    return float(r.mean() / sd * math.sqrt(year)) if sd > 0 else None


def sharpe_t(sr_annual, years):                              # 3.4  a yearly Sharpe of 1 needs about 4 years to reach t = 2
    return None if sr_annual is None else sr_annual * math.sqrt(max(years, 0.0))


def correlation(x, y):                                       # 4.1 covariance, 4.2 rescaled to -1..1
    return float(np.corrcoef(x, y)[0, 1])


def portfolio_vol(w, cov):                                   # 4.3  sqrt(w' Sigma w): the risk of the whole book
    w = np.asarray(w, float)
    return float(math.sqrt(max(0.0, w @ np.asarray(cov, float) @ w)))


def ols(x, y):                                               # 5.1 one regressor: (alpha, beta, R^2); 5.2 beta = cov / var; 5.4 R^2
    x, y = np.asarray(x, float), np.asarray(y, float)
    vx = x.var(ddof=1) if len(x) > 2 else 0.0
    if not vx > 0:
        return 0.0, 0.0, 0.0
    b = float(np.cov(x, y, ddof=1)[0, 1] / vx)
    a = float(y.mean() - b * x.mean())
    ss = float(((y - y.mean()) ** 2).sum())
    return a, b, (1 - float(((y - a - b * x) ** 2).sum()) / ss) if ss > 0 else 0.0


def jensen_alpha(r_asset, r_market, beta, r_free=0.0):       # 5.3  the return that market exposure alone does not explain
    return r_asset - (r_free + beta * (r_market - r_free))


DF_5PCT = -2.86          # Dickey-Fuller 5% critical value, regression with a constant, large sample


def df_stat(series):
    """6.1 Dickey-Fuller t-statistic (with a constant, no extra lags): regress the change on the previous level.
    Clearly negative (below DF_5PCT) = the series is pulled back to its mean; prices usually fail this, good spreads pass.
    shortcut: no lagged-difference terms, so it is a little optimistic on autocorrelated noise; use statsmodels' adfuller when that matters."""
    y = np.asarray(series, float)
    dy, lag = np.diff(y), y[:-1]
    if len(dy) < 20 or not lag.var() > 0:
        return 0.0
    a, g, _ = ols(lag, dy)
    resid = dy - a - g * lag
    se = math.sqrt(resid.var(ddof=2) / ((lag - lag.mean()) ** 2).sum())
    return float(g / se) if se > 0 else 0.0


def half_life(spread):                                       # 6.4  bars for a gap to halve: -ln 2 / ln(1 + lambda), lambda from the same regression as 6.1
    s = np.asarray(spread, float)
    _, lam, _ = ols(s[:-1], np.diff(s))
    return -math.log(2) / math.log(1 + lam) if -1 < lam < 0 else None


def spread_positions(z, z_in=2.0, z_out=0.5):                # 6.3  short above +z_in, long below -z_in, flat inside z_out, else keep yesterday's
    pos, out = 0.0, np.zeros(len(z))
    for i, v in enumerate(np.asarray(z, float)):
        if v > z_in:
            pos = -1.0
        elif v < -z_in:
            pos = 1.0
        elif abs(v) < z_out or v != v:                       # v != v: no z yet (not enough history)
            pos = 0.0
        out[i] = pos
    return out


def sortino(returns, year=252):                              # 10.2 like Sharpe, but only moves below zero count as risk
    r = np.asarray(returns, float)
    dd = math.sqrt(float(np.mean(np.minimum(0, r) ** 2))) if len(r) else 0.0
    return float(r.mean() / dd * math.sqrt(year)) if dd > 0 else None


def max_drawdown(returns):                                   # 10.3 the worst fall from a high of the compounded curve, as a positive fraction
    w = np.cumprod(1 + np.asarray(returns, float))
    return float(np.max(1 - w / np.maximum.accumulate(np.r_[1.0, w])[1:])) if len(w) else 0.0


def information_ratio(r, bench, year=252):                   # 10.5 Sharpe of the return in excess of a benchmark
    return sharpe(np.asarray(r, float) - np.asarray(bench, float), year)


def _ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def sharpe_se(sr_period, n):                                 # 16.3 standard error of a per-bar Sharpe over n bars
    return math.sqrt((1 + 0.5 * sr_period ** 2) / n) if n > 0 else None


def psr(returns, sr_star=0.0):                               # 16.4 chance the true per-bar Sharpe beats sr_star, given length, skew and fat tails
    r = np.asarray(returns, float)
    sd = r.std(ddof=1) if len(r) > 2 else 0.0
    if not sd > 0:
        return None
    sr, d = r.mean() / sd, (r - r.mean()) / r.std()
    g3, g4 = float((d ** 3).mean()), float((d ** 4).mean())
    den = 1 - g3 * sr + (g4 - 1) / 4 * sr ** 2
    return _ncdf((sr - sr_star) * math.sqrt(len(r) - 1) / math.sqrt(den)) if den > 0 else None


def false_positive(n_tests, alpha=0.05):                     # 16.2 chance that at least one of n worthless ideas passes a test at level alpha
    return 1 - (1 - alpha) ** max(0, n_tests)


def var_es(returns, alpha=0.95):                             # 12.2 historical VaR (a quantile, no bell-curve assumption); 12.3 the average loss beyond it
    r = np.asarray(returns, float)
    if len(r) < 20:
        return None, None
    q = float(np.quantile(r, 1 - alpha))
    return -q, -float(r[r <= q].mean())


def var_normal(sigma, mu=0.0, z=1.645):                      # 12.1 the fast one: z * sigma - mu (z = 1.645 for 95%, 2.326 for 99%)
    return z * sigma - mu


def as_quotes(mid, inventory, gamma, sigma, k, time_left):
    """14.1 and 14.2, Avellaneda-Stoikov: (reservation price, bid, ask). sigma is in price units per square root of the time unit
    `time_left` is measured in; gamma is risk aversion; k is how fast fills thin out as a quote moves away from the mid."""
    r = mid - inventory * gamma * sigma ** 2 * time_left
    spread = gamma * sigma ** 2 * time_left + (2 / gamma) * math.log(1 + gamma / k)
    return r, r - spread / 2, r + spread / 2


if __name__ == "__main__":             # python -m scanner.quant : offline self-check
    p = [100, 110, 99]
    assert np.allclose(simple_returns(p), [0.10, -0.10]) and abs(log_returns(p).sum() - math.log(0.99)) < 1e-12          # log returns add up over time
    assert abs(cagr([0.5, -0.5], year=2) - (-0.25)) < 1e-12 and cagr([-1.5]) is None and cagr([]) is None                # +50% then -50% leaves 0.75
    d = vol_drag([0.5, -0.5], year=1)
    assert d["mean"] == 0 and d["growth"] < 0 and d["kelly"] == 0
    assert abs(volatility([0.01, -0.01] * 50, 252) / volatility([0.01, -0.01] * 50) - math.sqrt(252)) < 1e-9
    e = ewma_vol([0.0] * 30 + [0.1] + [0.0] * 5)
    assert e[30] == 0 and abs(e[31] - 0.1 * math.sqrt(0.06)) < 1e-12 and e[32] < e[31]                                  # the shock shows one bar later, then fades
    z = rolling_z(list(range(60)) + [200], 60)
    assert z.isna().sum() == 59 and z.iloc[-1] > 5
    rng = np.random.default_rng(0)
    noise = rng.normal(0, 0.01, 2000)
    assert abs(t_stat(noise)) < 3 and t_stat(noise + 0.002) > 5 and sharpe_t(1.0, 4) == 2.0
    assert abs(sharpe([0.001 + 0.01, 0.001 - 0.01] * 126) - 0.1 * math.sqrt(252)) < 0.02                                 # 0.1% mean, 1% vol a day: about 1.59
    m = rng.normal(0, 0.01, 500)
    a, b, r2 = ols(m, 0.001 + 2 * m + rng.normal(0, 0.001, 500))
    assert abs(b - 2) < 0.05 and abs(a - 0.001) < 0.0005 and r2 > 0.95 and abs(correlation(m, 2 * m) - 1) < 1e-9
    assert abs(portfolio_vol([0.5, 0.5], [[0.04, 0.02], [0.02, 0.04]]) - math.sqrt(0.03)) < 1e-12                        # two 20% assets, correlation 0.5: 17.3%
    walk = np.cumsum(rng.normal(0, 1, 1000))
    revert = np.zeros(1000)
    for i in range(1, 1000):
        revert[i] = 0.95 * revert[i - 1] + rng.normal()
    assert df_stat(revert) < DF_5PCT < df_stat(walk) and jensen_alpha(0.12, 0.08, 1.5) == 0.0
    assert 8 < half_life(revert) < 22 and half_life(np.arange(50.0) ** 2) is None                                        # lambda = -0.05 gives about 13.5 bars
    assert list(spread_positions([0, 2.5, 1.0, 0.3, -2.1, -1, 0.6, 0.2, float("nan")])) == [0, -1, -1, 0, 1, 1, 1, 0, 0]
    assert abs(max_drawdown([0.2, -0.25, 0.1]) - 0.25) < 1e-12 and abs(max_drawdown([-0.1]) - 0.1) < 1e-12 and sortino([0.01, 0.02]) is None
    assert information_ratio(noise * 2 + 0.001, noise) > 1
    assert abs(false_positive(20) - 0.6415) < 1e-3 and abs(sharpe_se(0.1, 252) - math.sqrt(1.005 / 252)) < 1e-12        # 20 tries at 5%: 64% chance of a fake winner
    assert psr(noise + 0.002) > 0.99 and 0.02 < psr(noise - noise.mean()) < 0.98 and abs(var_normal(0.01) - 0.01645) < 1e-12
    v, es = var_es(noise)
    assert 0.014 < v < 0.019 and es > v                                                                                  # a normal: VaR 1.645 sd, shortfall about 2.06 sd
    r0, b0, a0 = as_quotes(100, 0, 0.1, 2, 1.5, 1)
    r1, b1, a1 = as_quotes(100, 5, 0.1, 2, 1.5, 1)
    assert r0 == 100 and abs((a0 - r0) - (r0 - b0)) < 1e-12 and r1 < r0 and abs((a1 - b1) - (a0 - b0)) < 1e-12        # holding inventory shifts the quotes down, not their width
    print("quant ok")
