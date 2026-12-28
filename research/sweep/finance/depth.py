"""Order-book depth at the ask on open markets of one series (finance sweep, 2026-12-25), live reads (ttl 0).
Kalshi books hold resting bids only, sorted lowest first: the YES ask is 1 - best NO bid and its size is that NO
level's size (and the other way round for NO).
Usage: python3 research/sweep/finance/depth.py SERIES [MAX_MARKETS]
Prints, per market sampled, the best YES and NO asks with contracts there and within 2 cents.
"""
import os
import statistics as st
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import common as K  # noqa: E402


def levels(book, key):
    out = []
    for px, sz in (book.get(key) or []):
        try:
            out.append((float(px), float(sz)))
        except (TypeError, ValueError):
            pass
    return out


def side_depth(bids_other):
    """Asks for one side, from the other side's bids: (best ask, contracts at it, contracts within 2c)."""
    if not bids_other:
        return None
    best = max(p for p, s in bids_other)
    ask = round(1 - best, 4)
    at = sum(s for p, s in bids_other if abs(p - best) < 1e-9)
    near = sum(s for p, s in bids_other if p >= best - 0.02 - 1e-9)
    return ask, at, near


def main():
    series = sys.argv[1]
    mx = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    d = K.kalshi("/markets", ttl=0, series_ticker=series, status="open", limit=1000)
    ms = d.get("markets", [])
    if not ms:
        print(f"{series}: no open markets now")
        return
    first_close = min(m["close_time"] for m in ms)
    ms = [m for m in ms if m["close_time"] == first_close]
    def mid(m):
        try:
            return (float(m["yes_bid_dollars"]) + float(m["yes_ask_dollars"])) / 2
        except (TypeError, ValueError):
            return 0
    ms.sort(key=lambda m: abs(mid(m) - 0.5))
    print(f"{series}: {len(ms)} open markets closing {first_close}; sampling {min(mx, len(ms))} nearest 50c")
    rows = []
    for m in ms[:mx]:
        ob = K.kalshi(f"/markets/{m['ticker']}/orderbook", ttl=0).get("orderbook_fp") or {}
        if not ob:
            ob = K.kalshi(f"/markets/{m['ticker']}/orderbook", ttl=0).get("orderbook") or {}
        y = levels(ob, "yes_dollars")
        n = levels(ob, "no_dollars")
        ya, na = side_depth(n), side_depth(y)
        rows.append((m["ticker"], ya, na))
        f = lambda x: "-" if not x else f"ask {x[0]:.3f} x {x[1]:,.0f} (within 2c {x[2]:,.0f})"
        print(f"  {m['ticker']:40} YES {f(ya):38} NO {f(na)}")
    ats = [r[1][1] for r in rows if r[1]] + [r[2][1] for r in rows if r[2]]
    if ats:
        print(f"  median contracts at the best ask: {st.median(ats):,.0f} (n {len(ats)} sides)")


if __name__ == "__main__":
    main()
