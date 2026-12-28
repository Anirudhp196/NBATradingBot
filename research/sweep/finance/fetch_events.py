"""Download chosen events of an hourly Kalshi series by event ticker (finance sweep, 2026-12-25). Cheaper than paging
a whole busy series (KXBTC lists ~100 strikes an hour, 24 hours a day) when only one close hour a day is wanted.
Usage: python3 research/sweep/finance/fetch_events.py SERIES HOUR_ET FIRST_DATE LAST_DATE [SPAN_MIN]
  event tickers are SERIES-YYMONDDHH (HH = close hour, New York time), e.g. KXBTC-26DEC2417
Writes data/SERIES_markets.json.gz and data/SERIES_c1.json.gz like fetch.py (1-minute candles, last SPAN_MIN minutes,
default 75; markets that never traded are skipped).
"""
import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import common as K  # noqa: E402
from fetch import DATA, MAX_CANDLES, compact_candle, compact_market, load, save  # noqa: E402

MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


def main():
    series, hour = sys.argv[1], int(sys.argv[2])
    d0, d1 = dt.date.fromisoformat(sys.argv[3]), dt.date.fromisoformat(sys.argv[4])
    span = int(sys.argv[5]) if len(sys.argv) > 5 else 75
    ms = []
    d = d0
    while d <= d1:
        ev = f"{series}-{d.year % 100:02d}{MON[d.month - 1]}{d.day:02d}{hour:02d}"
        r = K.kalshi("/markets", event_ticker=ev, limit=1000)
        ms += [compact_market(m) for m in r.get("markets", []) if m.get("result") in ("yes", "no")]
        d += dt.timedelta(days=1)
    save(os.path.join(DATA, f"{series}_markets.json.gz"), ms)
    keep = [m for m in ms if m["v"] >= 1]
    print(f"{series} {hour}:00 ET: settled {len(ms)} in {len({m['e'] for m in ms})} events, traded {len(keep)}", flush=True)
    cpath = os.path.join(DATA, f"{series}_c1.json.gz")
    out = load(cpath, {})
    byc = {}
    for m in keep:
        if m["t"] not in out:
            byc.setdefault(m["c"], []).append(m)
    step = max(1, min(100, MAX_CANDLES // (span + 2)))
    calls = 0
    for T, grp in sorted(byc.items()):
        for i in range(0, len(grp), step):
            g = grp[i:i + step]
            r = K.candles([m["t"] for m in g], T - 60 * span, T, period=1)
            calls += 1
            for m in g:
                out[m["t"]] = [compact_candle(c) for c in r.get(m["t"], [])]
        save(cpath, out)
    print(f"{series}: candles for {len(out)} markets, {calls} calls", flush=True)


if __name__ == "__main__":
    main()
