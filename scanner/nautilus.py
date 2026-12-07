"""DoomBot > Backtest, stage 3: trade a rule's positions order by order inside NautilusTrader (optional package, installed by run.py when it can).

NautilusTrader (https://nautilustrader.io, LGPL-3.0) is an event-driven trading engine: the same strategy code runs in a
backtest and live. replay() below hands it the target positions that a rule of scanner/bots.py produced, bar by bar, and
lets its simulated exchange fill the orders: at the next bar's open, in whole lots, with a fee on every fill. The gap
between its ending money and this app's own weight-based result is what real order handling costs the rule.
It is the starting point for real execution: replace the simulated venue with one of Nautilus's exchange or broker adapters.
"""
import importlib.util
import math
from decimal import Decimal


def status():
    if importlib.util.find_spec("nautilus_trader") is None:
        return {"installed": False}
    import nautilus_trader
    return {"installed": True, "version": nautilus_trader.__version__}


def replay(bars, weights, equity, cash=1_000_000.0, cost_bps=5.0, band=0.2):
    """Trade a table of target weights order by order inside a NautilusTrader simulated exchange.
    bars: {symbol: daily OHLCV DataFrame}; weights: bars x symbols, the share of the money each symbol should hold after that bar;
    equity: the money at each bar as this app's own engine has it (1.0 at the start), so both engines aim at the same positions.
    What Nautilus changes: an order sent after a close fills at the NEXT bar's open, positions are whole lots, every fill pays
    `cost_bps`, and a position is only re-traded when it is more than `band` off its target (re-trading every bar is not how anyone trades).
    shortcut: every symbol is a US-equity-style instrument priced in USD with two decimals, in lots that put its price between 100 and 1000;
    define real instruments (currency pairs, futures, crypto) from nautilus_trader.model.instruments before trusting fills to the cent."""
    import numpy as np
    from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
    from nautilus_trader.backtest.models import MakerTakerFeeModel
    from nautilus_trader.config import LoggingConfig
    from nautilus_trader.model.currencies import USD
    from nautilus_trader.model.data import BarType
    from nautilus_trader.model.enums import AccountType, OmsType, OrderSide
    from nautilus_trader.model.identifiers import InstrumentId, Symbol, Venue
    from nautilus_trader.model.instruments import Equity
    from nautilus_trader.model.objects import Money, Price, Quantity
    from nautilus_trader.persistence.wranglers import BarDataWrangler
    from nautilus_trader.trading.strategy import Strategy

    idx, cols = weights.index, [c for c in weights.columns if c in bars and float(weights[c].abs().sum()) > 0]
    if not cols or len(idx) < 3:
        raise ValueError("Nothing to replay: the rule never took a position.")
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(log_level="ERROR")))
    try:
        venue, targets, lots = Venue("SIM"), {}, {}
        engine.add_venue(venue=venue, oms_type=OmsType.NETTING, account_type=AccountType.MARGIN, base_currency=USD, starting_balances=[Money(cash, USD)],
                         default_leverage=Decimal(10), fee_model=MakerTakerFeeModel())
        for i, c in enumerate(cols):
            df = bars[c][["Open", "High", "Low", "Close", "Volume"]].reindex(idx).ffill().bfill().rename(columns=str.lower)
            scale = 10.0 ** (2 - math.floor(math.log10(float(df["close"].iloc[-1]))))            # one lot = 1/scale units, priced between 100 and 1000
            px = (df[["open", "high", "low", "close"]] * scale).round(2).clip(lower=0.01)
            px["high"], px["low"], px["volume"] = px.max(axis=1), px.min(axis=1), 1e12
            px.index = px.index.tz_localize("UTC").rename("timestamp")
            fee = Decimal(str(round(cost_bps / 1e4, 6)))
            inst = Equity(instrument_id=InstrumentId(Symbol(f"A{i}"), venue), raw_symbol=Symbol(f"A{i}"), currency=USD, price_precision=2, price_increment=Price.from_str("0.01"),
                          lot_size=Quantity.from_int(1), ts_event=0, ts_init=0, maker_fee=fee, taker_fee=fee)
            engine.add_instrument(inst)
            bt = BarType.from_str(f"{inst.id}-1-DAY-LAST-EXTERNAL")
            engine.add_data(BarDataWrangler(bt, inst).process(px))
            t = np.round(weights[c].values * equity.values * cash / px["close"].values)
            t[-2:] = 0                                                                            # flat by the end, so the ending money is all realised
            targets[inst.id], lots[inst.id] = (bt, t), inst

        class Replay(Strategy):
            def on_start(self):
                self.i = {k: 0 for k in targets}
                for bt, _ in targets.values():
                    self.subscribe_bars(bt)

            def on_bar(self, bar):
                k = bar.bar_type.instrument_id
                want, have = float(targets[k][1][self.i[k]]), float(self.portfolio.net_position(k))
                self.i[k] += 1
                gap = want - have
                if gap and (want == 0 or want * have < 0 or abs(gap) >= band * max(abs(want), abs(have))):
                    self.submit_order(self.order_factory.market(k, OrderSide.BUY if gap > 0 else OrderSide.SELL, lots[k].make_qty(abs(gap))))

        engine.add_strategy(Replay())
        engine.run()
        fills, acct = engine.trader.generate_order_fills_report(), engine.trader.generate_account_report(venue)
        end = float(acct["total"].iloc[-1]) if len(acct) else cash
        own = float(equity.iloc[-1] / equity.iloc[0] - 1) * 100
        name = {f"A{i}.SIM": c for i, c in enumerate(cols)}
        return {"engine": "NautilusTrader " + status()["version"], "bars": len(idx), "symbols": len(cols), "from": str(idx[0])[:10], "to": str(idx[-1])[:10], "orders": int(len(fills)),
                "start": cash, "end": round(end, 2), "ret": round((end / cash - 1) * 100, 2), "own": round(own, 2), "band": band,
                "fills": [{"time": str(r.get("ts_last") or r.get("ts_init"))[:10], "sym": name.get(str(r.get("instrument_id")), ""), "side": str(r.get("side")),
                           "qty": float(r.get("filled_qty") or r.get("quantity") or 0), "price": float(r.get("avg_px") or 0)} for r in fills.tail(40).to_dict("records")][::-1]}
    finally:
        engine.dispose()


if __name__ == "__main__":             # python -m scanner.nautilus : self-check (skipped when NautilusTrader is not installed)
    import sys
    if len(sys.argv) > 1:               # python -m scanner.nautilus <job file> : one replay for the app, in a process of its own (bots.replay)
        import json
        import pickle
        with open(sys.argv[1], "rb") as f:          # our own file, written by bots.replay a moment ago
            job = pickle.load(f)
        try:
            out = replay(**job)
        except ValueError as e:
            out = {"error": str(e)}
        print("RESULT " + json.dumps(out))
        raise SystemExit(0)
    if not status()["installed"]:
        print("nautilus ok (not installed: nothing to check)")
    else:
        import numpy as np
        import pandas as pd
        rng, idx = np.random.default_rng(3), pd.bdate_range("2021-01-04", periods=400)
        moves = np.zeros((400, 4))
        for i in range(1, 400):
            moves[i] = 0.2 * moves[i - 1] + rng.normal(0, 0.012, 4)
        close = pd.DataFrame(np.array([3.0, 150.0, 0.9, 60000.0]) * np.exp(np.cumsum(moves, axis=0)), index=idx, columns=list("ABCD"))        # cheap, dear and tiny prices
        bars = {c: pd.DataFrame({"Open": close[c].shift(1).fillna(close[c]), "High": close[c] * 1.01, "Low": close[c] * 0.99, "Close": close[c], "Volume": 1e6}) for c in close}
        w = np.sign(np.log(close).diff().rolling(20).sum()).fillna(0.0) / 4                                                                   # long and short
        r = (w.shift(1).fillna(0.0) * close.pct_change().fillna(0.0)).sum(axis=1)
        free, dear = replay(bars, w, (1 + r).cumprod(), cost_bps=0), replay(bars, w, (1 + r).cumprod(), cost_bps=100)
        assert free["orders"] > 20 and free["symbols"] == 4 and free["bars"] == 400 and abs(free["ret"] - free["own"]) < 25, free
        assert dear["end"] < free["end"] and dear["orders"] == free["orders"] and {f["sym"] for f in free["fills"]} <= set("ABCD"), (free["end"], dear["end"])      # every fill pays its cost
        try:
            replay(bars, w * 0, (1 + r).cumprod())
            raise SystemExit("a rule that never trades should be refused")
        except ValueError:
            pass
        print("nautilus ok:", free["engine"], "|", free["orders"], "orders,", free["ret"], "% against", free["own"], "% in the simple engine")
