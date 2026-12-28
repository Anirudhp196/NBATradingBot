"""Coinbase public 1-minute candles for the 4 hours before each close of a downloaded Kalshi crypto series (finance
sweep, 2026-12-25), so the model can use 1-minute prices (the 5-minute file covers everything else).
Usage: python3 research/sweep/finance/coinbase_1m.py NAME SERIES [SERIES ...]   (NAME: BTC, ETH, SOL, XRP)
Writes research/sweep/finance/data/u_NAME_1m.json.gz = {"t": [bar START ts...], "c": [close...]} (merged).
"""
import datetime as dt
import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import common as K  # noqa: E402
from fetch import load  # noqa: E402
from underlying import COINBASE, DATA  # noqa: E402

name = sys.argv[1]
closes = set()
for s in sys.argv[2:]:
    for m in load(os.path.join(DATA, f"{s}_markets.json.gz"), []):
        if m["v"] >= 1:
            closes.add(m["c"])
path = os.path.join(DATA, f"u_{name}_1m.json.gz")
out = {}
if os.path.exists(path):
    with gzip.open(path, "rt") as fh:
        d = json.load(fh)
    out = dict(zip(d["t"], d["c"]))
iso = lambda x: dt.datetime.fromtimestamp(x, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
for c in sorted(closes):
    a, b = c - 4 * 3600, c + 300
    if a in out and c - 60 in out:
        continue
    rows = K.get(f"https://api.exchange.coinbase.com/products/{COINBASE[name]}/candles?granularity=60&start={iso(a)}&end={iso(b)}")
    for r in rows:                      # [start, low, high, open, close, volume]
        out[int(r[0])] = float(r[4])
ks = sorted(out)
with gzip.open(path, "wt") as fh:
    json.dump({"t": ks, "c": [out[k] for k in ks]}, fh)
print(name, len(closes), "closes,", len(ks), "1-minute bars")
