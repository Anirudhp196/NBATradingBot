"""Download several 15-minute up/down series together (finance sweep, 2026-12-25).

Kalshi's batch candlestick call allows markets x minutes requested <= 10,000. One series' consecutive windows fit
only ~25 to a call; windows of several series that close at the same times share the time range, so ~75 fit.
Usage: python3 research/sweep/finance/fetch_multi.py DAYS SERIES [SERIES ...]
  DAYS  only windows closing in the last DAYS days before 2026-12-25 23:00 UTC (matches the 1-minute free data)
Writes the same files as fetch.py (data/SERIES_markets.json.gz, data/SERIES_c1.json.gz). Resumable.
"""
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import common as K  # noqa: E402
from fetch import DATA, MAX_CANDLES, compact_candle, compact_market, load, save  # noqa: E402
from underlying import END  # noqa: E402


def main():
    days = int(sys.argv[1])
    names = sys.argv[2:]
    start = END - days * 86400
    os.makedirs(DATA, exist_ok=True)
    mk, out = {}, {}
    for s in names:
        raw = K.settled(s, min_close_ts=start, hist=False)
        ms = [compact_market(m) for m in raw if m.get("result") in ("yes", "no")]
        save(os.path.join(DATA, f"{s}_markets.json.gz"), ms)
        mk[s] = [m for m in ms if m["v"] >= 1]
        out[s] = load(os.path.join(DATA, f"{s}_c1.json.gz"), {})
        print(f"{s}: settled {len(ms)} since {days} days, traded {len(mk[s])}, have candles {len(out[s])}", flush=True)
    byc = defaultdict(list)
    for s, ms in mk.items():
        for m in ms:
            if m["t"] not in out[s]:
                byc[m["c"]].append((s, m))
    groups, cur = [], []
    for c in sorted(byc):
        nxt = cur + byc[c]
        span = (max(m["c"] for s, m in nxt) - min(m["o"] for s, m in nxt)) // 60 + 1
        if cur and (len(nxt) > 100 or len(nxt) * span > MAX_CANDLES):
            groups.append(cur)
            nxt = list(byc[c])
        cur = nxt
    if cur:
        groups.append(cur)
    print(f"{sum(len(g) for g in groups)} windows to fetch in {len(groups)} calls", flush=True)
    for i, g in enumerate(groups, 1):
        d = K.candles([m["t"] for s, m in g], min(m["o"] for s, m in g), max(m["c"] for s, m in g), period=1)
        for s, m in g:
            out[s][m["t"]] = [compact_candle(c) for c in d.get(m["t"], [])]
        if i % 20 == 0 or i == len(groups):
            for s in names:
                save(os.path.join(DATA, f"{s}_c1.json.gz"), out[s])
            print(f"  {i} calls", flush=True)


if __name__ == "__main__":
    main()
