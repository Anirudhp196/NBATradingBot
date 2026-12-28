"""Step 4: today's order-book depth at the ask on live markets like the ones in the tables (reads only, ttl 0).

For each series below: open markets, then GET /markets/{ticker}/orderbook (levels sorted lowest first, so the best
bid of each side is the last level; YES ask = 1 - best NO bid, NO ask = 1 - best YES bid). Prints, per market, both
asks and the contracts (and dollars) offered at the best ask and within 2c of it. Output depth.txt.

  /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 research/sweep/long_dated/depth.py SERIES [SERIES ...]
"""
import os
import sys
import time

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def levels(book, side):
    raw = book.get(f"{side}_dollars") or book.get(side) or []
    out = []
    for p, q in raw:
        p = float(p)
        out.append((p if p < 1.5 else p / 100, float(q)))
    return out                                  # lowest first


def asks(book):
    """{'YES': [(ask, size), ...best first], 'NO': [...]} from resting bids on the other side."""
    yes_bids, no_bids = levels(book, "yes"), levels(book, "no")
    return {"YES": [(round(1 - p, 4), q) for p, q in reversed(no_bids)],
            "NO": [(round(1 - p, 4), q) for p, q in reversed(yes_bids)]}


def main(series, per_series=12):
    lines = [f"order-book depth {time.strftime('%Y-%m-%d %H:%M %Z')}"]
    for s in series:
        d = K.kalshi("/markets", ttl=0, series_ticker=s, status="open", limit=200)
        ms = sorted(d.get("markets", []), key=lambda m: -float(m.get("volume_fp") or 0))[:per_series]
        lines.append(f"== {s}: {len(d.get('markets', []))} open, showing the {len(ms)} busiest")
        for m in ms:
            raw = K.kalshi(f"/markets/{m['ticker']}/orderbook", ttl=0)
            ob = raw.get("orderbook_fp") or raw.get("orderbook") or {}
            a = asks(ob)
            parts = []
            for side in ("YES", "NO"):
                lv = a[side]
                if not lv:
                    parts.append(f"{side} no ask")
                    continue
                best = lv[0][0]
                at = sum(q for p, q in lv if p <= best + 1e-9)
                near = sum(q for p, q in lv if p <= best + 0.02 + 1e-9)
                parts.append(f"{side} ask {best:.2f} x {at:,.0f} (${at * best:,.0f}); within 2c {near:,.0f}")
            lines.append(f"  {m['ticker']:38} close {m.get('close_time', '')[:10]}  " + " | ".join(parts))
    txt = "\n".join(lines)
    with open(os.path.join(HERE, "depth.txt"), "a") as f:
        f.write(txt + "\n\n")
    print(txt)


if __name__ == "__main__":
    main(sys.argv[1:])
