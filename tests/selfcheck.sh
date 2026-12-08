#!/bin/bash
# Offline self-checks of the maths (no network): stage rules, the bots and their backtest engine, option pricing, portfolio, credit ratios, Telegram scheduling.
cd "$(dirname "$0")/.." || exit 1
PY=./.venv/bin/python; [ -x "$PY" ] || PY=python3
export SCANNER_MOCK=1
for m in markets metrics sources quant bots doombt lab live series globe nautilus filings value obbx stage options portfolio credit insiders telegram television assistant; do
  "$PY" -m scanner.$m || { echo "FAILED: scanner.$m"; exit 1; }
done
echo "all self-checks passed"
