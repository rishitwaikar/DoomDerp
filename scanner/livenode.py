"""The live node: sends batches you approved in DoomBot > Live trader to Hyperliquid, through NautilusTrader.

    python -m scanner.livenode testnet        (the app starts and stops this for you)

It runs in a process of its own and does one thing: every few seconds it looks in data/live/batches/ for a batch with
the status "approved" in its own mode, checks each order once more against a live price and the size limit, sends it,
and writes back what happened. It never creates an order of its own. It also writes a heartbeat with your account's
balance and positions (data/live/node.json), which is where the Live trader tab reads them.

The wallet key is read by NautilusTrader's Hyperliquid adapter from the environment and never touches this app's files:
    HYPERLIQUID_TESTNET_PK   for the test network          HYPERLIQUID_PK   for real money
    HYPERLIQUID_ACCOUNT_ADDRESS   your main address, when the key is an agent (API) wallet's: use one, it can trade but not withdraw
Hyperliquid and NautilusTrader are not part of this app; their terms and risks are yours.
"""
import os
import sys
import time

from . import live

SLIP = 0.02                                         # an order is dropped when the live price is more than 2% from the price it was approved at
KEY = {"testnet": "HYPERLIQUID_TESTNET_PK", "mainnet": "HYPERLIQUID_PK"}


def vet(order, mid, max_order, flatten=False):
    """Last look before an order goes out: the reason to drop it, or None. `mid` is the live price."""
    if not mid or mid <= 0:
        return "no live price"
    if abs(mid / order["price"] - 1) > SLIP:
        return f"the price moved {100 * (mid / order['price'] - 1):+.1f}% since approval (limit {SLIP:.0%})"
    if not flatten and order["units"] * mid > max_order * (1 + SLIP):
        return f"${order['units'] * mid:,.0f} is above the limit of ${max_order:,.0f} a trade"
    return None


def beat(mode, **more):
    live._write(live._path("node.json"), dict(more, at=time.time(), mode=mode))


def main(mode):
    import pandas as pd
    from nautilus_trader.adapters.hyperliquid import HYPERLIQUID, HyperliquidDataClientConfig, HyperliquidExecClientConfig, HyperliquidLiveDataClientFactory, HyperliquidLiveExecClientFactory, HyperliquidProductType
    from nautilus_trader.adapters.hyperliquid.config import HyperliquidEnvironment
    from nautilus_trader.config import InstrumentProviderConfig, LoggingConfig, TradingNodeConfig
    from nautilus_trader.live.node import TradingNode
    from nautilus_trader.model.enums import OrderSide
    from nautilus_trader.model.identifiers import InstrumentId, TraderId, Venue
    from nautilus_trader.trading.strategy import Strategy

    env = HyperliquidEnvironment.TESTNET if mode == "testnet" else HyperliquidEnvironment.MAINNET
    venue = Venue(HYPERLIQUID)

    class Executor(Strategy):
        def on_start(self):
            self.pending, self.orders = {}, {}       # batch id -> (batch, first seen); client order id -> (batch id, index)
            self.clock.set_timer("poll", pd.Timedelta(seconds=3), callback=self.poll)

        def poll(self, event):
            try:
                acct = self.portfolio.account(venue)
                equity = sum(float(b.total) for b in acct.balances().values()) if acct else None
                beat(mode, equity=equity, account=str(acct.id) if acct else "", positions={p.instrument_id.symbol.value.split("-")[0]: float(p.signed_qty) for p in self.cache.positions_open()})
                self.work()
            except Exception as e:  # noqa: a bad poll must not stop the node; the tab shows the reason
                beat(mode, error=f"{type(e).__name__}: {e}"[:300])

        def work(self):
            for b in live.batches():
                if b["status"] == "approved" and b["mode"] == mode and b["id"] not in self.pending:
                    self.pending[b["id"]] = (b, time.time())
                    for o in b["orders"]:
                        self.subscribe_quote_ticks(InstrumentId.from_str(f"{o['coin']}-USD-PERP.{HYPERLIQUID}"))
            for bid, (b, since) in list(self.pending.items()):
                ids = [InstrumentId.from_str(f"{o['coin']}-USD-PERP.{HYPERLIQUID}") for o in b["orders"]]
                ticks = [self.cache.quote_tick(i) for i in ids]
                if any(t is None for t in ticks) and time.time() - since < 30:
                    continue                         # wait for a live price on every symbol
                del self.pending[bid]
                b["status"] = "sent"                 # written before anything goes out: a crash here can never send a batch twice
                live._write(live._path("batches", bid + ".json"), b)
                flat, limit = b["why"].startswith("Flatten"), live.config()["max_order"]
                for k, (o, iid, t) in enumerate(zip(b["orders"], ids, ticks)):
                    inst = self.cache.instrument(iid)
                    why = "not listed on Hyperliquid" if inst is None else vet(o, None if t is None else (float(t.bid_price) + float(t.ask_price)) / 2, limit, flat or o.get("reduce"))
                    qty = None if why else inst.make_qty(o["units"])
                    if not why and float(qty) <= 0:
                        why = "smaller than the smallest order Hyperliquid takes"
                    if why:
                        o["result"] = "dropped: " + why
                        continue
                    order = self.order_factory.market(iid, OrderSide.BUY if o["side"] == "BUY" else OrderSide.SELL, qty, reduce_only=flat)
                    self.orders[order.client_order_id] = (bid, k)
                    o["result"] = "sent"
                    self.submit_order(order)
                self.settle(b)

        def settle(self, b):
            done = all(o.get("result", "").startswith(("dropped", "filled", "rejected")) for o in b["orders"])
            if done:
                b["status"] = "filled" if any(o["result"].startswith("filled") for o in b["orders"]) else "failed"
                if b["status"] == "filled" and mode == "testnet":
                    live.mark_testnet_ok()
            live._write(live._path("batches", b["id"] + ".json"), b)
            live.log("batch " + b["status"], id=b["id"], mode=mode, results=[o.get("result") for o in b["orders"]])

        def _done(self, event, text):
            hit = self.orders.get(event.client_order_id)
            b = hit and next((x for x in live.batches() if x["id"] == hit[0]), None)
            if b:
                b["orders"][hit[1]]["result"] = text
                self.settle(b)

        def on_order_filled(self, event):
            order = self.cache.order(event.client_order_id)
            if order is None or order.is_closed:     # partial fills wait for the last one
                self._done(event, f"filled {float(event.last_qty):g} at {float(event.last_px):g}")

        def on_order_rejected(self, event):
            self._done(event, "rejected: " + str(event.reason)[:200])

        def on_order_denied(self, event):
            self._done(event, "rejected: " + str(event.reason)[:200])

    perp, load = (HyperliquidProductType.PERP,), InstrumentProviderConfig(load_all=True)
    node = TradingNode(config=TradingNodeConfig(trader_id=TraderId("DOOMBOT-001"), logging=LoggingConfig(log_level="WARNING"),
                                                data_clients={HYPERLIQUID: HyperliquidDataClientConfig(environment=env, product_types=perp, instrument_provider=load)},
                                                exec_clients={HYPERLIQUID: HyperliquidExecClientConfig(environment=env, product_types=perp, instrument_provider=load)}))
    node.trader.add_strategy(Executor())
    node.add_data_client_factory(HYPERLIQUID, HyperliquidLiveDataClientFactory)
    node.add_exec_client_factory(HYPERLIQUID, HyperliquidLiveExecClientFactory)
    node.build()
    try:
        node.run()
    finally:
        node.dispose()


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "check":                 # python -m scanner.livenode check : offline self-check of the last look (no network, no NautilusTrader needed)
        o = {"price": 100.0, "units": 2.0}
        assert vet(o, 100.5, 250) is None and "moved" in vet(o, 103.0, 250) and "above the limit" in vet(o, 100.0, 150) and vet(o, 100.0, 150, flatten=True) is None and vet(o, None, 250) == "no live price"
        print("livenode ok")
    elif mode not in KEY:
        raise SystemExit("usage: python -m scanner.livenode testnet|mainnet")
    elif not os.environ.get(KEY[mode]):
        beat(mode, error=f"{KEY[mode]} is not set in the environment this app was started from.")
        raise SystemExit(1)
    elif mode == "mainnet" and not live.state()["testnet_ok"]:
        beat(mode, error="Real-money mode is locked until an order has filled on the test network from this computer.")
        raise SystemExit(1)
    else:
        try:
            main(mode)
        except Exception as e:  # noqa: whatever stopped the node, the tab must be able to say why
            beat(mode, error=f"{type(e).__name__}: {e}"[:400])
            raise
