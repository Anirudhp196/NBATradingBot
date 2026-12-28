"""Download settled Kalshi markets of one series and their 1-minute candles near the close (finance sweep, 2026-12-25).

Usage (from the project folder):
  python3 research/sweep/finance/fetch.py SERIES MODE [SPAN_MIN] [MIN_VOL]
    MODE 15m     one market per 15-minute window: candles over each market's whole life (100 windows a call)
    MODE close   many strikes per event: candles over the last SPAN_MIN minutes before close (default 75)
    MIN_VOL      skip markets with fewer contracts traded (default 1: markets that never traded have no candles)
    HOURS        optional comma list of ET close hours to keep (e.g. 1,5,9,13,17,21), to sample busy hourly series;
                 "all" keeps every hour
    DAY_STEP     optional: keep every Nth ET trading day only (2 = alternate days), to save requests

Writes research/sweep/finance/data/SERIES_markets.json.gz and SERIES_c1.json.gz. Reads only, through common.py
(shared pacing and cache). Recent markets only (Kalshi's /markets keeps ~55 days of settled markets).
Candles are emitted only in minutes when the quote or a trade changed, so the state at time t is the last candle
ending at or before t (common.quote_at).
"""
import gzip
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
MAX_CANDLES = 9500          # Kalshi's batch candlestick call returns at most ~10,000 candles


def f(x):
    try:
        return None if x is None else float(x)
    except ValueError:
        return None


def compact_market(m):
    return dict(t=m["ticker"], e=m["event_ticker"], o=int(K.ts(m["open_time"])), c=int(K.ts(m["close_time"])),
                st=m.get("strike_type"), fl=m.get("floor_strike"), cap=m.get("cap_strike"),
                y=1 if m["result"] == "yes" else 0, v=f(m.get("volume_fp")) or 0.0, x=f(m.get("expiration_value")),
                sub=m.get("yes_sub_title"))


def compact_candle(c):
    b = (c.get("yes_bid") or {}).get("close_dollars")
    a = (c.get("yes_ask") or {}).get("close_dollars")
    pr = c.get("price") or {}
    # [end, yes bid close, yes ask close, last trade, volume, lowest trade, highest trade] (KXGOLD15M lacks the last two)
    return [c["end_period_ts"], f(b), f(a), f(pr.get("close_dollars")), f(c.get("volume_fp")) or 0.0,
            f(pr.get("low_dollars")), f(pr.get("high_dollars"))]


def et_hour(t):
    """Hour of a close time in New York (US DST rules), without third-party tz data."""
    import datetime as dt
    u = dt.datetime.fromtimestamp(t, dt.timezone.utc)
    y = u.year
    mar = dt.datetime(y, 3, 8, 7, tzinfo=dt.timezone.utc)
    nov = dt.datetime(y, 11, 1, 6, tzinfo=dt.timezone.utc)
    start = mar + dt.timedelta(days=(6 - mar.weekday()) % 7)     # second Sunday of March, 2:00 local
    end = nov + dt.timedelta(days=(6 - nov.weekday()) % 7)       # first Sunday of November
    return (u.hour - (4 if start <= u < end else 5)) % 24


def et_date(t):
    import datetime as dt
    u = dt.datetime.fromtimestamp(t, dt.timezone.utc)
    return (u - dt.timedelta(hours=(u.hour - et_hour(t)) % 24)).strftime("%Y-%m-%d")


def save(path, obj):
    with gzip.open(path + ".tmp", "wt") as fh:
        json.dump(obj, fh)
    os.replace(path + ".tmp", path)


def load(path, default):
    if os.path.exists(path):
        with gzip.open(path, "rt") as fh:
            return json.load(fh)
    return default


def main():
    series, mode = sys.argv[1], sys.argv[2]
    span = int(sys.argv[3]) if len(sys.argv) > 3 else 75
    min_vol = float(sys.argv[4]) if len(sys.argv) > 4 else 1.0
    hours = {int(h) for h in sys.argv[5].split(",")} if len(sys.argv) > 5 and sys.argv[5] != "all" else None
    day_step = int(sys.argv[6]) if len(sys.argv) > 6 else 1
    os.makedirs(DATA, exist_ok=True)
    raw = K.settled(series, hist=False)
    ms = [compact_market(m) for m in raw if m.get("result") in ("yes", "no")]
    save(os.path.join(DATA, f"{series}_markets.json.gz"), ms)
    keep = [m for m in ms if m["v"] >= min_vol and (hours is None or et_hour(m["c"]) in hours)]
    if day_step > 1:
        days = sorted({et_date(m["c"]) for m in keep})
        pick = set(days[::day_step])
        keep = [m for m in keep if et_date(m["c"]) in pick]
    print(f"{series}: settled {len(ms)} (events {len({m['e'] for m in ms})}), traded >= {min_vol}: {len(keep)}", flush=True)
    cpath = os.path.join(DATA, f"{series}_c1.json.gz")
    out = load(cpath, {})
    todo = [m for m in keep if m["t"] not in out]
    calls = 0
    if mode == "15m":
        # the limit is markets x minutes requested <= 10,000, so batch consecutive windows while that holds
        todo.sort(key=lambda m: m["c"])
        groups, cur = [], []
        for m in todo:
            nxt = cur + [m]
            if len(nxt) > 100 or len(nxt) * ((max(x["c"] for x in nxt) - min(x["o"] for x in nxt)) // 60 + 1) > MAX_CANDLES:
                groups.append(cur)
                nxt = [m]
            cur = nxt
        if cur:
            groups.append(cur)
        for grp in groups:
            d = K.candles([m["t"] for m in grp], min(m["o"] for m in grp), max(m["c"] for m in grp), period=1)
            calls += 1
            for m in grp:
                out[m["t"]] = [compact_candle(c) for c in d.get(m["t"], [])]
            if calls % 20 == 0:
                save(cpath, out)
                print(f"  {calls} calls, {len(out)} markets", flush=True)
    else:
        byc = defaultdict(list)
        for m in todo:
            byc[m["c"]].append(m)
        for T, grp in sorted(byc.items()):
            grp.sort(key=lambda m: -m["v"])
            step = max(1, min(100, MAX_CANDLES // (span + 2)))
            for i in range(0, len(grp), step):
                g = grp[i:i + step]
                d = K.candles([m["t"] for m in g], T - 60 * span, T, period=1)
                calls += 1
                for m in g:
                    out[m["t"]] = [compact_candle(c) for c in d.get(m["t"], [])]
            if calls % 20 == 0:
                save(cpath, out)
                print(f"  {calls} calls, {len(out)} markets", flush=True)
    save(cpath, out)
    print(f"{series}: candles for {len(out)} markets ({sum(1 for v in out.values() if v)} non-empty), {calls} calls", flush=True)


if __name__ == "__main__":
    main()
