"""Market breadth from cached prices (no requests): the share of stocks above their 20, 50 and 200-day SMAs, per day."""
import numpy as np
import pandas as pd


def compute(prices, tickers, days=252):
    cols = {t: prices[t]["Close"][~prices[t].index.duplicated(keep="last")] for t in tickers
            if prices.get(t) is not None and len(prices[t]) >= 60 and "Close" in prices[t]}      # skip frames with no Close; duplicate dates break the join
    if len(cols) < 20:
        return None
    px = pd.DataFrame(cols).sort_index().iloc[-(days + 200):]
    px = px.loc[px.notna().sum(axis=1) >= 0.5 * len(cols)]          # drop stray dates only a few stocks traded on
    out = {"d": [x.strftime("%Y-%m-%d") for x in px.index[-days:]], "n": len(cols)}
    for k in (20, 50, 200):
        ma = px.rolling(k).mean()
        have = ma.notna() & px.notna()
        share = ((px > ma) & have).sum(axis=1) / have.sum(axis=1).replace(0, np.nan) * 100
        out[f"p{k}"] = [None if not np.isfinite(x) else round(float(x), 1) for x in share.values[-days:]]
    return out
