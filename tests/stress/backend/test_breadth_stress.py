import unittest

import numpy as np
import pandas as pd

from scanner import breadth


class BreadthStressTests(unittest.TestCase):
    def test_large_universe_and_long_history(self):
        index = pd.bdate_range("2000-01-01", periods=5000)
        symbols = ["S%05d" % i for i in range(1200)]
        base = np.linspace(10, 100, len(index))
        prices = {s: pd.DataFrame({"Close": base * (1 + i / 10000)}, index=index) for i, s in enumerate(symbols)}
        result = breadth.compute(prices, symbols, days=252)
        self.assertEqual(result["n"], len(symbols))
        self.assertEqual(len(result["d"]), 252)
        self.assertEqual(len(result["p200"]), 252)

    def test_empty_and_too_small_universe(self):
        self.assertIsNone(breadth.compute({}, []))
        idx = pd.date_range("2024-01-01", periods=300)
        data = {str(i): pd.DataFrame({"Close": np.arange(300.)}, index=idx) for i in range(19)}
        self.assertIsNone(breadth.compute(data, list(data)))

    def test_nan_zero_negative_duplicate_and_malformed_symbols(self):
        idx = pd.date_range("2024-01-01", periods=260)
        vals = np.linspace(1, 10, len(idx))
        nan = vals.copy(); nan[-1] = np.nan
        zero = vals.copy(); zero[120] = 0
        negative = vals.copy(); negative[130] = -1
        prices = {"ok": pd.DataFrame({"Close": vals}, index=idx),
                  "nan": pd.DataFrame({"Close": nan}, index=idx),
                  "zero": pd.DataFrame({"Close": zero}, index=idx),
                  "negative": pd.DataFrame({"Close": negative}, index=idx)}
        for i in range(20):
            prices["filler%d" % i] = pd.DataFrame({"Close": vals}, index=idx)
        tickers = list(prices) + ["ok", "missing", "bad/../symbol", None]
        out = breadth.compute(prices, tickers)
        self.assertEqual(out["n"], len(prices))  # duplicate tickers collapse to one DataFrame column
        self.assertEqual(len(out["p200"]), 252)
        self.assertTrue(all(x is None or np.isfinite(x) for x in out["p200"]))

    def test_repeated_and_concurrent_calls(self):
        from concurrent.futures import ThreadPoolExecutor
        idx = pd.date_range("2020-01-01", periods=700)
        symbols = ["S%d" % i for i in range(30)]
        prices = {s: pd.DataFrame({"Close": np.arange(700.) + 50 + i}, index=idx) for i, s in enumerate(symbols)}
        expected = breadth.compute(prices, symbols)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: breadth.compute(prices, symbols), range(32)))
        self.assertTrue(all(x == expected for x in results))


if __name__ == "__main__":
    unittest.main()
