"""Step 2c (optional): more release days for the data-release families, added to quotes.json.gz. Reads only.

For every historical event of the series below, the K strikes in the middle of the event's ladder (sorted by the
strike in the ticker; the ladder is set before the release, so this does not look at the outcome), skipping markets
already quoted. Same quotes as fetch_quotes.py (one /historical candle call per market, hourly over the last 32 d).

  /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 research/sweep/long_dated/fetch_data.py
"""
import gzip
import json
import os
import re
import sys
import time
from collections import defaultdict

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fetch_quotes as F  # noqa: E402
from fetch_more import hist_candles  # noqa: E402

PLAN = {"KXCPI": 3, "KXPAYROLLS": 3, "KXGDP": 3, "KXU3": 2, "KXJOBLESSCLAIMS": 2, "KXCPIYOY": 2, "KXFED": 2}
BUDGET = int(os.environ.get("BUDGET", "700"))


def strike(ticker):
    m = re.search(r"-[A-Z]*(-?[0-9.]+)$", ticker)
    try:
        return float(m.group(1)) if m else None
    except ValueError:
        return None


def main():
    path = os.path.join(HERE, "quotes.json.gz")
    with gzip.open(path, "rt") as f:
        have = {m["ticker"]: m for m in json.load(f)}
    with gzip.open(os.path.join(HERE, "markets.json.gz"), "rt") as f:
        ms = json.load(f)
    todo = []
    for s, k in PLAN.items():
        ev = defaultdict(list)
        for m in ms:
            if (m["series"] == s and m["hist"] and m.get("result") in ("yes", "no") and m.get("close_time")
                    and float(m.get("volume_fp") or 0) > 0 and strike(m["ticker"]) is not None):
                ev[m["event_ticker"]].append(m)
        for e, xs in sorted(ev.items()):
            xs.sort(key=lambda m: strike(m["ticker"]))
            mid = len(xs) // 2
            lo = max(0, mid - k // 2)
            for m in xs[lo:lo + k]:
                if m["ticker"] not in have:
                    m["_close"] = K.ts(m["close_time"])
                    todo.append(m)
    todo = todo[:BUDGET]
    print(f"have {len(have)}; new {len(todo)}", flush=True)
    t0 = time.time()
    for i, m in enumerate(todo):
        try:
            c = hist_candles(m["ticker"], m["_close"] - 32 * 86400 - 7200, m["_close"])
        except Exception as e:
            print("skip", m["ticker"], e, flush=True)
            continue
        have[m["ticker"]] = dict(m, q=F.horizon_quotes(c, None, m["_close"]), extra="data")
        if i % 100 == 0 or i == len(todo) - 1:
            print(f"{i}/{len(todo)} {time.time() - t0:.0f}s", flush=True)
            with gzip.open(path + ".tmp", "wt") as f:
                json.dump(list(have.values()), f)
            os.replace(path + ".tmp", path)
    print("saved", len(have))


if __name__ == "__main__":
    main()
