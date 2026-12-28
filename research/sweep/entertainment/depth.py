"""Today's order-book depth on open Entertainment markets: for each open market with a mid between 10 and 90 cents,
the contracts offered at the best YES ask and NO ask and within 2 cents of each, and their dollar value. Orderbook
levels are resting bids sorted lowest first; YES ask = 1 - best NO bid. Reads only (ttl 0, so a fresh read).

Run from the project folder: python3 research/sweep/entertainment/depth.py
"""
import collections
import json
import os
import sys

sys.path.insert(0, "research/sweep")
sys.path.insert(0, "research/sweep/entertainment")
import common as K
import mtypes

HERE = os.path.dirname(os.path.abspath(__file__))
SERIES = {"Rotten Tomatoes": ["KXRT"], "Spotify charts": ["KXSPOTIFYD", "KXSPOTIFYW", "KXTOPMONTHLY"],
          "Netflix rankings": ["KXNETFLIXRANKSHOW", "KXNETFLIXRANKMOVIE"], "Billboard charts": ["KXTOPSONG", "KXTOPALBUM"],
          "YouTube views": ["KXYTVIEWSW"], "Oscars": ["KXOSCARPIC", "KXOSCARACTO", "KXOSCARACTR"],
          "Golden Globes": ["KXGGDRAMAFILM", "KXGGNOM"], "Grammys": ["KXGRAMAOTY", "KXGRAMSOTY"],
          "Album sales": ["KXALBUMSALES", "KXALBUMEQUIV"], "Super Bowl / halftime": ["KXFIRSTSUPERBOWLSONG", "KXSBGUESTS"]}
PER_TYPE = 12


def levels(book, key):
    out = []
    for p, q in book.get(key) or []:
        out.append((float(p), float(q)))
    return out


def side_depth(bids_other):
    """Asks on one side are the other side's bids: best ask = 1 - highest other bid."""
    if not bids_other:
        return None
    best = max(p for p, q in bids_other)
    top = sum(q for p, q in bids_other if abs(p - best) < 1e-9)
    near = sum(q for p, q in bids_other if p >= best - 0.02 - 1e-9)
    return dict(ask=round(1 - best, 4), top=top, within2=near, top_usd=round(top * (1 - best), 2),
                within2_usd=round(sum(q * (1 - p) for p, q in bids_other if p >= best - 0.02 - 1e-9), 2))


def main():
    out = []
    for typ, ss in SERIES.items():
        got = 0
        for s in ss:
            if got >= PER_TYPE:
                break
            d = K.kalshi("/markets", ttl=0, series_ticker=s, status="open", limit=200)
            ms = []
            for m in d.get("markets", []):
                try:
                    b, a = float(m["yes_bid_dollars"]), float(m["yes_ask_dollars"])
                except (KeyError, TypeError, ValueError):
                    continue
                if 0.10 <= (a + b) / 2 <= 0.90 and a > b:
                    ms.append(m)
            ms.sort(key=lambda m: -float(m.get("volume_fp") or 0))
            for m in ms[:PER_TYPE - got]:
                ob = K.kalshi(f"/markets/{m['ticker']}/orderbook", ttl=0).get("orderbook_fp") or {}
                if not ob:
                    ob = K.kalshi(f"/markets/{m['ticker']}/orderbook", ttl=0).get("orderbook") or {}
                yes_b = levels(ob, "yes_dollars")
                no_b = levels(ob, "no_dollars")
                out.append(dict(type=typ, ticker=m["ticker"], title=(m.get("title") or "")[:60], sub=m.get("yes_sub_title"),
                                bid=float(m["yes_bid_dollars"]), ask=float(m["yes_ask_dollars"]),
                                volume=float(m.get("volume_fp") or 0), yes=side_depth(no_b), no=side_depth(yes_b)))
                got += 1
    with open(os.path.join(HERE, "depth.json"), "w") as f:
        json.dump(out, f, indent=0)
    print("type                         markets  median YES-ask top   median within 2c  median $ within 2c (YES / NO)")
    by = collections.defaultdict(list)
    for r in out:
        by[r["type"]].append(r)
    med = lambda xs: sorted(xs)[len(xs) // 2] if xs else None
    for typ, rs in by.items():
        y = [r["yes"] for r in rs if r["yes"]]
        n = [r["no"] for r in rs if r["no"]]
        print(f"{typ:30} {len(rs):4}   {med([x['top'] for x in y])}   {med([x['within2'] for x in y])}   "
              f"{med([x['within2_usd'] for x in y])} / {med([x['within2_usd'] for x in n])}")


if __name__ == "__main__":
    main()
