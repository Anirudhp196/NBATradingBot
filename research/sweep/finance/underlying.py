"""Free public 5-minute prices of the underlyings, for the volatility model (finance sweep, 2026-12-25).

Usage (from the project folder): python3 research/sweep/finance/underlying.py [NAME ...]
Writes research/sweep/finance/data/u_NAME_5m.json.gz = {"t": [bar END ts...], "c": [close...]}.

Sources (no account, no key; through common.get, so paced and cached):
  Yahoo Finance chart API, 5-minute bars for the last 60 days (the most it serves at that interval):
    ^GSPC (S&P 500 index), ^NDX (Nasdaq-100), GC=F, SI=F, CL=F, NG=F, HG=F (front-month COMEX/NYMEX futures, a proxy:
    Kalshi's 15-minute commodity markets settle on Pyth spot candles, its daily WTI on the front contract's
    settlement), EURUSD=X, JPY=X (USD/JPY), GBPUSD=X.
  Coinbase Exchange public candles, 5-minute, 300 a call: BTC-USD, ETH-USD, SOL-USD, XRP-USD (Kalshi settles on
    CF Benchmarks indices, a 60 s average; Coinbase is one of its inputs).
"""
import datetime as dt
import gzip
import json
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import common as K  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
END = int(dt.datetime(2026, 12, 25, 23, 0, tzinfo=dt.timezone.utc).timestamp())    # fixed, so reruns hit the cache
YAHOO = {"GSPC": "^GSPC", "NDX": "^NDX", "GOLD": "GC=F", "SILVER": "SI=F", "WTI": "CL=F", "NATGAS": "NG=F",
         "COPPER": "HG=F", "EURUSD": "EURUSD=X", "USDJPY": "JPY=X", "GBPUSD": "GBPUSD=X"}
COINBASE = {"BTC": "BTC-USD", "ETH": "ETH-USD", "SOL": "SOL-USD", "XRP": "XRP-USD"}


def yahoo(sym):
    start = END - 59 * 86400
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?"
           f"period1={start}&period2={END}&interval=5m&includePrePost=false")
    d = K.get(url)
    r = d["chart"]["result"][0]
    out = {}
    for t, c in zip(r.get("timestamp") or [], r["indicators"]["quote"][0]["close"]):
        if c is not None:
            out[int(t) + 300] = float(c)          # Yahoo stamps a bar by its start; we key by its end
    return out


def coinbase(prod):
    start = END - 58 * 86400
    out = {}
    iso = lambda x: dt.datetime.fromtimestamp(x, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t = start
    while t < END:
        e = min(t + 300 * 300, END)
        d = K.get(f"https://api.exchange.coinbase.com/products/{prod}/candles?granularity=300&start={iso(t)}&end={iso(e - 300)}")
        for row in d:                              # [start, low, high, open, close, volume]
            out[int(row[0]) + 300] = float(row[4])
        t = e
    return out


def save(name, prices):
    ks = sorted(prices)
    os.makedirs(DATA, exist_ok=True)
    with gzip.open(os.path.join(DATA, f"u_{name}_5m.json.gz"), "wt") as fh:
        json.dump({"t": ks, "c": [prices[k] for k in ks]}, fh)
    first = dt.datetime.fromtimestamp(ks[0], dt.timezone.utc).isoformat() if ks else "-"
    last = dt.datetime.fromtimestamp(ks[-1], dt.timezone.utc).isoformat() if ks else "-"
    print(f"{name}: {len(ks)} bars {first} .. {last}", flush=True)


def load(name):
    with gzip.open(os.path.join(DATA, f"u_{name}_5m.json.gz"), "rt") as fh:
        d = json.load(fh)
    return dict(zip(d["t"], d["c"]))


if __name__ == "__main__":
    names = sys.argv[1:] or list(YAHOO) + list(COINBASE)
    for n in names:
        try:
            save(n, yahoo(YAHOO[n]) if n in YAHOO else coinbase(COINBASE[n]))
        except Exception as e:                      # one source failing should not stop the others
            print(f"{n}: failed {e}", flush=True)
