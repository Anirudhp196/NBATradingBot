"""Order-book depth on live (open) mention markets today: is there enough to trade?

Run from the project folder:  python3 research/sweep/mentions/depth.py > research/sweep/mentions/depth.txt
Reads GET /markets?series_ticker=&status=open and GET /markets/{ticker}/orderbook (ttl 0, through common.get).
Kalshi books list resting bids only, lowest price first: YES ask = 1 - best NO bid, NO ask = 1 - best YES bid.
For each market: best bid / ask, contracts at the best ask on each side, contracts and dollars within 3c of the ask.
"""
import json
import os
import random
import statistics as st
import sys
import time

sys.path.insert(0, "research/sweep")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as K
from groups import GROUPS, group

MAX_PER_SERIES = 5
SERIES = [s for g in GROUPS.values() for s in g]
SERIES += ["KXEARNINGSMENTION" + x for x in ("NVDA", "TSLA", "AAPL", "AMZN", "GOOGL", "NFLX", "COST", "MCD", "PLTR", "WMT")]


def levels(book, side):
    v = book.get(side + "_dollars") or book.get(side) or []
    out = []
    for p, s in v:
        p = float(p)
        out.append((p / 100 if p > 1 else p, float(s)))
    return sorted(out)


def main():
    rnd = random.Random(3)
    rows = []
    for s in SERIES:
        d = K.kalshi("/markets", ttl=0, series_ticker=s, status="open", limit=200)
        ms = [m for m in d.get("markets", []) if "qualify" not in (m.get("yes_sub_title") or "").lower()]
        for m in rnd.sample(ms, min(MAX_PER_SERIES, len(ms))):
            raw = K.kalshi(f"/markets/{m['ticker']}/orderbook", ttl=0)
            ob = raw.get("orderbook_fp") or raw.get("orderbook") or {}
            yes, no = levels(ob, "yes"), levels(ob, "no")
            ybid = yes[-1][0] if yes else None
            nbid = no[-1][0] if no else None
            r = dict(series=s, group=group(s), ticker=m["ticker"], word=m.get("yes_sub_title"),
                     close=m.get("close_time"), vol=float(m.get("volume_fp") or 0), vol24=float(m.get("volume_24h_fp") or 0),
                     yes_bid=ybid, yes_ask=None if nbid is None else round(1 - nbid, 4),
                     yes_ask_size=no[-1][1] if no else 0, no_ask_size=yes[-1][1] if yes else 0)
            # within 3c of each ask: YES ask levels come from NO bids >= best NO bid - 0.03
            r["yes_ask_3c"] = sum(sz for p, sz in no if nbid is not None and p >= nbid - 0.03 - 1e-9)
            r["no_ask_3c"] = sum(sz for p, sz in yes if ybid is not None and p >= ybid - 0.03 - 1e-9)
            r["yes_ask_3c_usd"] = sum(sz * (1 - p) for p, sz in no if nbid is not None and p >= nbid - 0.03 - 1e-9)
            r["no_ask_3c_usd"] = sum(sz * (1 - p) for p, sz in yes if ybid is not None and p >= ybid - 0.03 - 1e-9)
            rows.append(r)
    print(time.strftime("%Y-%m-%d %H:%M %Z"), len(rows), "open mention markets sampled from",
          len({r["series"] for r in rows}), "series")
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "depth.json"), "w") as f:
        json.dump(rows, f)
    print("series  group  word  yes_bid yes_ask  size@YESask  size@NOask  YES-ask$3c  NO-ask$3c  vol  vol24h")
    for r in rows:
        print(f"{r['series']:22} {r['group']:13} {(r['word'] or '')[:22]:22} {r['yes_bid']} {r['yes_ask']}  "
              f"{r['yes_ask_size']:8.0f} {r['no_ask_size']:8.0f}  ${r['yes_ask_3c_usd']:8.0f} ${r['no_ask_3c_usd']:8.0f}  "
              f"{r['vol']:9.0f} {r['vol24']:8.0f}")
    two = [r for r in rows if r["yes_bid"] and r["yes_ask"]]
    if two:
        print()
        print("two-sided books:", len(two), "of", len(rows))
        for g in sorted({r["group"] for r in two}):
            sub = [r for r in two if r["group"] == g]
            print(f"  {g:13} n {len(sub):3}  median spread {st.median(r['yes_ask'] - r['yes_bid'] for r in sub):.3f}  "
                  f"median contracts at NO ask {st.median(r['no_ask_size'] for r in sub):.0f}  "
                  f"median $ within 3c of NO ask {st.median(r['no_ask_3c_usd'] for r in sub):.0f}  "
                  f"median $ within 3c of YES ask {st.median(r['yes_ask_3c_usd'] for r in sub):.0f}  "
                  f"median lifetime volume {st.median(r['vol'] for r in sub):.0f}")


if __name__ == "__main__":
    main()
