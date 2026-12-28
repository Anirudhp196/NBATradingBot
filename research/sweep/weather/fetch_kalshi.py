"""Part 2 inputs from Kalshi: the nine daily-high series' settled markets still in /markets (~55 days: Nov 2 - Dec 25 2026)
and their 1-minute candles from 10:00 to 21:00 local time on the day (one batch call per event, via common.py).
Candles come only for minutes with activity, so quotes are carried forward when used.
Saved: k_markets.json (compact market fields), k1min.json {ticker: [[end_ts, yes_bid, yes_ask, volume], ...]}.
Run: python3 research/sweep/weather/fetch_kalshi.py   (reads only; ~490 requests, cached)
"""
import collections
import datetime as dt
import json
import os
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wx  # noqa: E402

K = wx.K
KEEP = ["ticker", "event_ticker", "strike_type", "floor_strike", "cap_strike", "result", "open_time", "close_time",
        "volume_fp", "expiration_value"]
START = int(dt.datetime(2026, 10, 25, tzinfo=wx.UTC).timestamp())


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def main():
    mk, c1 = {}, {}
    for series, (icao, tzn) in wx.STATIONS.items():
        tz = ZoneInfo(tzn)
        ms = [m for m in K.settled(series, min_close_ts=START, hist=False) if m.get("result") in ("yes", "no")]
        mk[series] = [{k: m.get(k) for k in KEEP} for m in ms]
        byev = collections.defaultdict(list)
        for m in ms:
            byev[m["event_ticker"]].append(m["ticker"])
        for ev, tks in sorted(byev.items()):
            D = wx.ev_date(ev)
            a = dt.datetime.combine(D, dt.time(10), tz).timestamp()
            b = dt.datetime.combine(D, dt.time(21), tz).timestamp()
            for t, cs in K.candles(tks, a, b, period=1).items():
                c1[t] = [[c["end_period_ts"], f((c.get("yes_bid") or {}).get("close_dollars")),
                          f((c.get("yes_ask") or {}).get("close_dollars")), f(c.get("volume_fp"))] for c in cs]
        print(series, len(ms), "markets", len(byev), "events", flush=True)
    json.dump(mk, open(os.path.join(wx.HERE, "k_markets.json"), "w"))
    json.dump(c1, open(os.path.join(wx.HERE, "k1min.json"), "w"))


if __name__ == "__main__":
    main()
