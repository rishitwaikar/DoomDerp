"""Bot market > NautilusTrader tab: run a rule inside the NautilusTrader engine (optional package, installed by run.py when it can).

NautilusTrader (https://nautilustrader.io, LGPL-3.0) is an event-driven trading engine: the same strategy code runs in a
backtest and live. This module does the smallest real thing with it: it feeds one symbol's cached daily bars into a
Nautilus BacktestEngine and runs the EMA-crossover strategy that ships with Nautilus, so you can compare an order-by-order
simulation with this app's own weight-based backtest of the same rule (scanner/bots.py, "Moving-average crossover").
It is the starting point for moving a bot to real execution: replace the example strategy with your own Strategy class,
and the simulated venue with one of Nautilus's exchange or broker adapters.
"""
import importlib.util
import math
from decimal import Decimal


def status():
    if importlib.util.find_spec("nautilus_trader") is None:
        return {"installed": False}
    import nautilus_trader
    return {"installed": True, "version": nautilus_trader.__version__}


def ema_cross(df, fast=20, slow=100, cash=100_000.0):
    """Run Nautilus's example EMACross strategy on a daily OHLCV DataFrame. Returns orders, positions and the money made.
    shortcut: the symbol is simulated as a US-equity-style instrument (whole units, 2 price decimals, USD), fine for a first look;
    define the real instrument (currency pair, future, crypto) from nautilus_trader.model.instruments before trusting the fills."""
    from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
    from nautilus_trader.config import LoggingConfig
    from nautilus_trader.examples.strategies.ema_cross import EMACross, EMACrossConfig
    from nautilus_trader.model.currencies import USD
    from nautilus_trader.model.data import BarType
    from nautilus_trader.model.enums import AccountType, OmsType
    from nautilus_trader.model.identifiers import Venue
    from nautilus_trader.model.objects import Money
    from nautilus_trader.persistence.wranglers import BarDataWrangler
    from nautilus_trader.test_kit.providers import TestInstrumentProvider

    bars_df = df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"]).rename(columns=str.lower)
    bars_df = bars_df[bars_df["close"] > 0]
    if bars_df.empty:
        raise ValueError("No prices for this symbol.")
    # cheap symbols (EURUSD at 1.08) are traded in lots of `scale` units, so that two price decimals are enough
    scale = 10 ** max(0, math.ceil(2 - math.log10(float(bars_df["close"].iloc[-1]))))
    bars_df[["open", "high", "low", "close"]] = (bars_df[["open", "high", "low", "close"]] * scale).round(2)
    bars_df["high"], bars_df["low"] = bars_df[["open", "high", "low", "close"]].max(axis=1), bars_df[["open", "high", "low", "close"]].min(axis=1)
    if len(bars_df) < slow + 20:
        raise ValueError("Not enough daily bars for these averages.")
    bars_df["volume"] = bars_df["volume"].clip(lower=1).round()
    bars_df.index = bars_df.index.tz_localize("UTC").rename("timestamp")
    size = int(cash * 0.9 / float(bars_df["close"].iloc[-1]))
    if size < 1:
        raise ValueError("One unit costs more than the pretend money: raise the amount.")
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(log_level="ERROR")))
    try:
        venue = Venue("SIM")
        engine.add_venue(venue=venue, oms_type=OmsType.NETTING, account_type=AccountType.MARGIN, base_currency=USD, starting_balances=[Money(cash, USD)])
        inst = TestInstrumentProvider.equity(symbol="ASSET", venue="SIM")
        engine.add_instrument(inst)
        bar_type = BarType.from_str(f"{inst.id}-1-DAY-LAST-EXTERNAL")
        engine.add_data(BarDataWrangler(bar_type, inst).process(bars_df))
        engine.add_strategy(EMACross(EMACrossConfig(instrument_id=inst.id, bar_type=bar_type, trade_size=Decimal(size), fast_ema_period=int(fast), slow_ema_period=int(slow),
                                                    subscribe_trade_ticks=False, subscribe_quote_ticks=False, request_bars=False)))
        engine.run()
        fills, pos, acct = engine.trader.generate_order_fills_report(), engine.trader.generate_positions_report(), engine.trader.generate_account_report(venue)
        end = float(acct["total"].iloc[-1]) if len(acct) else cash
        pnl = [float(str(x).split()[0]) for x in pos["realized_pnl"]] if len(pos) else []
        return {"engine": "NautilusTrader " + status()["version"], "bars": len(bars_df), "from": str(bars_df.index[0])[:10], "to": str(bars_df.index[-1])[:10],
                "size": size * scale, "orders": int(len(fills)), "positions": int(len(pos)), "wins": sum(1 for x in pnl if x > 0), "start": cash, "end": round(end, 2),
                "ret": round((end / cash - 1) * 100, 2),
                "fills": [{"time": str(r.get("ts_last") or r.get("ts_init"))[:10], "side": str(r.get("side")), "qty": float(r.get("filled_qty") or r.get("quantity") or 0) * scale, "price": float(r.get("avg_px") or 0) / scale}
                          for r in fills.tail(40).to_dict("records")][::-1]}
    finally:
        engine.dispose()


if __name__ == "__main__":             # python -m scanner.nautilus : self-check (skipped when NautilusTrader is not installed)
    if not status()["installed"]:
        print("nautilus ok (not installed: nothing to check)")
    else:
        import numpy as np
        import pandas as pd
        idx = pd.bdate_range("2023-01-02", periods=500)
        c = 100 * np.exp(np.cumsum(np.sin(np.arange(500) / 40) * 0.01))                 # long swings: the averages must cross several times
        r = ema_cross(pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": 1e6}, index=idx), 10, 30)
        assert r["orders"] >= 2 and r["positions"] >= 1 and r["bars"] == 500 and r["end"] != r["start"], r
        try:
            ema_cross(pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c, "Volume": 1.0}, index=idx).iloc[:50], 10, 100)
            raise SystemExit("too little history should be refused")
        except ValueError:
            pass
        print("nautilus ok:", r["engine"], "|", r["orders"], "orders,", r["ret"], "%")
