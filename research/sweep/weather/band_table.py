"""Part 3: the standard price-band table for Kalshi's weather series with volume, at 1 day and 1 hour before close.

Series: every non-hourly 'Climate and Weather' series in research/sweep/series.json with lifetime volume >= $500k whose settled
markets are still in /markets (about 55 days, so roughly Nov 1 - Dec 25 2026; older ones would cost one request per
market). Quote = the last hourly candle ending at or before close - 24 h and close - 1 h (common.quote_at), spread <= 6c.
Returns after the taker fee (0.07 p(1-p)); maker rows assume every resting order fills (an upper bound).
90% ranges resample whole dates (weather on one day is shared across cities and brackets).
Output: band_results.txt; quotes cached in band_rows.json.
Run: python3 research/sweep/weather/band_table.py   (reads only; a few hundred Kalshi requests, cached)
"""
import collections
import datetime as dt
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wx  # noqa: E402

K = wx.K
START = int(dt.datetime(2026, 10, 20, tzinfo=wx.UTC).timestamp())
HORIZONS = (("1 day before close", 24 * 3600), ("1 hour before close", 3600))


def family(s):
    if s.startswith("KXHIGH"):
        return "KXHIGH* (daily high)"
    if s.startswith("KXLOW"):
        return "KXLOW* (daily low)"
    if s == "KXRAIN":
        return "KXRAIN (rain today, by city)"
    if "SNOW" in s:
        return "snow (monthly/other)"
    if s.startswith("KXRAIN"):
        return "rain (monthly/other)"
    return "other"


def main():
    rows_path = os.path.join(wx.HERE, "band_rows.json")
    ser = [x for x in K.series_list() if x["category"] == "Climate and Weather" and x["volume"] >= 5e5
           and x["frequency"] != "hourly"]       # the hourly KXTEMP* series (~13k markets each) are left out
    out = []
    if os.path.exists(rows_path):
        out = json.load(open(rows_path))
    else:
        mk = []
        for x in ser:
            ms = [m for m in K.settled(x["ticker"], min_close_ts=START, hist=False) if m.get("result") in ("yes", "no")]
            if len({m["event_ticker"] for m in ms}) < 3:
                continue
            for m in ms:
                mk.append(dict(series=x["ticker"], ticker=m["ticker"], event=m["event_ticker"], close=int(K.ts(m["close_time"])),
                               open=int(K.ts(m["open_time"])), y=1 if m["result"] == "yes" else 0, mult=x.get("fee_multiplier") or 1))
            print(x["ticker"], len(ms), flush=True)
        byclose = collections.defaultdict(list)
        for m in mk:
            byclose[m["close"]].append(m)
        for cl, ms in sorted(byclose.items()):
            for i in range(0, len(ms), 100):
                chunk = ms[i:i + 100]
                c = K.candles([m["ticker"] for m in chunk], cl - 25 * 3600, cl, period=60)
                for m in chunk:
                    for lab, h in HORIZONS:
                        t = cl - h
                        if t <= m["open"]:
                            continue
                        q = K.quote_at(c.get(m["ticker"]), t)
                        if not q:
                            continue
                        out.append(dict(m, horizon=lab, bid=q[0], ask=q[1], qt=q[2]))
        json.dump(out, open(rows_path, "w"))
    lines = [__doc__.strip().split("\n")[0], ""]
    fams = collections.defaultdict(list)
    for r in out:
        date = dt.datetime.fromtimestamp(r["close"] - 6 * 3600, wx.UTC).date().isoformat()
        for lg in K.legs(r["bid"], r["ask"], r["y"], group=date, when=r["close"], mult=r["mult"]):
            fams[(family(r["series"]), r["horizon"])].append(lg)
    cnt = collections.Counter(family(r["series"]) for r in out if r["horizon"] == HORIZONS[0][0])
    series_in = collections.defaultdict(set)
    for r in out:
        series_in[family(r["series"])].add(r["series"])
    for fam in sorted(series_in):
        dates = sorted({dt.datetime.fromtimestamp(r["close"], wx.UTC).date() for r in out if family(r["series"]) == fam})
        lines.append(f"{fam}: {len(series_in[fam])} series, closes {dates[0]} to {dates[-1]}, quotes 1 day before {cnt[fam]}")
        lines.append("   " + " ".join(sorted(series_in[fam])))
    for (fam, hz), legs in sorted(fams.items()):
        lines.append("")
        lines.append(K.show(legs, f"== {fam}, {hz} ==", sides=("YES taker", "NO taker", "YES maker", "NO maker")))
    open(os.path.join(wx.HERE, "band_results.txt"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
