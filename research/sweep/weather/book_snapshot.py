"""Depth check: today's order books of the open daily-high markets of the given series (YES bid / ask and the size
at each), via common.py, appended to book_snapshot.txt. Reads only.
Run: python3 research/sweep/weather/book_snapshot.py KXHIGHLAX KXHIGHDEN"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wx  # noqa: E402

K = wx.K
lines = [f"== {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}"]
for s in sys.argv[1:]:
    d = K.kalshi("/markets", ttl=0, series_ticker=s, status="open", limit=100)
    for m in sorted(d["markets"], key=lambda m: m["ticker"]):
        ob = K.get(K.KALSHI + f"/markets/{m['ticker']}/orderbook", ttl=0)
        o = ob.get("orderbook_fp") or ob.get("orderbook") or {}
        yes, no = o.get("yes_dollars") or [], o.get("no_dollars") or []
        bid = f"{float(yes[-1][0]):.2f} x {float(yes[-1][1]):.0f}" if yes else "none"
        ask = f"{1 - float(no[-1][0]):.2f} x {float(no[-1][1]):.0f}" if no else "none"
        ask5 = sum(float(x[1]) for x in no if 1 - float(x[0]) <= 1 - float(no[-1][0]) + 0.05) if no else 0
        lines.append(f"  {m['ticker']:28s} bid {bid:12s} ask {ask:12s} YES offered within 5c of the ask {ask5:7.0f}  volume {m['volume_fp']}")
open(os.path.join(wx.HERE, "book_snapshot.txt"), "a").write("\n".join(lines) + "\n")
print("\n".join(lines))
