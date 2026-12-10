import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from scanner import bots, doombt


class BotStressTests(unittest.TestCase):
    def test_symbol_cleaning_large_duplicate_and_malformed_basket(self):
        items = ["sym%d" % i for i in range(500)] + ["AAPL", "AAPL", "bad/name", "", "X" * 80]
        p = bots.clean("basket", {"basket": items})
        self.assertEqual(len(p["basket"]), 60)
        self.assertEqual(len(set(p["basket"])), 60)
        self.assertNotIn("BAD/NAME", p["basket"])
        self.assertNotIn("X" * 80, p["basket"])

    def test_compare_with_slow_and_failing_data_sources_stubbed(self):
        idx = pd.bdate_range("2000-01-01", periods=3000)
        # Different seeded return streams exercise long-series alignment and statistics.
        runs = {}
        rng = np.random.default_rng(4)
        for i, kind in enumerate(bots.COMBINE):
            r = pd.Series(rng.normal(0.0003 * (i + 1), 0.01, len(idx)), index=idx)
            runs[kind] = r
        calls = []
        def fake_run(kind, mids, params):
            calls.append(kind)
            if kind == "near_high":
                raise ValueError("stubbed unavailable market cache")
            if kind == "tsmom":
                # Simulate a slow source without sleeping: return an already computed long series.
                return {}, {"year": 252, "demo": ["stub"]}, None, None, runs[kind], None, 0
            return {}, {"year": 252, "demo": []}, None, None, runs[kind], None, 0
        with patch.object(bots, "_run", side_effect=fake_run):
            out = bots.compare(["stub"], {})
        self.assertEqual(calls, list(bots.COMBINE))
        self.assertNotIn("near_high", out["kinds"])
        self.assertEqual(len(out["corr"]), len(out["kinds"]))
        self.assertEqual(out["to"], idx[-1].strftime("%Y-%m-%d"))

    def test_compare_rejects_empty_and_insufficient_shared_history(self):
        with patch.object(bots, "_run", side_effect=ValueError("stubbed no data")):
            with self.assertRaises(ValueError):
                bots.compare(["stub"], {})
        idx = pd.bdate_range("2024-01-01", periods=40)
        r = pd.Series(np.arange(40.), index=idx)
        with patch.object(bots, "_run", return_value=({}, {"year": 252, "demo": []}, None, None, r, None, 0)):
            with self.assertRaises(ValueError):
                bots.compare(["stub"], {})

    def test_doombt_run_repeated_and_callback_failure(self):
        idx = pd.bdate_range("2020-01-01", periods=600)
        close = pd.DataFrame({"A": 100 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, .01, 600)))}, index=idx)
        _, combos = doombt.grid("tsmom", {}, [{"p": "lookback", "lo": 5, "hi": 25, "steps": 3}])
        pl = {"kind": "tsmom", "names": ["lookback"], "combos": combos, "close": close,
              "year": 252., "demo": [], "warm": 30, "train": 420, "step": 30, "perms": 20}
        a = doombt.run(pl, seed=12)
        b = doombt.run(pl, seed=12)
        self.assertEqual(a, b)
        seen = []
        self.assertTrue(doombt.run(pl, tick=lambda: seen.append(1), seed=12)["walk"]["repicks"] > 0)
        self.assertGreater(len(seen), 0)
        def failing_tick():
            raise RuntimeError("stub tick failure")
        with self.assertRaisesRegex(RuntimeError, "stub tick failure"):
            doombt.run(pl, tick=failing_tick, seed=12)


if __name__ == "__main__":
    unittest.main()
